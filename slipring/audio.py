"""Virtual microphone (voice plus effects) and a low-latency effect player.

The voice path is made of PipeWire modules, not Python, so it survives a crash of this program.
"""
import fcntl
import itertools
import json
import subprocess
import threading

import numpy as np

from .sounds import RATE

BUS = "slipring_bus"
MIC = "slipring_mic"
BLOCK = RATE // 100


class MicMissing(RuntimeError):
    pass


def pactl(*args) -> str:
    return subprocess.run(["pactl", *args], check=True, capture_output=True, text=True).stdout


def _modules():
    rows = (line.split("\t") for line in pactl("list", "short", "modules").splitlines())
    return [(r[0], r[1], r[2] if len(r) > 2 else "") for r in rows if len(r) > 1]


class VirtualMic:
    def __init__(self, source: str):
        self.source = source

    def _find(self, name, *needles):
        for index, module, args in _modules():
            if module == name and all(n in args.split() for n in needles):
                return index
        return None

    def up(self):
        names = [line.split("\t")[1] for line in pactl("list", "short", "sources").splitlines()]
        if self.source not in names:
            raise MicMissing(f"Microphone not found: {self.source}. Plug it in, or set `mic` in the config.")
        if not self._find("module-null-sink", f"sink_name={BUS}"):
            pactl("load-module", "module-null-sink", f"sink_name={BUS}", "sink_properties=device.description=Slipring-Bus")
        link = self._find("module-loopback", f"sink={BUS}")
        if link and not self._find("module-loopback", f"sink={BUS}", f"source={self.source}"):
            pactl("unload-module", link)
            link = None
        if not link:
            pactl("load-module", "module-loopback", f"source={self.source}", f"sink={BUS}", "latency_msec=20")
        if not self._find("module-remap-source", f"source_name={MIC}"):
            pactl("load-module", "module-remap-source", f"master={BUS}.monitor", f"source_name={MIC}",
                  "source_properties=device.description=Slipring-Mic")

    def down(self):
        for name, needle in (("module-remap-source", f"source_name={MIC}"), ("module-loopback", f"sink={BUS}"),
                             ("module-null-sink", f"sink_name={BUS}")):
            index = self._find(name, needle)
            if index:
                pactl("unload-module", index)

    def mute_voice(self, muted: bool):
        link = self._find("module-loopback", f"sink={BUS}")
        for entry in json.loads(pactl("-f", "json", "list", "sink-inputs")):
            if link and str(entry.get("owner_module")) == link:
                pactl("set-sink-input-mute", str(entry["index"]), "1" if muted else "0")
                return
        raise RuntimeError("The voice link is not running, so it cannot be muted.")


class Mixer:
    """Sums whatever is playing into 10 ms blocks."""

    def __init__(self):
        self._voices, self._lock = {}, threading.Lock()

    def add(self, key, samples):
        with self._lock:
            self._voices[key] = samples

    def remove(self, key):
        with self._lock:
            self._voices.pop(key, None)

    def next_block(self) -> np.ndarray:
        block = np.zeros(BLOCK, np.float32)
        with self._lock:
            for key, samples in list(self._voices.items()):
                head = samples[:BLOCK]
                block[:len(head)] += head
                if len(samples) > BLOCK:
                    self._voices[key] = samples[BLOCK:]
                else:
                    del self._voices[key]
        return np.clip(block, -1, 1)


class _Output:
    """One long-lived pw-cat, fed continuously so effects start without delay."""

    def __init__(self, target):
        command = ["pw-cat", "--playback", "--raw", "--format=f32", "--channels=1", f"--rate={RATE}", "--latency=10ms"]
        self.mixer = Mixer()
        self._process = subprocess.Popen(command + ([f"--target={target}"] if target else []) + ["-"],
                                         stdin=subprocess.PIPE, bufsize=0)
        fcntl.fcntl(self._process.stdin, fcntl.F_SETPIPE_SZ, 4096)
        self._thread = threading.Thread(target=self._feed, daemon=True)
        self._thread.start()

    def _feed(self):
        try:
            while True:
                data = memoryview(self.mixer.next_block().tobytes())
                while data:
                    data = data[self._process.stdin.write(data):]
        except (BrokenPipeError, ValueError, OSError):
            pass

    def close(self):
        self._process.terminate()
        self._process.wait(timeout=2)
        self._thread.join(timeout=2)


class Player:
    """Plays effects into the call and into the user's default output. None means the default output."""

    def __init__(self, targets=(BUS, None)):
        self._outputs, self._ids = [_Output(t) for t in targets], itertools.count(1)
        self._local = [o for o, t in zip(self._outputs, targets) if t is None]

    def play(self, samples: np.ndarray, local: bool = False) -> int:
        """Start a sound. local keeps it out of the call."""
        key = next(self._ids)
        for output in self._local if local else self._outputs:
            output.mixer.add(key, samples)
        return key

    def stop(self, key: int):
        for output in self._outputs:
            output.mixer.remove(key)

    def close(self):
        for output in self._outputs:
            output.close()
