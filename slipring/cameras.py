"""Finds the cameras on this computer and lets the user choose one."""
import sys
from pathlib import Path

from . import config
from .config import SetupError

DEVICES = Path("/sys/class/video4linux")
LINKS = (Path("/dev/v4l/by-id"), Path("/dev/v4l/by-path"))  # best first: these survive a restart, /dev/video0 may not
OWN = "Slipring"


def name(device: str) -> str | None:
    """What a camera calls itself. The kernel gives "Name: Name", cut short."""
    try:
        return (DEVICES / Path(device).resolve().name / "name").read_text().split(":")[0].strip()
    except OSError:
        return None


def found() -> list[tuple[str, str]]:
    """(name, path) of every camera but Slipring's own. Extra devices of the same camera give no picture: left out."""
    lasting = {}
    for folder in LINKS:
        for link in sorted(folder.glob("*")):
            lasting.setdefault(link.resolve().name, str(link))
    cameras = []
    for device in sorted(DEVICES.glob("video*"), key=lambda d: int(d.name.removeprefix("video"))):
        try:
            main = (device / "index").read_text().strip() == "0"
        except OSError:  # unplugged just now
            continue
        called = name(device.name)
        if main and called and called != OWN:
            cameras.append((called, lasting.get(device.name, f"/dev/{device.name}")))
    return cameras


def _terminal() -> bool:
    return sys.stdin.isatty()


def _need() -> list[tuple[str, str]]:
    cameras = found()
    if not cameras:
        raise SetupError("No camera found. Is it plugged in and awake?")
    return cameras


def ask(home: Path, current: str = "") -> str:
    """Let the user choose, and remember it in the settings."""
    cameras = _need()
    if not _terminal():
        raise SetupError("Choose a camera first. Run this in a terminal: slipring camera")
    print("Which camera should Slipring use?")
    for number, (called, path) in enumerate(cameras, 1):
        now = "  (now)" if current and Path(path).resolve() == Path(current).resolve() else ""
        print(f"  {number}  {called}{now}")
    while True:
        try:
            typed = input(f"Number, 1 to {len(cameras)}: ").strip()
        except (EOFError, KeyboardInterrupt):
            raise SetupError("\nNo camera chosen.") from None
        if typed in map(str, range(1, len(cameras) + 1)):
            break
    called, path = cameras[int(typed) - 1]
    config.save_camera(path, home)
    print(f"Using {called}. To change it: slipring camera", flush=True)
    return path


def choose(setting: str, home: Path) -> str:
    """The camera to use: the one in the settings, else the only one there is, else ask."""
    if setting:
        return setting
    cameras = _need()
    return cameras[0][1] if len(cameras) == 1 else ask(home)
