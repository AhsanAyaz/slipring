import numpy as np
import pytest

from slipring.gesture import Box, Event, HoldDetector, is_pose, pick_face

FACE = Box(800, 300, 200, 200)


def run(segments, rate=30, **kw):
    """segments: (pose, seconds) pairs. Returns the events and their times."""
    d, t, out = HoldDetector(**kw), 0.0, []
    for pose, seconds in segments:
        for _ in range(round(seconds * rate)):
            e = d.update(pose, t)
            if e:
                out.append((e, round(t, 2)))
            t += 1 / rate
    return out


def names(events):
    return [e for e, _ in events]


def test_fires_once_per_hold():
    assert names(run([(False, 1), (True, 2)])) == [Event.HOLD_START, Event.FIRE]


def test_short_hold_abandons():
    assert names(run([(True, 0.3), (False, 1)])) == [Event.HOLD_START, Event.ABANDON]


def test_rearms_only_after_half_second_away():
    assert names(run([(True, 1), (False, 0.4), (True, 1)])).count(Event.FIRE) == 1
    assert names(run([(True, 1), (False, 0.7), (True, 1)])).count(Event.FIRE) == 2


@pytest.mark.parametrize("rate", [10, 30])
def test_hold_uses_time_not_frames(rate):
    fired = [t for e, t in run([(True, 1)], rate=rate) if e is Event.FIRE]
    assert fired == [pytest.approx(0.4, abs=0.04)]


def test_one_dropped_detection_does_not_abandon():
    assert names(run([(True, 0.2), (False, 1 / 30), (True, 0.5)])) == [Event.HOLD_START, Event.FIRE]


def hand(tip, spread=10):
    """An upright hand: wrist below, index and middle fingertips together at `tip`."""
    p = np.zeros((21, 2))
    p[:] = (tip[0], tip[1] + 120)
    p[0], p[9] = (tip[0], tip[1] + 200), (tip[0], tip[1] + 100)
    p[8], p[12] = (tip[0] - spread / 2, tip[1]), (tip[0] + spread / 2, tip[1])
    return p


def test_pose_at_forehead():
    assert is_pose(hand((850, 320)), FACE)


def test_pose_needs_tips_near_this_face():
    assert not is_pose(hand((850, 320)), Box(100, 700, 200, 200))


def test_spread_fingers_are_not_the_pose():
    assert not is_pose(hand((850, 320), spread=90), FACE)


def test_hand_at_chin_is_not_the_pose():
    assert not is_pose(hand((900, 480)), FACE)


def test_pointing_down_is_not_the_pose():
    h = hand((850, 320))
    h[:, 1] = 640 - h[:, 1]
    assert not is_pose(h, FACE)


def test_follows_the_same_person_not_a_passer_by():
    me, visitor = Box(800, 300, 200, 200), Box(200, 700, 260, 260)
    assert pick_face([visitor, me], previous=Box(810, 305, 200, 200)) == me


def test_first_face_is_the_largest():
    assert pick_face([Box(0, 0, 50, 50), FACE], previous=None) == FACE


def test_no_faces():
    assert pick_face([], previous=FACE) is None


def test_holding_glasses_is_not_the_pose():
    h = hand((850, 320))
    h[4] = h[8] + (20, 10)  # thumb pinches the index finger
    assert not is_pose(h, FACE)


def test_open_hand_is_not_the_pose():
    h = hand((850, 320))
    h[16], h[20] = h[12] + (20, 5), h[12] + (40, 15)  # ring and little fingers raised too
    assert not is_pose(h, FACE)


def test_a_gap_without_pictures_restarts_the_hold():
    d = HoldDetector()
    assert d.update(True, 0.0) is Event.HOLD_START
    assert d.update(True, 5.0) is None  # nothing is known about the time between
    assert d.update(True, 5.3) is None
    assert d.update(True, 5.4) is Event.FIRE


def test_slow_tracking_still_fires():
    d = HoldDetector()
    assert [d.update(True, t) for t in (0, 0.33, 0.66)] == [Event.HOLD_START, None, Event.FIRE]
