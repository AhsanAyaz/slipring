"""Puts the real parts together, and takes them apart in the right order."""
from contextlib import contextmanager

import pyvirtualcam

from .audio import Player, VirtualMic
from .blink import H, W, Blink
from .camera import Camera
from .config import Config, load
from .engine import FPS, Engine
from .hands import HandWatcher
from .matte import Matte

OUTPUT = "/dev/video43"


class Sink:
    def __init__(self, device: str = OUTPUT):
        self._camera = pyvirtualcam.Camera(W, H, FPS, device=device, fmt=pyvirtualcam.PixelFormat.BGR)
        self.send, self.close = self._camera.send, self._camera.close


@contextmanager
def assemble(settings: Config | None = None, say=print):
    """A ready Engine. Call its run() on this same thread. The virtual mic stays up afterwards, so a call keeps its voice."""
    settings = settings or load()
    voice, undo = VirtualMic(settings.mic), []
    try:
        cam = Camera(settings.camera)
        undo.append(cam.close)
        voice.up()
        voice.mute_voice(False)  # the indicator must be right from the start
        for part in (player := Player(), blink := Blink(), sink := Sink()):
            undo.append(part.close)
        yield Engine(cam, Matte(), lambda on_event: HandWatcher(on_event, hold=settings.hold), blink, player, sink,
                     mic=voice, hold=settings.hold, vanish=settings.vanish, arrive=settings.arrive, say=say)
    finally:
        for close in reversed(undo):
            close()
