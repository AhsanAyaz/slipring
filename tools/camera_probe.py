"""Learn how this camera really reacts to its settings. Sit still, about 50 seconds. Everything is put back at the end.

Writes reference/probe.json and reference/probe/*.jpg (personal, git-ignored).
"""
import json
import subprocess
import sys
import time
from pathlib import Path

import cv2

from slipring.camera import AUTO_OFF, Camera, CameraBusy, CameraMissing

OUT = Path(__file__).resolve().parent.parent / "reference"
NAMES = ("auto_exposure", "white_balance_automatic", "focus_automatic_continuous", "exposure_time_absolute", "gain",
         "white_balance_temperature", "red_balance", "blue_balance", "focus_absolute")
# (label, settings to write, seconds). Each group ends by handing that setting back to the camera.
STEPS = [
    ("auto", {}, 5),
    ("focus auto off", {"focus_automatic_continuous": 0}, 2),
    ("focus 3", {"focus_absolute": 3}, 1.5),
    *[(f"focus {f}", {"focus_absolute": f}, 1.2) for f in (0, 8, 15, 25, 40)],
    ("focus auto on", {"focus_automatic_continuous": 1}, 3),
    ("wb auto off", {"white_balance_automatic": 0}, 2.5),
    ("wb 3700", {"white_balance_temperature": 3700}, 2),
    ("wb 5500", {"white_balance_temperature": 5500}, 2),
    ("red 90", {"red_balance": 90}, 1.5),
    ("blue 90", {"blue_balance": 90}, 1.5),
    ("wb auto on", {"white_balance_automatic": 1}, 3),
    ("exposure auto off", {"auto_exposure": 1}, 2.5),
    ("exposure 330 gain 1", {"exposure_time_absolute": 330, "gain": 1}, 1.5),
    *[(f"gain {g}", {"gain": g}, 1.2) for g in (8, 16, 32)],
    ("exposure 165", {"exposure_time_absolute": 165}, 1.5),
    ("exposure auto on", {"auto_exposure": 0}, 3),
]


def ctl(*args):
    return subprocess.run(["v4l2-ctl", "-d", "/dev/video0", *args], capture_output=True, text=True)


def values():
    lines = ctl("--get-ctrl=" + ",".join(NAMES)).stdout.splitlines()
    return {k: int(v.split()[0]) for k, v in (line.split(":", 1) for line in lines if ":" in line)}


def main(pace=1.0):
    try:
        cam = Camera()
    except (CameraBusy, CameraMissing) as e:
        raise SystemExit(str(e))
    before, results = values(), []
    (OUT / "probe").mkdir(exist_ok=True)
    print("Sit still and look at the screen, about 50 seconds. The picture will change a lot; that is the test.", flush=True)
    try:
        for i, (label, settings, seconds) in enumerate(STEPS):
            print(f"  {i + 1}/{len(STEPS)} {label}", flush=True)
            refused = [e for k, v in settings.items() if (e := ctl(f"--set-ctrl={k}={v}").stderr.strip())]
            start, last, series = time.monotonic(), 0, []
            while time.monotonic() - start < seconds * pace:
                frame, t = cam.latest()
                if t - last > 0.1:
                    last = t
                    middle = cv2.cvtColor(frame[100:700, 800:1400], cv2.COLOR_BGR2GRAY)
                    sharp = cv2.Laplacian(cv2.GaussianBlur(middle, (0, 0), 1.5), cv2.CV_32F).var() / middle.mean() ** 2 * 1e5
                    series.append([round(t - start, 2), *(round(float(c), 1) for c in frame[::8, ::8].reshape(-1, 3).mean(0)),
                                   round(float(sharp), 1)])
                time.sleep(0.005)
            cv2.imwrite(str(OUT / "probe" / f"{i:02d} {label}.jpg"), frame)
            results.append({"step": label, "refused": refused, "reads_back": values(), "t_b_g_r_sharp": series})
    finally:
        for name, off in AUTO_OFF.items():  # manual values are ignored while automatic is on
            ctl(f"--set-ctrl={name}={off}")
        for name in reversed(NAMES):  # values first, automatic modes last
            ctl(f"--set-ctrl={name}={before[name]}")
        after = values()
        cam.close()
    (OUT / "probe.json").write_text(json.dumps(results))
    print("Done. Camera settings are back to normal." if after == before else f"NOT fully restored: {before} -> {after}")


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 1.0)
