"""EXPERIMENT: three original pings shaped to get past speech-only noise filters. Winner moves to sounds.py."""
import sys
import time

import numpy as np

from slipring.audio import Player
from slipring.sounds import RATE


def clock(s):
    return np.arange(int(s * RATE)) / RATE


def finish(w, t, attack, release=0.15):
    w = w * np.clip(t / attack, 0, 1) * np.clip((t[-1] - t) / release, 0, 1)
    return (w / np.abs(w).max() * 0.7).astype(np.float32)


def voiced(t, f0, formants):
    """Harmonics of f0 weighted by vowel-like resonances (centre Hz, width Hz, level)."""
    phase, out = 2 * np.pi * np.cumsum(f0) / RATE, 0
    for n in range(1, 24):
        f = n * f0
        gain = sum(a * np.exp(-(((f - c) / w) ** 2)) for c, w, a in formants) + 0.03
        out = out + gain * np.sin(n * phase) * (f < 7500)
    return out


def bell(t, hz, decay):
    return sum(a * np.sin(2 * np.pi * hz * r * t) * np.exp(-decay * d * t) for r, a, d in ((1, 1, 1), (2.01, .5, 1.5), (3.02, .25, 2.2)))


def low():
    t = clock(1.1)
    return finish(bell(t, 640, 3.2), t, 0.015)


def sung():
    t = clock(0.9)
    f0 = 300 + 180 * np.clip(t / 0.18, 0, 1) + 5 * np.sin(2 * np.pi * 5.5 * t)
    return finish(voiced(t, f0, ((500, 200, 1), (2300, 350, .7), (3100, 400, .4))) * np.exp(-1.8 * t) + .5 * bell(t, 1440, 5), t, 0.03)


def spoken():
    t = clock(1.0)
    hiss = np.diff(np.random.default_rng(5).normal(size=len(t) + 1)) * np.exp(-(((t - .05) / .035) ** 2)) * .8
    f0 = 270 - 50 * np.clip(t, 0, 1)
    tail = voiced(t, f0, ((330, 130, 1), (2400, 300, .8), (3200, 350, .5))) * np.clip((t - .08) / .03, 0, 1) * np.exp(-1.6 * t)
    return finish(hiss + tail + .35 * bell(t, 1890, 5) * (t > .08), t, 0.005)


SOUNDS = {"A low bell": low, "B sung chime": sung, "C spoken ching": spoken}
if __name__ == "__main__":
    player = Player()
    time.sleep(1)
    for name, make in SOUNDS.items():
        if len(sys.argv) > 1 and name[0] not in sys.argv[1].upper():
            continue
        for i in range(3):
            print(f"{name}: {i + 1} of 3", flush=True)
            player.play(make())
            time.sleep(3)
        print("-- pause --", flush=True)
        time.sleep(3)
    player.close()
