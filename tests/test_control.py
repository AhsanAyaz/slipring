import json
import os
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager

import pytest

from slipring import audio, cameras, cli, config
from slipring.control import AlreadyRunning, NotRunning, Server, send
from slipring.config import SetupError
from slipring.indicator import describe, stopped


class Engine:
    def __init__(self):
        self.log, self.state, self.muted, self.accept = [], "GONE", False, True
        self.stopped = threading.Event()

    def toggle(self):
        self.log.append("toggle")
        return self.accept

    def retake(self, patience=0):
        self.log.append(("retake", patience))
        return self.accept

    def check_mic(self):
        pass

    def mute(self, muted):
        self.muted = muted
        self.log.append(("mute", muted))

    def status(self):
        return {"state": self.state, "mic_muted": self.muted, "warnings": [], "fps": 30.0}

    def stop(self):
        self.stopped.set()

    def run(self):
        assert self.stopped.wait(5)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "slipring" / "control.sock"


@pytest.fixture
def engine(path):
    e = Engine()
    server = Server(cli.commands(e), path)
    yield e
    server.close()


def test_toggle_round_trip(engine, path):
    assert send("toggle", path)["ok"] is True
    assert engine.log == ["toggle"]


def test_refused_toggle_says_so(engine, path):
    engine.accept = False
    answer = send("toggle", path)
    assert answer["ok"] is False and answer["message"]


def test_status(engine, path):
    answer = send("status", path)
    assert answer["ok"] and answer["state"] == "GONE" and answer["fps"] == 30.0


def test_mute_changes_voice_only(engine, path):
    assert "muted" in send("mute", path)["message"].lower()
    send("mute", path)
    assert engine.log == [("mute", True), ("mute", False)]


def test_retake_gives_time_to_step_out(engine, path):
    send("retake", path)
    assert engine.log == [("retake", 30)]


def test_unknown_command_and_rubbish_do_not_stop_the_server(engine, path):
    assert send("dance", path)["ok"] is False
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(str(path))
        s.sendall(b"\xff{nonsense\n")
        assert json.loads(s.makefile().readline())["ok"] is False
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(str(path))  # and hangs up without a word
    assert send("status", path)["ok"]


def test_a_failing_command_reports_it(engine, path, monkeypatch):
    monkeypatch.setattr(engine, "mute", lambda m: 1 / 0)
    assert send("mute", path)["ok"] is False
    assert send("status", path)["ok"]


def test_not_running_is_said_clearly(path):
    with pytest.raises(NotRunning, match="slipring run"):
        send("toggle", path)


def test_stale_socket_is_replaced(path):
    path.parent.mkdir()
    dead = socket.socket(socket.AF_UNIX)
    dead.bind(str(path))
    dead.close()  # what a killed Slipring leaves behind
    with pytest.raises(NotRunning):
        send("status", path)
    server = Server(cli.commands(Engine()), path)
    assert send("status", path)["ok"]
    server.close()
    assert not path.exists()


def test_second_start_is_refused_and_leaves_the_first_alone(engine, path):
    with pytest.raises(AlreadyRunning):
        Server({}, path)
    assert send("status", path)["ok"]


def test_only_the_user_can_reach_it(engine, path):
    assert os.stat(path.parent).st_mode & 0o077 == 0


@pytest.fixture
def program(path, tmp_path, monkeypatch):
    """`slipring run` with fake hardware."""
    engine, events = Engine(), []

    @contextmanager
    def assemble(settings, say):
        events.append("camera open")
        engine.camera = settings.camera
        try:
            yield engine
        finally:
            events.append("camera restored")
    monkeypatch.setattr(cli, "_assemble", lambda: assemble)
    monkeypatch.setattr(cli, "SOCKET", path)
    monkeypatch.setattr(cameras, "found", lambda: [("Webcam", "/dev/video5")])
    monkeypatch.setattr(config, "HOME", tmp_path / "config")
    monkeypatch.setattr(cli, "_start_label", lambda settings: None)
    return engine, events


def quit_when_up(path):
    """Send quit as soon as the program answers, however busy the computer is."""
    def keep_trying():
        for _ in range(200):
            try:
                if send("quit", path)["ok"]:
                    return
            except NotRunning:
                pass
            time.sleep(0.05)
    threading.Thread(target=keep_trying, daemon=True).start()


def test_quit_restores_the_camera(program, path):
    _, events = program
    quit_when_up(path)
    assert cli.main(["run"]) == 0
    assert events == ["camera open", "camera restored"] and not path.exists()


def test_run_creates_the_settings_and_reminds(program, path, tmp_path, capsys):
    quit_when_up(path)
    cli.main(["run"])
    said = capsys.readouterr().out.lower()
    assert "headphones" in said and "tracking" in said
    assert (tmp_path / "config/config.toml").exists()


def test_run_uses_the_only_camera(program, path):
    quit_when_up(path)
    cli.main(["run"])
    assert program[0].camera == "/dev/video5"


def test_camera_command_saves_the_choice(program, monkeypatch, capsys):
    monkeypatch.setattr(cameras, "_terminal", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "1")
    assert cli.main(["camera"]) == 0
    assert config.load(config.HOME).camera == "/dev/video5" and "Webcam" in capsys.readouterr().out


def test_bad_config_stops_before_the_camera(program, tmp_path, capsys):
    (tmp_path / "config").mkdir()
    (tmp_path / "config/config.toml").write_text("hold = 9")
    assert cli.main(["run"]) == 1
    assert "hold" in capsys.readouterr().err and program[1] == []


def test_command_when_not_running(program, capsys):
    assert cli.main(["toggle"]) == 1
    assert "slipring run" in capsys.readouterr().err


def test_hotkey_commands_start_fast():
    """They must not load the camera, the GPU or the models."""
    code = "import sys, slipring.cli; print(any(m in sys.modules for m in ('cv2', 'mediapipe', 'onnxruntime', 'numpy')))"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip() == "False"


@pytest.mark.parametrize("state, muted, warnings, label, below", [
    ("GONE", False, [], "INVISIBLE, MIC LIVE", []),
    ("GONE", True, [], "INVISIBLE, MIC MUTED", []),
    ("ARRIVING", False, [], "INVISIBLE, MIC LIVE", []),
    ("VANISHING", False, [], "INVISIBLE, MIC LIVE", []),
    ("PRESENT", False, [], "", []),
    ("PRESENT", True, [], "", ["Mic muted"]),
    ("STARTING", False, [], "STARTING, MIC LIVE", []),
    ("STARTING", True, [], "STARTING, MIC MUTED", []),
    ("GONE", False, ["Camera stopped."], "INVISIBLE, MIC LIVE", ["Camera stopped."]),
])
def test_label_text(state, muted, warnings, label, below):
    assert describe({"state": state, "mic_muted": muted, "warnings": warnings}) == (label, below)


def test_label_never_calls_a_lost_mic_live():
    status = {"state": "GONE", "mic_muted": False, "mic_lost": True, "warnings": []}
    assert describe(status)[0] == "INVISIBLE, MIC LOST"
    assert describe(status | {"state": "PRESENT"})[0] == ""


@pytest.mark.parametrize("muted, text", [(True, "SLIPRING STOPPED, MIC MUTED"), (False, "SLIPRING STOPPED, MIC LIVE")])
def test_crash_label_remembers_the_mic(muted, text):
    assert stopped({"state": "PRESENT", "mic_muted": muted, "warnings": []}) == text


class Label:
    """Collects what the label process is told."""
    def __init__(self):
        self.lines, self.stdin, self.closed = [], self, False

    def write(self, text):
        self.lines.append(json.loads(text))

    def flush(self):
        pass

    def close(self):
        self.closed = True

    def wait(self, timeout=None):
        raise subprocess.TimeoutExpired("label", timeout)

    def kill(self):
        self.killed = True


def test_a_stuck_label_does_not_break_quitting(program, path, monkeypatch):
    label = Label()
    monkeypatch.setattr(cli, "_start_label", lambda s: label)
    quit_when_up(path)
    assert cli.main(["run"]) == 0
    assert label.lines[-1] == {"quit": True} and label.killed


def test_an_unexpected_error_leaves_the_crash_label(program, monkeypatch):
    engine, events = program
    label = Label()
    monkeypatch.setattr(cli, "_start_label", lambda s: label)
    monkeypatch.setattr(engine, "run", lambda: (time.sleep(0.4), 1 / 0))
    with pytest.raises(ZeroDivisionError):
        cli.main(["run"])
    assert {"quit": True} not in label.lines and label.closed    # closing without "quit" is what a crash looks like
    assert events[-1] == "camera restored"


def test_mute_works_after_slipring_has_stopped(program, monkeypatch, capsys):
    class Voice:
        muted = True

        def __init__(self, source):
            pass

        def state(self):
            return audio.MicState(Voice.muted, False, "")

        def mute_voice(self, muted):
            Voice.muted = muted
    monkeypatch.setattr(audio, "VirtualMic", Voice)
    told = []
    monkeypatch.setattr(cli.subprocess, "run", lambda command, **k: told.append(command))  # no real desktop notification
    assert cli.main(["mute"]) == 0 and Voice.muted is False
    assert "live" in capsys.readouterr().out.lower()
    assert told[0][0] == "notify-send"  # a hotkey has no terminal, and there is no label any more


def test_setup_problem_is_a_message_not_a_traceback(program, monkeypatch, capsys):
    @contextmanager
    def assemble(settings, say):
        raise SetupError("The Slipring camera is missing. See docs/setup.md")
        yield
    monkeypatch.setattr(cli, "_assemble", lambda: assemble)
    assert cli.main(["run"]) == 1
    assert "docs/setup.md" in capsys.readouterr().err


@pytest.fixture
def voice(monkeypatch):
    """The virtual mic without Slipring, and the desktop notifications sent."""
    class Voice:
        muted, fails, told = False, None, []

        def __init__(self, source):
            if Voice.fails:
                raise Voice.fails

        def state(self):
            return audio.MicState(Voice.muted, False, "")

        def mute_voice(self, muted):
            Voice.muted = muted
    monkeypatch.setattr(audio, "VirtualMic", Voice)
    monkeypatch.setattr(cli.subprocess, "run", lambda command, **k: Voice.told.append(command))
    return Voice


def test_mute_works_while_slipring_is_starting(program, voice, path):
    server = Server({}, path)
    try:
        assert cli.main(["mute"]) == 0 and voice.muted is True
        assert "starting" in send("toggle", path)["message"]
    finally:
        server.close()


def test_a_failed_mute_hotkey_is_shown(program, voice):
    voice.fails = subprocess.CalledProcessError(1, "pactl")
    assert cli.main(["mute"]) == 1
    assert voice.told and "NOT" in voice.told[0][-1]


def test_a_failed_mute_hotkey_is_shown_while_running(program, voice, engine, monkeypatch):
    monkeypatch.setattr(engine, "mute", lambda m: 1 / 0)
    assert cli.main(["mute"]) == 1
    assert voice.told and "NOT" in voice.told[0][-1]


def test_mute_without_notifications_installed(program, voice, monkeypatch):
    def missing(command, **k):
        raise FileNotFoundError(command[0])
    monkeypatch.setattr(cli.subprocess, "run", missing)
    assert cli.main(["mute"]) == 0 and voice.muted is True


def test_no_answer_is_a_message_and_never_a_second_toggle(program, voice, monkeypatch, capsys):
    def silent(*a):
        raise TimeoutError
    monkeypatch.setattr(cli, "send", silent)
    assert cli.main(["mute"]) == 1 and voice.muted is False
    assert "did not answer" in capsys.readouterr().err
