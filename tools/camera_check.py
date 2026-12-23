"""Check the camera lock with a person: sit, step out, sit back.   Takes about a minute. Restores the camera afterwards.

Writes reference/camera-check.avi (personal, git-ignored) and prints a verdict.
"""
import json
import time
from pathlib import Path

import cv2
import numpy as np

from slipring.audio import Player
from slipring.camera import Camera, CameraBusy, CameraMissing
from slipring.hands import HandTracker
from slipring.sounds import arrive

OUT = Path(__file__).resolve().parent.parent / "reference"


def background(frame):
    """Brightness of the areas beside the person: left fifth, and the top right corner."""
    h, w = frame.shape[:2]
    return np.array([frame[:int(h * .7), :w // 5].mean(), frame[:h // 2, int(w * .88):].mean()])


def sharpness(tracker, frame):
    tracker._face = None
    face = tracker._find_face(frame, 0.0)
    if face is None:
        return None
    x, y, w, h = (max(0, int(v)) for v in face)
    return float(cv2.Laplacian(cv2.cvtColor(frame[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())


def main():
    try:
        cam = Camera()
    except (CameraBusy, CameraMissing) as e:
        raise SystemExit(str(e))
    player, marks, started = Player(targets=(None,)), [], time.monotonic()
    video = cv2.VideoWriter(str(OUT / "camera-check.avi"), cv2.VideoWriter_fourcc(*"MJPG"), 30, (1920, 1080))
    last = 0.0

    def film(name, seconds, say):
        nonlocal last
        print(f"\n>>> {say}", flush=True)
        end, kept, count = time.monotonic() + seconds, [], 0
        while time.monotonic() < end:
            frame, t = cam.latest()
            if t > last:
                last, count = t, count + 1
                video.write(frame)
                if end - t < 1.5 and count % 3 == 0:
                    kept.append(frame)
            time.sleep(0.003)
        if not kept:
            raise SystemExit("The camera stopped sending pictures. Nothing measured.")
        still = np.median(kept, axis=0).astype(np.uint8)
        cv2.imwrite(str(OUT / f"check-{name}.png"), still)
        marks.append({"name": name, "until": round(time.monotonic() - started, 2), "fps": round(count / seconds, 1)})
        return still, kept[-1]

    try:
        auto, auto_sharp = film("auto", 6, "Sit normally, look at the screen. 6 seconds.")
        before = cam._read()
        print("\n>>> Locking. Stay still...", flush=True)
        cam.lock()
        locked = cam._locked
        seated, _ = film("seated", 4, "Locked. Stay seated. 4 seconds.")
        empty, _ = film("empty", 15, "STEP OUT now, chair back in place. Come back when you hear the chime. 15 seconds.")
        player.play(arrive())
        back, back_sharp = film("back", 14, "Sit back down and look at the screen. 14 seconds.")
        real = cam._read()
    finally:
        video.release()
        cam.close()
        player.close()
    tracker = HandTracker()
    change = lambda a, b: np.round(100 * (background(b) / background(a) - 1), 1).tolist()
    report = {"auto_values": before, "locked_values": locked, "read_back": real, "phases": marks,
              "background_change_percent": {"by locking": change(auto, seated), "stepping out": change(seated, empty),
                                            "sitting back": change(seated, back)},
              "face_sharpness": {"auto": sharpness(tracker, auto_sharp), "after returning": sharpness(tracker, back_sharp)}}
    (OUT / "camera-check.json").write_text(json.dumps(report, indent=1))
    print("\n" + json.dumps(report, indent=1))
    worst = max(abs(v) for pair in report["background_change_percent"].values() for v in pair)
    print(f"\nLargest background change: {worst}% (limit 5%). Camera settings are back to normal.")


if __name__ == "__main__":
    main()
