import json

import numpy as np
import pytest

from slipring import audio
from slipring.audio import Mixer, MicMissing, VirtualMic


class FakePactl:
    def __init__(self):
        self.calls, self.modules, self.next_id = [], [], 100

    def __call__(self, *args):
        self.calls.append(args)
        if args[:3] == ("list", "short", "sources"):
            return "7\tshure\tPipeWire\ts24le 1ch 48000Hz\tRUNNING\n"
        if args[:3] == ("list", "short", "modules"):
            return "".join(f"{i}\t{n}\t{a}\t\n" for i, n, a in self.modules)
        if args[0] == "load-module":
            self.next_id += 1
            self.modules.append((self.next_id, args[1], " ".join(args[2:])))
            return f"{self.next_id}\n"
        if args[0] == "unload-module":
            self.modules = [m for m in self.modules if str(m[0]) != args[1]]
        if args == ("-f", "json", "list", "sink-inputs"):
            loop = next((m[0] for m in self.modules if m[1] == "module-loopback"), None)
            return json.dumps([
                {"index": 40, "owner_module": None, "properties": {}},
                {"index": 41, "owner_module": str(loop), "properties": {}},
            ])
        return ""


@pytest.fixture
def fake_pactl(monkeypatch):
    fake = FakePactl()
    monkeypatch.setattr(audio, "pactl", fake)
    return fake


def loads(fake):
    return [c for c in fake.calls if c[0] == "load-module"]


def test_missing_mic_is_named(fake_pactl):
    with pytest.raises(MicMissing, match="nope"):
        VirtualMic("nope").up()
    assert loads(fake_pactl) == []


def test_up_twice_loads_modules_once(fake_pactl):
    VirtualMic("shure").up()
    VirtualMic("shure").up()
    assert [c[1] for c in loads(fake_pactl)] == ["module-null-sink", "module-loopback", "module-remap-source"]


def test_down_removes_only_our_modules(fake_pactl):
    fake_pactl.modules.append((9, "module-loopback", "source=other sink=speakers"))
    mic = VirtualMic("shure")
    mic.up()
    mic.down()
    assert [m[0] for m in fake_pactl.modules] == [9]


def test_mute_voice_only_touches_loopback(fake_pactl):
    mic = VirtualMic("shure")
    mic.up()
    fake_pactl.calls.clear()
    mic.mute_voice(True)
    assert [c for c in fake_pactl.calls if "mute" in c[0]] == [("set-sink-input-mute", "41", "1")]


def test_changing_mic_replaces_the_old_voice_link(fake_pactl):
    VirtualMic("shure").up()
    fake_pactl.modules = [(i, n, a.replace("source=shure", "source=old")) for i, n, a in fake_pactl.modules]
    VirtualMic("shure").up()
    links = [a for _, n, a in fake_pactl.modules if n == "module-loopback"]
    assert len(links) == 1 and "source=shure" in links[0]


def test_mixer_mixes_overlaps_stops_one_and_never_clips():
    m = Mixer()
    m.add(1, np.full(960, 0.8, np.float32))
    m.add(2, np.full(960, 0.8, np.float32))
    assert np.allclose(m.next_block(), 1.0)
    m.remove(2)
    assert np.allclose(m.next_block(), 0.8)
    assert np.allclose(m.next_block(), 0.0)
