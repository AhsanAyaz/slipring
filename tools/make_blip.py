"""Make the 0.28 s blip from the user's recipe: rising FM chirp, two-tone ping, snap of air.   [output.wav]"""
import sys
import wave

import numpy as np

from slipring.config import HOME
from slipring.sounds import EFFECT_PEAK, RATE

LENGTH = 0.28


def blip() -> np.ndarray:
    t = np.arange(round(LENGTH * RATE)) / RATE
    ramp = lambda start, end, rise, fall: np.clip((t - start) / rise, 0, 1) * np.clip((end - t) / fall, 0, 1)

    # 0-110 ms: 520 to 2900 Hz, exponentially, modulated at 2.5 times the carrier
    x = np.clip(t / 0.110, 0, 1)
    phase = 2 * np.pi * np.cumsum(520 * (2900 / 520) ** x) / RATE
    chirp = np.sin(phase + (2.2 - 1.4 * x) * np.sin(2.5 * phase)) * ramp(0, 0.110, 0.004, 0.020)

    # 95-260 ms: the lock-in ping
    p = np.clip(t - 0.095, 0, None)
    ping = (np.sin(2 * np.pi * 1760 * p) + 0.6 * np.sin(2 * np.pi * 2637 * p)) * np.exp(-24 * p) * ramp(0.095, 0.260, 0.002, 0.030)

    # 0-75 ms: noise around 3200 Hz
    noise = np.fft.rfft(np.random.default_rng(7).normal(size=len(t)))
    noise = np.fft.irfft(noise * np.exp(-(((np.fft.rfftfreq(len(t), 1 / RATE) - 3200) / 1100) ** 2)), len(t))
    air = noise / np.abs(noise).max() * np.exp(-t / 0.022) * ramp(0, 0.075, 0.001, 0.015)

    mix = 0.75 * chirp + 0.65 * ping + 0.45 * air
    return (mix / np.abs(mix).max() * EFFECT_PEAK).astype(np.float32)


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else str(HOME / "sounds/blip.wav")
    with wave.open(path, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
        w.writeframes((blip() * 32767).round().astype("<i2").tobytes())
    print(path)
