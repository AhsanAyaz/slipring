import threading
import time

import numpy as np

from slipring.gesture import Event
from slipring.hands import HandTracker, HandWatcher

BLANK = np.zeros((1080, 1920, 3), np.uint8)


def test_nobody_in_frame_is_not_a_pose():
    t = HandTracker()
    assert [t.pose(BLANK, i / 30) for i in range(3)] == [False] * 3
    t.close()


class SlowTracker:
    def __init__(self):
        self.seen = []

    def pose(self, frame, t):
        self.seen.append(t)
        time.sleep(0.05)
        return True

    def close(self):
        pass


def test_submit_never_waits_and_keeps_only_the_newest():
    tracker, events, fired = SlowTracker(), [], threading.Event()

    def on_event(e):
        events.append(e)
        if e is Event.FIRE:
            fired.set()

    w = HandWatcher(on_event, tracker=tracker)
    for i in range(30):
        start = time.perf_counter()
        w.submit(BLANK, i / 30)
        assert time.perf_counter() - start < 0.02
        time.sleep(1 / 60)
    assert fired.wait(1)
    w.close()
    assert len(tracker.seen) < 20 and tracker.seen == sorted(tracker.seen)
    assert events == [Event.HOLD_START, Event.FIRE]


def test_tracker_crash_is_reported_not_raised():
    class Broken(SlowTracker):
        def pose(self, frame, t):
            raise RuntimeError("boom")

    w = HandWatcher(lambda e: None, tracker=Broken())
    w.submit(BLANK, 0.0)
    time.sleep(0.2)
    assert w.healthy is False
    w.close()


def test_coloured_light_is_neutralised_for_tracking():
    from slipring.hands import neutral
    teal = np.full((64, 64, 3), (200, 180, 90), np.uint8)
    b, g, r = neutral(teal).reshape(-1, 3).mean(axis=0)
    assert max(b, g, r) - min(b, g, r) < 4


def test_neutralising_survives_a_black_frame():
    from slipring.hands import neutral
    assert neutral(np.zeros((64, 64, 3), np.uint8)).max() == 0
