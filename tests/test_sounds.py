import numpy as np
import pytest

from slipring.sounds import RATE, arrive, hum, vanish


@pytest.mark.parametrize("make", [vanish, arrive])
def test_effect_is_clean_and_about_a_second(make):
    s = make()
    assert s.dtype == np.float32 and 0.8 <= len(s) / 48000 <= 1.1
    assert np.isfinite(s).all() and np.abs(s).max() == pytest.approx(0.7, abs=1e-3)
    assert abs(s[0]) < 1e-3 and abs(s[-1]) < 1e-3


@pytest.mark.parametrize("make", [vanish, arrive])
def test_effect_sits_in_the_speech_band(make):
    """Meet's noise filter removed a bright metallic ping; voice-like ones got through."""
    s = make()
    power = np.abs(np.fft.rfft(s)) ** 2
    hz = np.fft.rfftfreq(len(s), 1 / RATE)
    assert power[(hz > 150) & (hz < 4000)].sum() / power.sum() > 0.75


def test_vanish_and_arrive_are_different_sounds():
    a, b = vanish(), arrive()
    n = min(len(a), len(b))
    assert abs(np.corrcoef(a[:n], b[:n])[0, 1]) < 0.3


def test_hum_swells_and_is_quieter_than_the_effect():
    s = hum(0.4)
    assert s.dtype == np.float32 and len(s) == int(0.4 * 48000)
    q = len(s) // 4
    assert np.abs(s[:q]).max() < np.abs(s[-q:]).max() < np.abs(vanish()).max()
