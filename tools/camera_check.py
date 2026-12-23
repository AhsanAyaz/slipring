"""Check the camera lock with a person: sit, step out, sit back.   Takes about 80 seconds. Restores the camera afterwards.

Writes reference/camera-check.avi (personal, git-ignored) and prints a verdict.
"""
import json
import time
from pathlib import Path

import cv2
import numpy as np

from slipring.audio import Player
from slipring.camera import Camera, CameraBusy, CameraMissing, sharpness
from slipring.hands import HandTracker
from slipring.sounds import arrive

OUT = Path(__file__).resolve().parent.parent / "reference"


def background(frame):
    """Brightness of the areas beside the person: left fifth, and the top right corner."""
    h, w = frame.shape[:2]
    return np.array([frame[:int(h * .7), :w // 5].mean(), frame[:h // 2, int(w * .88):].mean()])


def face_in(tracker, frame):
    tracker._face = None
    return tracker._find_face(frame, 0.0)


def main():
    try:
        cam = Camera()
    except (CameraBusy, CameraMissing) as e:
        raise SystemExit(str(e))
    tracker = HandTracker()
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
        auto, auto_frame = film("auto", 8, "Sit normally, look at the screen. 8 seconds.")
        before = cam._read()
        print("\n>>> Locking. Stay still, about 20 seconds. The picture will change...", flush=True)
        begun = time.monotonic()
        cam.lock(face_in(tracker, auto_frame))
        took = round(time.monotonic() - begun, 1)
        locked = cam._locked
        seated, seated_frame = film("seated", 4, "Locked. Stay seated. 4 seconds.")
        empty, _ = film("empty", 15, "STEP OUT now, chair back in place. Come back when you hear the chime. 15 seconds.")
        player.play(arrive())
        back, back_frame = film("back", 14, "Sit back down and look at the screen. 14 seconds.")
        real = cam._read()
    finally:
        video.release()
        cam.close()
        player.close()
    change = lambda a, b: np.round(100 * (background(b) / background(a) - 1), 1).tolist()
    colour = lambda f: f[::8, ::8].reshape(-1, 3).mean(0).round(1).tolist()
    detail = lambda f: (lambda face: round(sharpness(f, face), 1) if face else None)(face_in(tracker, f))
    report = {"lock_seconds": took, "auto_values": before, "locked_values": locked, "read_back": real, "phases": marks,
              "background_change_percent": {"by locking": change(auto, seated), "stepping out": change(seated, empty),
                                            "sitting back": change(seated, back)},
              "average_blue_green_red": {"auto": colour(auto), "locked": colour(seated)},
              "face_sharpness": {"auto": detail(auto_frame), "locked": detail(seated_frame), "back": detail(back_frame)}}
    (OUT / "camera-check.json").write_text(json.dumps(report, indent=1))
    print("\n" + json.dumps(report, indent=1))
    for name, pair in report["background_change_percent"].items():
        worst = max(abs(v) for v in pair)
        print(f"{'ok  ' if worst < 5 else 'FAIL'} background change {name}: {worst:.1f}% (limit 5%)")
    now = cam._read()
    print("Camera settings are back to normal." if now == before else f"Settings NOT fully restored: {before} -> {now}")


if __name__ == "__main__":
    main()
