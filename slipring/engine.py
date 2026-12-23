"""Runs everything: 30 pictures a second out, whatever the camera, the outline or the gesture tracking do.

run() must be called on the thread that created the Blink. Outline tracking, the light match and the room photo
happen on a second thread, gesture tracking on a third.
"""
import collections
import logging
import threading
import time

import numpy as np

from . import sounds
from .blink import H, W
from .gesture import Event
from .room import PERSON, ChangeWatch, RoomCapture, RoomMatch
from .state import Kind, Machine, Shot, State

FPS = 30
OUTLINE_FRESH = 0.15  # seconds; an older outline would not fit the body, so fade instead
MATCH_EVERY, WATCH_EVERY = 0.2, 0.5
SEATED_SHARE, SEATED_FOR = 0.03, 1.0
CARD = (46, 38, 32)
log = logging.getLogger(__name__)


class Clock:
    now = staticmethod(time.monotonic)


class Engine:
    def __init__(self, camera, matte, watcher, blink, player, sink, clock=Clock(), *, mic=None, hold: float = 0.4,
                 vanish=None, arrive=None, say=print):
        """watcher is called with the function that receives gesture events, and returns the running watcher."""
        self._camera, self._matte, self._blink, self._player, self._sink = camera, matte, blink, player, sink
        self._clock, self._mic, self._say = clock, mic, say
        self._sounds = {"vanish": sounds.vanish() if vanish is None else vanish,
                        "arrive": sounds.arrive() if arrive is None else arrive,
                        "hum": sounds.hum(hold), "ready": sounds.ready()}
        self._machine, self._lock = Machine(), threading.Lock()
        self._card = np.full((H, W, 3), CARD, np.uint8)
        self._photo = None                 # the matched room; None until the start is finished
        self._match, self._changed, self._watch = None, False, ChangeWatch()
        self._pair = (None, None, -1e9)    # a frame, its own outline, and when it was taken
        self._visible, self._seated_since, self._locked = True, None, False
        self._capture, self._give_up = None, float("inf")
        self._matched = self._watched = -1e9
        self._hum = None
        self._sent_t, self._muted, self._effect_failed = -1e9, False, False
        self._todo, self._wake, self._stopping = None, threading.Condition(), threading.Event()
        self._sends = collections.deque(maxlen=FPS * 3)
        self.sent = self.late = 0
        self.delays = collections.deque(maxlen=FPS * 60)  # seconds from camera to output, while visible
        self._watcher = watcher(self.on_gesture)
        self._say("Sit in your normal spot and look at the screen.")

    # Controls: safe from any thread

    def toggle(self) -> bool:
        """Vanish or appear. False if that is not possible right now."""
        with self._lock:
            if self._photo is None:
                return False
            fresh = self._clock.now() - self._pair[2] < OUTLINE_FRESH
            return self._machine.toggle(self._matte.healthy and fresh, self._camera.ok)

    def retake(self, patience: float = 0.0) -> bool:
        """Take a new room photo. Refused while someone is visible, unless given seconds to wait for them to leave."""
        if self._photo is None or (self._visible and not patience):
            return False
        self._give_up = self._clock.now() + (patience or 5)
        self._capture = RoomCapture()
        self._say("Step out of the picture for a new room photo.")
        return True

    def mute(self, muted: bool):
        """Mute the voice in the call. The effects are still heard."""
        self._mic.mute_voice(muted)
        self._muted = muted

    def status(self) -> dict:
        warnings = []
        if not self._camera.ok:
            warnings.append("Camera stopped. Trying again every second.")
        if not self._watcher.healthy:
            warnings.append("Gesture tracking failed. Use the hotkey.")
        if not self._matte.healthy:
            warnings.append("Outline tracking failed. Fading instead of blinking.")
        if self._effect_failed:
            warnings.append("The effect failed. Cutting straight to the room.")
        if self._changed:
            warnings.append("The room has changed since the photo. Retake it.")
        times = self._sends
        fps = (len(times) - 1) / (times[-1] - times[0]) if len(times) > 1 else 0.0
        return {"state": "STARTING" if self._photo is None else self._machine.state.name, "mic_muted": self._muted,
                "warnings": warnings, "fps": round(fps, 1)}

    def on_gesture(self, event: Event):
        if self._photo is None:
            return
        if self._hum is not None:
            self._player.stop(self._hum)
            self._hum = None
        if event is Event.HOLD_START:
            self._hum = self._player.play(self._sounds["hum"])
        elif event is Event.FIRE:
            self.toggle()

    # Output thread

    def step(self) -> np.ndarray:
        """The next output picture."""
        newest = self._camera.latest()
        if newest and newest[1] > self._sent_t:
            self._sent_t = newest[1]
            self._watcher.submit(*newest)
            with self._wake:
                self._todo = newest
                self._wake.notify()
        with self._lock:
            photo = self._photo
            if photo is None:
                return self._card
            leaving = self._machine.state is State.VANISHING
            shot = self._machine.tick()
        if shot in (Shot(Kind.BLINK, 1), Shot(Kind.FADE, 2)):
            self._player.play(self._sounds["vanish" if leaving else "arrive"])
        live = person = None
        if shot.kind is Kind.BLINK:
            live, person, _ = self._pair   # the outline must belong to the very frame it is drawn on
        elif shot.needs_live:
            live = newest[0]
            self.delays.append(self._clock.now() - newest[1])
        try:
            return self._blink.render(shot, photo, live if shot.needs_live else None, person)
        except Exception:
            if not self._effect_failed:
                log.exception("Drawing the effect failed")
            self._effect_failed = True
            return photo  # never the camera: it may be the wrong moment to be seen

    def run(self):
        """Send pictures until stop()."""
        worker = threading.Thread(target=self._work, daemon=True)
        worker.start()
        due = self._clock.now()
        try:
            while not self._stopping.is_set():
                self._sink.send(self.step())
                now = self._clock.now()
                self._sends.append(now)
                self.sent += 1
                due += 1 / FPS
                if now > due:
                    self.late += 1
                    due = max(due, now - 1 / FPS)  # catch up by one picture at most, never in a burst
                self._stopping.wait(max(0, due - now))
        finally:
            self.stop()
            worker.join(timeout=3)
            self._watcher.close()

    def stop(self):
        self._stopping.set()
        with self._wake:
            self._wake.notify()

    # Tracking thread

    def _work(self):
        while True:
            with self._wake:
                self._wake.wait_for(lambda: self._todo or self._stopping.is_set())
                if self._stopping.is_set():
                    return
                (frame, t), self._todo = self._todo, None
            try:
                self.track(frame, t)
            except Exception:
                if self._stopping.is_set():
                    return
                log.exception("Tracking a picture failed")

    def track(self, frame: np.ndarray, t: float):
        """Everything that needs the outline of this frame."""
        person = self._matte.update(frame)
        if not self._matte.healthy:  # an empty outline would mean "nobody here", which is not known
            self._visible, self._seated_since = True, None
            return
        self._pair = (frame, person, t)
        share = float((person > 0.5).mean())
        self._visible = share > PERSON
        if not self._locked:
            self._settle(person, share, t)
        elif self._capture:
            self._try_photo(frame, person, t)
        if self._match and t - self._matched >= MATCH_EVERY:
            self._matched = t
            self._match.update(frame, person, t)
            self._photo = self._match.photo()
        if self._match and t - self._watched >= WATCH_EVERY:
            self._watched = t
            self._changed = self._watch.update(frame, self._photo, person, t)

    def _settle(self, person, share, t):
        """Wait for someone to sit down, then lock the camera on them."""
        if share < SEATED_SHARE:
            self._seated_since = None
            return
        self._seated_since = self._seated_since or t
        if t - self._seated_since < SEATED_FOR:
            return
        self._say("Settling the camera, about 25 seconds. Stay seated and keep still.")
        rows = np.flatnonzero((person > 0.5).any(1))
        top = 2 * int(rows[0])
        columns = np.flatnonzero((person[rows[0]:rows[0] + 90] > 0.5).any(0))  # the head
        self._camera.lock((2 * int(columns.mean()) - 140, top + 60, 280, 300))
        self._locked, self._capture = True, RoomCapture()
        self._say("Now step out of the picture and put the chair back. Wait for the beep.")

    def _try_photo(self, frame, person, t):
        first = self._photo is None
        if not first and t > self._give_up:
            self._capture = None
            self._say("No new photo: the picture was never empty and still. Keeping the old one.")
            return
        photo = self._capture.update(frame, person, t)
        if photo is None:
            return
        self._capture, self._match, self._watch, self._changed = None, RoomMatch(photo), ChangeWatch(), False
        self._matched = -1e9
        self._photo = photo
        self._player.play(self._sounds["ready"], local=True)
        self._say("Room photo taken. You are INVISIBLE and your mic is LIVE. Hold the gesture to appear." if first
                  else "New room photo taken.")
