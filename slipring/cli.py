"""The slipring command: run | camera | toggle | retake | mute | status | quit"""
import json
import signal
import subprocess
import sys
import threading
from pathlib import Path

from .control import SOCKET, AlreadyRunning, NotRunning, Server, send

RETAKE_PATIENCE = 30  # seconds to step out after pressing the key
REMINDER = """Slipring. Before you start:
  - Wear headphones, or the call will hear the sounds twice.
  - Turn the camera's own AI tracking off.
  - In the call, choose camera "Slipring", mic "Slipring-Mic", and your headphones as speaker.
"""


def commands(engine) -> dict:
    def toggle():
        ok = engine.toggle()
        return {"ok": ok, "message": "" if ok else "Not now: still starting, mid-blink, or the camera has stopped."}

    def retake():
        ok = engine.retake(patience=RETAKE_PATIENCE)
        return {"ok": ok, "message": f"Step out within {RETAKE_PATIENCE} seconds." if ok else "Not now: still starting."}

    def mute():
        engine.check_mic()  # another program may have changed it
        muted = not engine.status()["mic_muted"]
        engine.mute(muted)
        return {"ok": True, "message": "Mic muted." if muted else "Mic live."}

    def quit():
        engine.stop()
        return {"ok": True, "message": "Stopping."}
    return {"toggle": toggle, "retake": retake, "mute": mute, "status": lambda: {"ok": True} | engine.status(), "quit": quit}


def _assemble():
    from .app import assemble
    return assemble


def _start_label(settings):
    """The label runs under the system Python, which has GTK."""
    try:
        return subprocess.Popen(["/usr/bin/python3", str(Path(__file__).with_name("indicator.py")),
                                 settings.indicator_corner, settings.indicator_monitor],
                                stdin=subprocess.PIPE, text=True)
    except OSError as e:
        print(f"No on-screen label: {e}", file=sys.stderr)


def _feed_label(engine, label, done, clean):
    """Keeps the label up to date. Closing it without "quit" makes it say that Slipring has stopped."""
    try:
        while not done.wait(0.1):
            label.stdin.write(json.dumps(engine.status()) + "\n")
            label.stdin.flush()
        if clean.is_set():
            label.stdin.write(json.dumps({"quit": True}) + "\n")
        label.stdin.close()
    except OSError:
        print("The on-screen label has stopped. Your mic may still be live while you are invisible.", file=sys.stderr)


def _end(label):
    try:
        label.wait(timeout=3)
    except subprocess.TimeoutExpired:
        label.kill()


def _notify(text: str):
    """For a hotkey: it has no terminal to print to."""
    if not sys.stdout.isatty():
        try:
            subprocess.run(["notify-send", "Slipring", text], check=False)
        except OSError:
            pass


def _mute_failed(why) -> int:
    print(why, file=sys.stderr)
    _notify(f"The mic was NOT changed. {why}")
    return 1


def _mute_without_slipring(why: str) -> int:
    """The virtual mic outlives Slipring, so its mute key must too."""
    from . import audio, config
    try:
        mic = audio.VirtualMic(config.load(config.HOME).mic)
        state = mic.state()
        if state.lost:
            raise NotRunning
        mic.mute_voice(not state.muted)
    except (config.ConfigError, RuntimeError, subprocess.SubprocessError, OSError) as e:
        return _mute_failed(e)
    text = f"{why} Slipring-Mic is now {'LIVE' if state.muted else 'MUTED'}."
    print(text)
    _notify(text)
    return 0


def run() -> int:
    from . import cameras, config
    from .audio import MicMissing
    from .camera import CameraBusy, CameraMissing

    try:
        config.create(config.HOME)
        settings = config.load(config.HOME)
        print(REMINDER, flush=True)
        running = {}
        server = Server(running, SOCKET)  # first, so a second start never touches the camera
    except (config.ConfigError, AlreadyRunning) as e:
        print(e, file=sys.stderr)
        return 1
    try:
        settings.camera = cameras.choose(settings.camera, config.HOME)
        with _assemble()(settings, say=lambda text: print(text, flush=True)) as engine:
            for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                signal.signal(number, lambda *_: engine.stop())
            running.update(commands(engine))
            label, done, clean = _start_label(settings), threading.Event(), threading.Event()
            if label:
                feeder = threading.Thread(target=_feed_label, args=(engine, label, done, clean), daemon=True)
                feeder.start()
            try:
                engine.run()
                clean.set()
            finally:
                done.set()
                if label:
                    feeder.join(timeout=2)
                    if clean.is_set():
                        _end(label)
            muted = engine.status()["mic_muted"]
    except (CameraBusy, CameraMissing, MicMissing, config.SetupError) as e:
        print(e, file=sys.stderr)
        return 1
    finally:
        server.close()
    print(f"Stopped. The camera's settings are back to normal. Slipring-Mic is still {'MUTED' if muted else 'LIVE'}.")
    return 0


def choose_camera() -> int:
    from . import cameras, config
    try:
        config.create(config.HOME)
        cameras.ask(config.HOME, current=config.load(config.HOME).camera)
    except (config.ConfigError, config.SetupError) as e:
        print(e, file=sys.stderr)
        return 1
    try:
        send("status", SOCKET)
        print("Slipring is running. The new camera is used the next time you start it.")
    except NotRunning:
        pass
    return 0


def main(arguments=None) -> int:
    arguments = sys.argv[1:] if arguments is None else arguments
    if arguments == ["run"]:
        return run()
    if arguments == ["camera"]:
        return choose_camera()
    if len(arguments) != 1 or arguments[0] not in ("toggle", "retake", "mute", "status", "quit"):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        answer = send(arguments[0], SOCKET)
    except NotRunning as e:
        if arguments[0] == "mute":
            return _mute_without_slipring("Slipring is not running.")
        print(e, file=sys.stderr)
        return 1
    except (OSError, ValueError):  # it may still have acted, so never try a mute again here
        text = "Slipring did not answer. Check the label, or restart it."
        print(text, file=sys.stderr)
        _notify(text)
        return 1
    if arguments[0] == "mute" and not answer["ok"]:
        return _mute_without_slipring("Slipring is starting.") if answer.get("starting") else _mute_failed(answer["message"])
    if arguments[0] == "status" and answer["ok"]:
        print(f"{answer['state']}, mic {'muted' if answer['mic_muted'] else 'live'}, {answer['fps']} pictures a second")
        print(*answer["warnings"], sep="\n", end="\n" if answer["warnings"] else "")
    elif answer.get("message"):
        print(answer["message"], file=sys.stdout if answer["ok"] else sys.stderr)
    return 0 if answer["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
