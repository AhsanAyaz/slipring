"""Time the outline and the effect at 1080p.   Limits: outline p95 20 ms, effect p95 12 ms."""
import sys
import time

import cv2
import numpy as np

from slipring.blink import Blink
from slipring.matte import Matte
from slipring.state import Kind, Shot

video = cv2.VideoCapture(sys.argv[1] if len(sys.argv) > 1 else "reference/take2.mkv")
frames = [video.read()[1] for _ in range(60)]
matte, effect = Matte(), Blink()
shots = [*(Shot(Kind.BLINK, i) for i in range(4)), Shot(Kind.SHUDDER, 0), Shot(Kind.FADE, 2)]
times = {"outline": []} | {f"{s.kind.name.lower()} {s.step}": [] for s in shots}
for n in range(300):
    frame = frames[n % 60]
    a = time.perf_counter()
    person = matte.update(frame)
    b = time.perf_counter()
    shot = shots[n % len(shots)]
    effect.render(shot, frames[0], frame if shot.needs_live else None, person if shot.kind is Kind.BLINK else None)
    c = time.perf_counter()
    if n >= 30:
        times["outline"].append(b - a)
        times[f"{shot.kind.name.lower()} {shot.step}"].append(c - b)
print("outline on", "GPU" if matte.on_gpu else "CPU", "| effect on", effect._gl.info["GL_RENDERER"])
for name, t in times.items():
    print(f"{name:10} median {np.median(t) * 1e3:5.1f} ms   p95 {np.percentile(t, 95) * 1e3:5.1f} ms")
