"""The gesture, as pure logic: is this the pose, and has it been held long enough?"""
from enum import Enum, auto
from typing import NamedTuple

import numpy as np

WRIST, THUMB_TIP, INDEX_TIP, MIDDLE_KNUCKLE, MIDDLE_TIP, RING_TIP, LITTLE_TIP = 0, 4, 8, 9, 12, 16, 20
GAP = 0.5      # seconds without any picture after which a hold starts over
DROPOUT = 0.1  # seconds a detection may flicker without ending the hold
EPS = 1e-6


class Box(NamedTuple):
    x: float
    y: float
    w: float
    h: float

    @property
    def centre(self):
        return np.array([self.x + self.w / 2, self.y + self.h / 2])


class Event(Enum):
    HOLD_START = auto()
    FIRE = auto()
    ABANDON = auto()


def is_pose(hand: np.ndarray, face: Box) -> bool:
    """Index and middle fingertips together at the forehead or temple, other fingers folded away.

    Limits were tuned on recordings of real gestures against glasses, headphones and face touching.
    """
    palm = np.linalg.norm(hand[MIDDLE_KNUCKLE] - hand[WRIST]) + EPS
    apart = lambda a, b: np.linalg.norm(hand[a] - hand[b]) / palm
    tip = (hand[INDEX_TIP] + hand[MIDDLE_TIP]) / 2
    near = (face.x - 0.25 * face.w < tip[0] < face.x + 1.05 * face.w
            and face.y - 0.5 * face.h < tip[1] < face.y + 0.45 * face.h)
    together = apart(INDEX_TIP, MIDDLE_TIP) < 0.45
    extended = min(apart(INDEX_TIP, WRIST), apart(MIDDLE_TIP, WRIST)) > 1.3
    folded = min(apart(RING_TIP, MIDDLE_TIP), apart(LITTLE_TIP, MIDDLE_TIP)) > 0.55
    not_pinching = apart(THUMB_TIP, INDEX_TIP) > 0.5
    upright = hand[WRIST][1] > tip[1]
    return bool(near and together and extended and folded and not_pinching and upright)


def pick_face(faces: list[Box], previous: Box | None) -> Box | None:
    """Stay with the person already being followed; otherwise take the largest face."""
    if not faces:
        return None
    if previous is None:
        return max(faces, key=lambda f: f.w * f.h)
    nearest = min(faces, key=lambda f: np.linalg.norm(f.centre - previous.centre))
    return nearest if np.linalg.norm(nearest.centre - previous.centre) < 1.5 * previous.w else None


class HoldDetector:
    def __init__(self, hold: float = 0.4, rearm: float = 0.5):
        self.hold, self.rearm = hold, rearm
        self._start = self._last = None
        self._fired = False

    def update(self, pose: bool, t: float) -> Event | None:
        if pose:
            if self._start is not None and not self._fired and t - self._last > GAP:
                self._start = t
            self._last = t
            if self._start is None:
                self._start = t
                return Event.HOLD_START
            if not self._fired and t - self._start >= self.hold - EPS:
                self._fired = True
                return Event.FIRE
        elif self._start is not None:
            away = t - self._last
            if self._fired and away >= self.rearm - EPS:
                self._start, self._fired = None, False
            elif not self._fired and away > DROPOUT + EPS:
                self._start = None
                return Event.ABANDON
        return None
