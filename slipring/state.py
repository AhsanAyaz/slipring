"""Which frame to show, as pure logic. No clocks, no pixels: one tick is one output frame."""
from enum import Enum, auto
from typing import NamedTuple

BLINK_FRAMES, FADE_FRAMES, SHUDDER_FRAMES = 4, 5, 10


class State(Enum):
    PRESENT = auto()
    VANISHING = auto()
    GONE = auto()
    ARRIVING = auto()


class Kind(Enum):
    LIVE = auto()     # the camera, untouched
    ROOM = auto()     # the stored photo
    BLINK = auto()    # steps 0..3: body, silhouette, pinch, glint
    FADE = auto()     # steps 0..4: mostly live to mostly room
    SHUDDER = auto()  # steps 0..9: the room shaking less and less


class Shot(NamedTuple):
    kind: Kind
    step: int = 0

    @property
    def needs_live(self) -> bool:
        """May live camera pixels appear in this frame? Everything else must be built without them."""
        return self.kind in (Kind.LIVE, Kind.FADE) or self == (Kind.BLINK, 0)


class Machine:
    def __init__(self, start: State = State.GONE):
        self.state = start
        self._queue: list[Shot] = []

    def toggle(self, matte_ok: bool, camera_ok: bool) -> bool:
        """Start vanishing or arriving. Returns False, changing nothing, if that is not possible now."""
        if self.state not in (State.PRESENT, State.GONE):
            return False
        arriving = self.state is State.GONE
        if arriving and not camera_ok:
            return False
        kind, frames = (Kind.BLINK, BLINK_FRAMES) if matte_ok else (Kind.FADE, FADE_FRAMES)
        self._queue = [Shot(kind, i) for i in range(frames)]
        if arriving:
            self._queue.reverse()
        elif matte_ok:
            self._queue += [Shot(Kind.SHUDDER, i) for i in range(SHUDDER_FRAMES)]
        self.state = State.ARRIVING if arriving else State.VANISHING
        return True

    def tick(self) -> Shot:
        if not self._queue or self._queue[0].kind is Kind.SHUDDER:
            if self.state is State.VANISHING:
                self.state = State.GONE
            elif self.state is State.ARRIVING:
                self.state = State.PRESENT
        if self._queue:
            return self._queue.pop(0)
        return Shot(Kind.LIVE if self.state is State.PRESENT else Kind.ROOM)
