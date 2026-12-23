"""Slipring's own sounds, synthesized from scratch."""
import numpy as np

RATE = 48000
VANISH_HZ = 1980
ARRIVE_HZ = 2470

# (frequency ratio, level, decay per second): inharmonic, so it rings like struck metal
PARTIALS = ((1, 1, 8), (1.008, 0.45, 7), (1.79, 0.4, 13), (3.13, 0.3, 22))
PING_PEAK = 0.7
HUM_PEAK = 0.2


def _clock(seconds):
    return np.arange(int(seconds * RATE)) / RATE


def _finish(wave, peak):
    return (wave / np.abs(wave).max() * peak).astype(np.float32)


def ping(base_hz: float) -> np.ndarray:
    seconds = 0.7
    t = _clock(seconds)
    ring = sum(level * np.sin(2 * np.pi * base_hz * r * t) * np.exp(-decay * t) for r, level, decay in PARTIALS)
    strike = np.random.default_rng(3).normal(size=len(t)) * 0.8 * np.exp(-t * 220)
    envelope = np.minimum(t / 0.0008, 1) * np.minimum((seconds - t) / 0.1, 1)
    return _finish((ring + strike) * envelope, PING_PEAK)


def hum(seconds: float) -> np.ndarray:
    t = _clock(seconds)
    tone = np.sin(2 * np.pi * 110 * t) + 0.5 * np.sin(2 * np.pi * 165.5 * t) + 0.25 * np.sin(2 * np.pi * 331 * t)
    return _finish(tone * (t / seconds) ** 2 * np.minimum((seconds - t) / 0.004, 1), HUM_PEAK)
