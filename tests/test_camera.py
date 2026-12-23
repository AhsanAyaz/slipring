import json
import os
import time

import numpy as np
import pytest

from slipring.camera import Camera, CameraBusy, CameraMissing, match_exposure

AUTO = {"auto_exposure": 0, "white_balance_automatic": 1, "focus_automatic_continuous": 1}
MANUAL = {"exposure_time_absolute": 250, "gain": 4, "white_balance_temperature": 3700, "focus_absolute": 3}

FAKE_CTL = """#!/bin/bash
echo "$*" >> "$FAKE/calls"
for a in "$@"; do case "$a" in
  --get-ctrl=*) for c in $(tr , ' ' <<< "${a#*=}"); do echo "$c: $(cat "$FAKE/$c") (Some Mode)"; done;;
  --set-ctrl=*) kv=${a#*=}; echo "${kv#*=}" > "$FAKE/${kv%%=*}";;
esac; done
"""


class Capture:
    """Stands in for the webcam: frames at about 100 a second while plugged in."""
    plugged = True

    def read(self):
        time.sleep(0.01)
        return (True, np.full((90, 160, 3), 100, np.uint8)) if type(self).plugged else (False, None)

    def release(self):
        pass


def script(path, text):
    path.write_text(text)
    path.chmod(0o755)


@pytest.fixture
def ctl(tmp_path, monkeypatch):
    fake = tmp_path / "fake"
    fake.mkdir()
    script(fake / "v4l2-ctl", FAKE_CTL)
    monkeypatch.setenv("FAKE", str(fake))
    monkeypatch.setenv("PATH", f"{fake}:{os.environ['PATH']}")
    for name, value in (AUTO | MANUAL).items():
        (fake / name).write_text(str(value))

    class Ctl:
        saved = tmp_path / "state" / "camera.json"

        def values(self):
            return {n: int((fake / n).read_text()) for n in AUTO | MANUAL}

        def calls(self):
            return (fake / "calls").read_text().splitlines() if (fake / "calls").exists() else []

        def writes(self):
            return [c.split("--set-ctrl=")[1] for c in self.calls() if "--set-ctrl=" in c]

        def camera(self):
            return Camera("/dev/fake", saved=self.saved, opener=lambda device: Capture(), settle=0.02)
    monkeypatch.setattr(Capture, "plugged", True)
    return Ctl()


def wait(condition, seconds=3):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.01)
    return condition()


def test_lock_order(ctl):
    cam = ctl.camera()
    cam.lock()
    assert "--get-ctrl=" in ctl.calls()[0]
    writes = ctl.writes()
    assert set(writes[:3]) == {"auto_exposure=1", "white_balance_automatic=0", "focus_automatic_continuous=0"}
    assert set(writes[3:]) == {f"{k}={v}" for k, v in MANUAL.items()}
    cam.close()


def test_originals_are_saved_before_anything_changes(ctl, monkeypatch):
    cam = ctl.camera()
    seen = []
    write = cam._write
    monkeypatch.setattr(cam, "_write", lambda *a: (seen.append(ctl.saved.exists()), write(*a))[1])
    cam.lock()
    assert seen and all(seen)
    cam.close()


def test_never_writes_pan_tilt_zoom(ctl):
    cam = ctl.camera()
    cam.lock(), cam.restore(), cam.close()
    assert ctl.writes()
    assert not [w for w in ctl.writes() if any(x in w for x in ("pan", "tilt", "zoom"))]


def test_restore_puts_back_every_original(ctl):
    before = ctl.values()
    cam = ctl.camera()
    cam.lock()
    assert ctl.values() != before
    cam.restore()
    assert ctl.values() == before
    assert not ctl.saved.exists()
    cam.close()


def test_close_restores(ctl):
    before = ctl.values()
    cam = ctl.camera()
    cam.lock()
    cam.close()
    assert ctl.values() == before


def test_locking_twice_keeps_the_first_originals(ctl):
    before = ctl.values()
    cam = ctl.camera()
    cam.lock(), cam.lock(), cam.close()
    assert ctl.values() == before


def test_leftover_state_file_is_restored_on_start(ctl):
    ctl.saved.parent.mkdir()
    ctl.saved.write_text(json.dumps(AUTO | MANUAL | {"gain": 9}))
    cam = ctl.camera()
    assert ctl.values()["gain"] == 9
    assert not ctl.saved.exists()
    cam.close()


def test_a_damaged_state_file_does_not_stop_the_start(ctl):
    ctl.saved.parent.mkdir()
    ctl.saved.write_text("{")
    ctl.camera().close()


def test_frames_arrive_and_go_stale(ctl, monkeypatch):
    cam = ctl.camera()
    frame, t = cam.latest()
    assert frame.shape == (90, 160, 3) and time.monotonic() - t < 0.5 and cam.ok
    monkeypatch.setattr(Capture, "plugged", False)
    assert wait(lambda: not cam.ok)
    assert cam.latest() is not None  # the last frame stays available
    cam.close()


def test_replugged_camera_comes_back_with_the_lock(ctl, monkeypatch):
    cam = ctl.camera()
    cam.lock()
    monkeypatch.setattr(Capture, "plugged", False)
    assert wait(lambda: not cam.ok)
    before = len(ctl.writes())
    monkeypatch.setattr(Capture, "plugged", True)
    assert wait(lambda: cam.ok)
    assert set(ctl.writes()[before:]) >= {"auto_exposure=1", "gain=4"}
    cam.close()


def test_busy_names_the_program(ctl, tmp_path, monkeypatch):
    monkeypatch.setattr(Capture, "plugged", False)
    script(tmp_path / "fake" / "fuser", "#!/bin/bash\necho ' 11 4242'\n")
    script(tmp_path / "fake" / "ps", '#!/bin/bash\n[[ "$*" == *4242* ]] && echo obs || echo wireplumber\n')
    with pytest.raises(CameraBusy, match="obs") as e:
        ctl.camera()
    assert e.value.pid == 4242


def test_missing_camera_says_so(ctl, tmp_path, monkeypatch):
    monkeypatch.setattr(Capture, "plugged", False)
    script(tmp_path / "fake" / "fuser", "#!/bin/bash\nexit 1\n")
    with pytest.raises(CameraMissing, match="/dev/fake"):
        ctl.camera()


@pytest.mark.parametrize("true_exposure, true_gain", [(330, 1), (120, 1), (333, 6), (40, 1)])
def test_match_exposure_reaches_the_auto_brightness(true_exposure, true_gain):
    """The camera's auto values cannot be trusted, so start from 330 x1 and aim for the picture's brightness."""
    now = {}
    luma = lambda e, g: 255 * min(1, e * g / 5000) ** (1 / 2.2)
    exposure, gain = match_exposure(luma(true_exposure, true_gain), lambda: luma(now["e"], now["g"]),
                                    lambda e, g: now.update(e=e, g=g), 330, 1)
    assert luma(exposure, gain) == pytest.approx(luma(true_exposure, true_gain), rel=0.02)
    assert (now["e"], now["g"]) == (exposure, gain)
    assert exposure <= 333  # longer would drop below 30 frames a second
