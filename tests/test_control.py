import json
import os
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager

import pytest

from slipring import cli, config
from slipring.control import AlreadyRunning, NotRunning, Server, send
from slipring.indicator import describe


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
        try:
            yield engine
        finally:
            events.append("camera restored")
    monkeypatch.setattr(cli, "_assemble", lambda: assemble)
    monkeypatch.setattr(cli, "SOCKET", path)
    monkeypatch.setattr(config, "HOME", tmp_path / "config")
    monkeypatch.setattr(cli, "_start_label", lambda settings: None)
    return engine, events


def test_quit_restores_the_camera(program, path):
    _, events = program
    threading.Thread(target=lambda: (time.sleep(0.5), send("quit", path))).start()
    assert cli.main(["run"]) == 0
    assert events == ["camera open", "camera restored"] and not path.exists()


def test_run_creates_the_settings_and_reminds(program, path, tmp_path, capsys):
    threading.Thread(target=lambda: (time.sleep(0.5), send("quit", path))).start()
    cli.main(["run"])
    said = capsys.readouterr().out.lower()
    assert "headphones" in said and "tracking" in said
    assert (tmp_path / "config/config.toml").exists()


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
    ("STARTING", False, [], "", []),
    ("GONE", False, ["Camera stopped."], "INVISIBLE, MIC LIVE", ["Camera stopped."]),
])
def test_label_text(state, muted, warnings, label, below):
    assert describe({"state": state, "mic_muted": muted, "warnings": warnings}) == (label, below)
