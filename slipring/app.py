"""Puts the real parts together, and takes them apart in the right order."""
import logging
import subprocess
from contextlib import contextmanager

from . import cameras
from .audio import Player, VirtualMic
from .blink import H, W, Blink
from .camera import Camera
from .config import HOME, Config, SetupError, load
from .engine import Engine
from .hands import MODELS, HandWatcher
from .matte import Matte
from .output import VirtualCamera

OUTPUT = "/dev/video43"
NEEDED = ("rvm.onnx", "hand.task", "face.tflite")
log = logging.getLogger(__name__)


class Sink:
    def __init__(self, device: str = OUTPUT):
        self._camera = VirtualCamera(device)
        self.send, self.close = self._camera.send, self._camera.close


def _output_name() -> str | None:
    return cameras.name(OUTPUT)


def _check():
    """Find missing pieces before touching the camera."""
    if _output_name() != "Slipring":
        raise SetupError(f"The Slipring virtual camera ({OUTPUT}) is missing. This can happen after a kernel update: restart the "
                         "computer, then see docs/setup.md if it is still missing.")
    missing = [name for name in NEEDED if not (MODELS / name).exists()]
    if missing:
        raise SetupError(f"Missing models: {', '.join(missing)}. Run: uv run python tools/fetch_models.py")


@contextmanager
def assemble(settings: Config | None = None, say=print):
    """A ready Engine. Call its run() on this same thread. The virtual mic stays up afterwards, so a call keeps its voice."""
    if settings is None:
        settings = load()
        settings.camera = cameras.choose(settings.camera, HOME)
    _check()
    undo = []
    try:
        cam = Camera(settings.camera)
        undo.append(cam.close)
        height, width = cam.latest()[0].shape[:2]
        if (width, height) != (W, H):
            raise SetupError(f"Slipring needs a camera that gives {W}x{H}. {settings.camera} gives {width}x{height}.")
        try:
            voice = VirtualMic(settings.mic)
            voice.up()  # leaves an existing mute alone: opening the mic must be the user's own doing
            player = Player()
        except (subprocess.CalledProcessError, OSError) as e:
            raise SetupError(f"The sound system did not answer: {e}. Is PipeWire running?") from e
        undo.append(player.close)
        blink = Blink()
        undo.append(blink.close)
        sink = Sink()
        undo.append(sink.close)
        yield Engine(cam, Matte(), lambda on_event: HandWatcher(on_event, hold=settings.hold), blink, player, sink,
                     mic=voice, hold=settings.hold, vanish=settings.vanish, arrive=settings.arrive, say=say,
                     camera_name=cameras.name(settings.camera) or settings.camera)
    finally:
        for close in undo:  # the camera first: its settings matter most
            try:
                close()
            except Exception:
                log.exception("Closing a part failed")
