import numpy as np

from slipring.sounds import ARRIVE_HZ, RATE, VANISH_HZ, hum, ping


def dominant_hz(s):
    spectrum = np.abs(np.fft.rfft(s * np.hanning(len(s))))
    return np.fft.rfftfreq(len(s), 1 / RATE)[spectrum.argmax()]


def test_ping_is_short_clean_and_bright():
    s = ping(VANISH_HZ)
    assert s.dtype == np.float32 and len(s) == int(0.7 * 48000)
    assert np.abs(s).max() <= 1.0 and abs(s[-1]) < 1e-3
    assert abs(dominant_hz(s) - 1980) < 25


def test_arrive_differs_from_vanish():
    assert ARRIVE_HZ != VANISH_HZ
    assert abs(dominant_hz(ping(ARRIVE_HZ)) - 2470) < 25


def test_hum_swells_and_is_quieter_than_the_ping():
    s = hum(0.4)
    assert s.dtype == np.float32 and len(s) == int(0.4 * 48000)
    q = len(s) // 4
    assert np.abs(s[:q]).max() < np.abs(s[-q:]).max() < np.abs(ping(VANISH_HZ)).max()
