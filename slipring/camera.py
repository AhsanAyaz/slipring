"""Reads the webcam on its own thread, and locks exposure, white balance and focus. Never pans, tilts or zooms."""
import json
import logging
import os
import subprocess
import threading
import time
from pathlib import Path

import cv2
import numpy as np

SAVED = Path.home() / ".local/state/slipring/camera.json"
AUTO_OFF = {"auto_exposure": 1, "white_balance_automatic": 0, "focus_automatic_continuous": 0}  # exposure 1 is Manual
MANUAL = ("exposure_time_absolute", "gain", "white_balance_temperature", "focus_absolute")
LONGEST = 333    # exposure in 0.1 ms; longer would drop below 30 frames a second
MAX_GAIN = 64
FRESH = 0.5      # seconds before the picture counts as stalled
log = logging.getLogger(__name__)


class CameraMissing(RuntimeError):
    pass


class CameraBusy(RuntimeError):
    def __init__(self, program: str, pid: int):
        super().__init__(f"The camera is in use by {program} (process {pid}). Close it there, then start Slipring again.")
        self.program, self.pid = program, pid


def _open(device):
    cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
    for prop, value in ((cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG")), (cv2.CAP_PROP_FRAME_WIDTH, 1920),
                        (cv2.CAP_PROP_FRAME_HEIGHT, 1080), (cv2.CAP_PROP_FPS, 30), (cv2.CAP_PROP_BUFFERSIZE, 1)):
        cap.set(prop, value)
    return cap


def _holder(device):
    """The (program, pid) using the device, if any. Desktop media services are named only if nothing else has it."""
    pids = [int(p) for p in subprocess.run(["fuser", device], capture_output=True, text=True).stdout.split()]
    found = [(subprocess.run(["ps", "-o", "comm=", "-p", str(p)], capture_output=True, text=True).stdout.strip(), p)
             for p in pids if p != os.getpid()]
    return min(found, key=lambda f: f[0] in ("pipewire", "wireplumber"), default=None)


def match_exposure(target: float, measure, apply, exposure: int, gain: int) -> tuple[int, int]:
    """Adjust exposure, then gain, until measure() is within 2% of target. Returns the best pair, applied."""
    best = None
    for _ in range(10):
        apply(exposure, gain)
        now = measure()
        error = abs(now / target - 1)
        if best is None or error < best[0]:
            best = (error, exposure, gain)
        if error <= 0.01:
            break
        light = exposure * gain * float(np.clip(target / max(now, 1), 0.3, 3)) ** 2.2  # pixel values are gamma encoded
        gain = int(np.clip(np.ceil(light / LONGEST), 1, MAX_GAIN))
        exposure = int(np.clip(round(light / gain), 1, LONGEST))
    if best[1:] != (exposure, gain) or error > 0.01:
        apply(*best[1:])
    return best[1:]


class Camera:
    def __init__(self, device: str = "/dev/video0", saved: Path = SAVED, opener=_open, settle: float = 0.5):
        self._device, self._saved, self._opener, self._settle = device, saved, opener, settle
        self._newest, self._locked, self._closing = None, None, threading.Event()
        self._cap = None
        if saved.exists():  # a previous run was killed while locked
            self.restore()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        end = time.monotonic() + 4
        while self._newest is None and time.monotonic() < end:
            holder = _holder(device) if time.monotonic() > end - 2.5 else None
            if holder:
                self._stop()
                raise CameraBusy(*holder)
            time.sleep(0.02)
        if self._newest is None:
            self._stop()
            raise CameraMissing(f"No picture from {device}. Is the camera plugged in and awake?")

    # Frames

    def _run(self):
        first = True
        while not self._closing.is_set():
            self._cap = self._opener(self._device)
            working = False
            while not self._closing.is_set():
                got, frame = self._cap.read()
                if not got:
                    break
                if not working and not first and self._locked:  # replugged cameras forget their settings
                    self._apply(self._locked)
                working, first = True, False
                self._newest = (frame, time.monotonic())
            self._cap.release()
            self._closing.wait(1)

    def latest(self) -> tuple[np.ndarray, float] | None:
        return self._newest

    @property
    def ok(self) -> bool:
        return self._newest is not None and time.monotonic() - self._newest[1] < FRESH

    def _stop(self):
        self._closing.set()
        self._thread.join(timeout=3)

    # Settings

    def _read(self) -> dict[str, int]:
        out = subprocess.run(["v4l2-ctl", "-d", self._device, "--get-ctrl=" + ",".join((*AUTO_OFF, *MANUAL))],
                             capture_output=True, text=True, check=True).stdout
        return {name: int(value.split()[0]) for name, value in (line.split(":", 1) for line in out.splitlines() if ":" in line)}

    def _write(self, name: str, value: int) -> bool:
        done = subprocess.run(["v4l2-ctl", "-d", self._device, f"--set-ctrl={name}={value}"], capture_output=True, text=True)
        if done.returncode:
            log.warning("Camera refused %s=%s: %s", name, value, done.stderr.strip())
        return done.returncode == 0

    def _apply(self, values: dict[str, int]):
        for name in (*AUTO_OFF, *MANUAL):  # automatic modes off first, or the values are ignored
            self._write(name, values[name])

    def brightness(self) -> float:
        """Typical picture brightness once the camera has reacted to a change, over a few frames."""
        time.sleep(self._settle)
        levels = []
        for _ in range(5):
            levels.append(float(self._newest[0][::8, ::8].mean()))
            time.sleep(self._settle / 10)
        return float(np.median(levels))

    def lock(self):
        """Hold the current automatic exposure, white balance and focus."""
        target = self.brightness()
        now = self._read()
        if not self._saved.exists():
            self._saved.parent.mkdir(parents=True, exist_ok=True)
            part = self._saved.with_suffix(".part")
            part.write_text(json.dumps(now))
            part.replace(self._saved)
        locked = now | AUTO_OFF
        self._apply(locked)

        def expose(exposure, gain):
            for name, value in (("exposure_time_absolute", exposure), ("gain", gain)):
                if locked[name] != value:
                    self._write(name, value)
                    locked[name] = value
        match_exposure(target, self.brightness, expose, min(now["exposure_time_absolute"], LONGEST), now["gain"])
        self._locked = locked

    def restore(self):
        """Put back the settings from before lock(). Safe to call at any time."""
        self._locked = None
        if not self._saved.exists():
            return
        try:
            originals = {k: int(v) for k, v in json.loads(self._saved.read_text()).items() if k in (*AUTO_OFF, *MANUAL)}
        except (ValueError, AttributeError, TypeError):
            log.warning("Ignoring a damaged %s", self._saved)
            self._saved.unlink()
            return
        for name in MANUAL:
            if name in originals:
                self._write(name, originals[name])
        if all([self._write(name, originals[name]) for name in AUTO_OFF if name in originals]):
            self._saved.unlink()

    def close(self):
        self.restore()
        self._stop()
