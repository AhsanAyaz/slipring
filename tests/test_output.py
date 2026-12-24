import struct

import numpy as np
import pytest

from slipring import output


@pytest.fixture
def device(tmp_path, monkeypatch):
    path = tmp_path / "video"
    path.touch()
    asked = []

    def ioctl(fd, request, data):
        asked.append((request, bytes(data)))
        return bytes(data)
    monkeypatch.setattr(output.fcntl, "ioctl", ioctl)
    return path, asked


def test_asks_for_1080p_planar_yuv(device):
    path, asked = device
    output.VirtualCamera(str(path)).close()
    request, data = asked[0]
    assert request == 0xC0D05605 and len(data) == 208  # VIDIOC_S_FMT, struct v4l2_format
    kind, width, height, pixels, field, line, size, colours = struct.unpack_from("=I4xIIIIIII", data)
    assert (kind, width, height, pixels) == (2, 1920, 1080, 0x32315559)  # video output, 'YU12'
    assert (field, line, size, colours) == (1, 1920, 1920 * 1080 * 3 // 2, 8)  # progressive, sRGB


def test_a_white_picture_becomes_limited_range_yuv(device):
    path, _ = device
    cam = output.VirtualCamera(str(path))
    cam.send(np.full((1080, 1920, 3), 255, np.uint8))
    cam.close()
    sent = np.frombuffer(path.read_bytes(), np.uint8)
    assert len(sent) == 1920 * 1080 * 3 // 2
    assert set(sent[:1920 * 1080]) == {235} and set(sent[1920 * 1080:]) == {128}


def test_wrong_size_is_refused(device):
    cam = output.VirtualCamera(str(device[0]))
    with pytest.raises(ValueError, match="1920x1080"):
        cam.send(np.zeros((720, 1280, 3), np.uint8))
    cam.close()


def test_a_device_that_changes_the_format_is_refused(device, monkeypatch):
    def ioctl(fd, request, data):
        changed = bytearray(data)
        struct.pack_into("=I", changed, 8, 640)
        return bytes(changed)
    monkeypatch.setattr(output.fcntl, "ioctl", ioctl)
    with pytest.raises(OSError, match="format"):
        output.VirtualCamera(str(device[0]))
