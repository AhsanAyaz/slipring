"""Record cued test footage into reference/ (git-ignored, no audio).   gestures | fidget"""
import json
import subprocess
import sys
import time

import numpy as np

from slipring.audio import Player
from slipring.sounds import RATE

PLANS = {
    "gestures": [("gesture", f"GESTURE {i + 1} of 20: hold until the low beep", 1.8, 3.2 + (i % 3) * 0.6) for i in range(20)],
    "fidget": [("other", text, 0, 40) for text in (
        "Talk to the camera as if teaching",
        "Adjust your glasses a few times",
        "Adjust your headphones, take them off, put them back on",
        "Scratch your forehead, temple, nose and hair",
        "Rest your head on your hand and think",
        "Talk with big hand movements",
        "Drink something",
        "Point at the camera, count on your fingers, thumbs up",
        "Wipe your forehead, rub your eyes",
        "Lean in, lean back, look away, look at a second screen",
        "Type and use the mouse",
        "Shade your eyes with your hand, wave hello",
        "Talk again, touching your face when it feels natural",
        "Fix your hair, both hands",
        "Just work normally")],
}


def beep(hz, seconds=0.15):
    t = np.arange(int(seconds * RATE)) / RATE
    return (0.3 * np.sin(2 * np.pi * hz * t) * np.minimum(1, (seconds - t) / 0.03)).astype(np.float32)


if len(sys.argv) != 2 or sys.argv[1] not in PLANS:
    raise SystemExit(__doc__)
name = sys.argv[1]
if subprocess.run(["fuser", "-s", "/dev/video0"]).returncode == 0:
    raise SystemExit("The camera is in use. In Meet switch to Slipring, close OBS, then run this again.")

player = Player(targets=(None,))  # local only, never into a call
steps, out = PLANS[name], f"reference/{name}.mkv"
total = 3 + sum(on + off for _, _, on, off in steps) + 1
print(f"Get in frame. Recording {total / 60:.1f} minutes to {out}. Ctrl+C to stop.", flush=True)
time.sleep(4)
recorder = subprocess.Popen(
    ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "v4l2", "-input_format", "mjpeg", "-video_size", "1920x1080",
     "-framerate", "30", "-i", "/dev/video0", "-t", str(total), "-pix_fmt", "yuv420p", "-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23", out],
    stdin=subprocess.DEVNULL)
start, cues = time.monotonic(), []
try:
    time.sleep(3)
    for kind, text, on, off in steps:
        if recorder.poll() is not None:
            raise SystemExit("Recording stopped early; see the message above.")
        cues.append({"t": round(time.monotonic() - start, 2), "kind": kind, "text": text})
        print(text, flush=True)
        subprocess.run(["notify-send", "-t", "3000", "Slipring", text], check=False)
        player.play(beep(880))
        if on:
            time.sleep(on)
            player.play(beep(440))
        time.sleep(off)
    recorder.wait(timeout=20)
except KeyboardInterrupt:
    recorder.terminate()
    recorder.wait()
finally:
    with open(f"reference/{name}.json", "w") as f:
        json.dump(cues, f, indent=1)
    player.close()
print("Done.")
