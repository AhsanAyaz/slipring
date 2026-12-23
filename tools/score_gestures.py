"""Replay a recording through the detector at live speed-equivalent.   file.mkv [hold] [every-nth-frame] [start s] [end s]"""
import json
import sys
from pathlib import Path

import cv2

from slipring.gesture import Event, HoldDetector
from slipring.hands import HandTracker

path = Path(sys.argv[1])
hold = float(sys.argv[2]) if len(sys.argv) > 2 else 0.4
nth = int(sys.argv[3]) if len(sys.argv) > 3 else 2
start, end = (float(a) for a in (sys.argv[4:6] or (0, 1e9)))
video, tracker, detector, fires, i = cv2.VideoCapture(str(path)), HandTracker(), HoldDetector(hold), [], int(start * 30)
video.set(cv2.CAP_PROP_POS_FRAMES, i)  # seek, so chunks scored in parallel do not each decode from the start
while video.grab() and i / 30 < end:
    if i % nth == 0 and i / 30 >= start:
        t = i / 30
        if detector.update(tracker.pose(video.retrieve()[1], t), t) is Event.FIRE:
            fires.append(round(t, 2))
    i += 1
print(f"{path.name}: {i / 30:.0f}s, hold {hold}s, {len(fires)} fires at {fires}")
cues = path.with_suffix(".json")
if cues.exists():
    want = [c["t"] for c in json.loads(cues.read_text()) if c["kind"] == "gesture" and start <= c["t"] < end]
    hit = [w for w in want if any(w <= f <= w + 3.5 for f in fires)]
    extra = [f for f in fires if not any(w <= f <= w + 3.5 for w in want)]
    print(f"  cued {len(want)}, caught {len(hit)}, missed at {[w for w in want if w not in hit]}, unwanted at {extra}")
