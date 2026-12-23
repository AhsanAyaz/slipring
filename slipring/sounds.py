"""Slipring's own sounds, synthesized from scratch.

They are voice-like on purpose: Google Meet's noise cancellation removes anything that does not resemble speech.
"""
import numpy as np

RATE = 48000
EFFECT_PEAK = 0.7
HUM_PEAK = 0.2


def _clock(seconds):
    return np.arange(int(seconds * RATE)) / RATE


def _finish(wave, t, attack, release, peak):
    wave = wave * np.clip(t / attack, 0, 1) * np.clip((t[-1] - t) / release, 0, 1)
    return (wave / np.abs(wave).max() * peak).astype(np.float32)


def _voiced(f0, resonances):
    """Harmonics of a moving pitch, weighted by vowel-like resonances (centre Hz, width Hz, level)."""
    phase, out = 2 * np.pi * np.cumsum(f0) / RATE, 0
    for n in range(1, 24):
        f = n * f0
        gain = sum(level * np.exp(-(((f - centre) / width) ** 2)) for centre, width, level in resonances) + 0.03
        out = out + gain * np.sin(n * phase) * (f < 7500)
    return out


def _bell(t, hz, decay):
    partials = ((1, 1, 1), (2.01, 0.5, 1.5), (3.02, 0.25, 2.2))
    return sum(level * np.sin(2 * np.pi * hz * r * t) * np.exp(-decay * d * t) for r, level, d in partials)


def vanish() -> np.ndarray:
    """A short hiss that strikes into a falling, ringing tone."""
    t = _clock(1.0)
    noise = np.diff(np.random.default_rng(5).normal(size=len(t) + 1))
    hiss = noise * np.exp(-(((t - 0.05) / 0.035) ** 2)) * 0.8
    tone = _voiced(270 - 50 * t, ((330, 130, 1), (2400, 300, 0.8), (3200, 350, 0.5)))
    tail = tone * np.clip((t - 0.08) / 0.03, 0, 1) * np.exp(-1.6 * t)
    return _finish(hiss + tail + 0.35 * _bell(t, 1890, 5) * (t > 0.08), t, 0.005, 0.15, EFFECT_PEAK)


def arrive() -> np.ndarray:
    """A chime with a quickly rising, sung tone underneath."""
    t = _clock(0.9)
    f0 = 300 + 180 * np.clip(t / 0.18, 0, 1) + 5 * np.sin(2 * np.pi * 5.5 * t)
    tone = _voiced(f0, ((500, 200, 1), (2300, 350, 0.7), (3100, 400, 0.4)))
    return _finish(tone * np.exp(-1.8 * t) + 0.5 * _bell(t, 1440, 5), t, 0.03, 0.15, EFFECT_PEAK)


def ready() -> np.ndarray:
    """A short beep for the user: the room photo is taken."""
    t = _clock(0.35)
    return _finish(_bell(t, 880, 6), t, 0.005, 0.1, HUM_PEAK * 2)


def hum(seconds: float) -> np.ndarray:
    t = _clock(seconds)
    tone = np.sin(2 * np.pi * 110 * t) + 0.5 * np.sin(2 * np.pi * 165.5 * t) + 0.25 * np.sin(2 * np.pi * 331 * t)
    return _finish(tone * (t / seconds) ** 2, t, 0.004, 0.004, HUM_PEAK)
