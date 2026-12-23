import itertools

import pytest

from slipring.state import Kind, Machine, State

LIVE, ROOM, BLINK, FADE, SHUDDER = Kind.LIVE, Kind.ROOM, Kind.BLINK, Kind.FADE, Kind.SHUDDER


def kinds(m, n):
    return [(s.kind, s.step) for s in (m.tick() for _ in range(n))]


@pytest.fixture
def present():
    return Machine(State.PRESENT)


@pytest.fixture
def gone():
    return Machine()


def test_starts_gone_and_shows_only_the_room(gone):
    assert gone.state is State.GONE
    assert kinds(gone, 3) == [(ROOM, 0)] * 3


def test_present_shows_the_camera(present):
    assert kinds(present, 3) == [(LIVE, 0)] * 3


def test_vanish_sequence(present):
    assert present.toggle(True, True) is True
    assert present.state is State.VANISHING
    assert kinds(present, 5) == [(BLINK, 0), (BLINK, 1), (BLINK, 2), (BLINK, 3), (SHUDDER, 0)]
    assert present.state is State.GONE


def test_shudder_lasts_ten_frames_then_room(present):
    present.toggle(True, True)
    kinds(present, 4)
    assert kinds(present, 11) == [(SHUDDER, i) for i in range(10)] + [(ROOM, 0)]


def test_arrive_is_reversed_without_shudder(gone):
    assert gone.toggle(True, True) is True
    assert gone.state is State.ARRIVING
    assert kinds(gone, 5) == [(BLINK, 3), (BLINK, 2), (BLINK, 1), (BLINK, 0), (LIVE, 0)]
    assert gone.state is State.PRESENT


def test_only_body_step_fade_and_live_need_live_pixels(present):
    present.toggle(True, True)
    shots = [present.tick() for _ in range(15)]
    present.toggle(False, True)
    shots += [present.tick() for _ in range(6)]
    assert {s.kind for s in shots} == set(Kind)
    for s in shots:
        assert s.needs_live is (s.kind in (LIVE, FADE) or (s.kind, s.step) == (BLINK, 0)), s


@pytest.mark.parametrize("start", [State.PRESENT, State.GONE])
@pytest.mark.parametrize("matte_ok, frames", [(True, 4), (False, 5)])
def test_toggle_during_blink_or_fade_is_refused_and_changes_nothing(start, matte_ok, frames):
    m, untouched = Machine(start), Machine(start)
    m.toggle(matte_ok, True), untouched.toggle(matte_ok, True)
    for _ in range(frames):
        assert m.toggle(True, True) is False
        assert m.tick() == untouched.tick()
    assert kinds(m, 12) == kinds(untouched, 12)


def test_toggle_during_shudder_starts_arriving(present):
    present.toggle(True, True)
    kinds(present, 6)
    assert present.toggle(True, True) is True
    assert kinds(present, 5) == [(BLINK, 3), (BLINK, 2), (BLINK, 1), (BLINK, 0), (LIVE, 0)]


def test_bad_matte_uses_five_frame_fade(present, gone):
    present.toggle(False, True)
    assert kinds(present, 6) == [(FADE, i) for i in range(5)] + [(ROOM, 0)]
    gone.toggle(False, True)
    assert kinds(gone, 6) == [(FADE, i) for i in (4, 3, 2, 1, 0)] + [(LIVE, 0)]


def test_cannot_arrive_without_camera(gone):
    assert gone.toggle(True, False) is False
    assert kinds(gone, 3) == [(ROOM, 0)] * 3


def test_can_vanish_without_camera(present):
    assert present.toggle(True, False) is True
    kinds(present, 5)
    assert present.state is State.GONE


def test_no_live_pixels_while_gone_for_any_order_of_toggles():
    for toggles in itertools.product([None, True, False], repeat=8):  # per frame: none, or toggle with good/bad matte
        m = Machine()
        for matte_ok in toggles:
            if matte_ok is not None:
                m.toggle(matte_ok, True)
            shot = m.tick()
            assert not (m.state is State.GONE and shot.needs_live)
