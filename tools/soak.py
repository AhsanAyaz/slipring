"""Run Slipring live and measure it.   [minutes, default 30]   Ctrl+C stops early.

Pass: 30 pictures a second, under 0.5% late, under 100 ms added delay, no memory growth.
"""
import logging
import os
import resource
import signal
import subprocess
import sys
import threading
import time

import numpy as np

from slipring.app import assemble

logging.basicConfig(format="%(asctime)s %(name)s: %(message)s")


def memory():
    own = int(open("/proc/self/statm").read().split()[1]) * resource.getpagesize() // 2**20
    rows = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
                          capture_output=True, text=True).stdout.splitlines()
    return own, sum(int(r.split(",")[1]) for r in rows if r.split(",")[0].strip() == str(os.getpid()))


def watch(engine, minutes, every=30):
    while engine.status()["state"] == "STARTING":
        if engine._stopping.wait(0.5):
            return
    print("Measuring. Gesture to appear and vanish as you like, about once a minute.", flush=True)
    began, sent, late, used = time.monotonic(), engine.sent, engine.late, []
    engine.delays.clear()
    while time.monotonic() - began < minutes * 60 and not engine._stopping.wait(every):
        used.append(memory())
        s, delays = engine.status(), list(engine.delays) or [0]
        n = engine.sent - sent
        print(f"{(time.monotonic() - began) / 60:5.1f} min  {s['state']:9} {n / (time.monotonic() - began):5.2f} fps  "
              f"late {100 * (engine.late - late) / n:.2f}%  delay {np.median(delays) * 1e3:.0f} ms, p95 {np.percentile(delays, 95) * 1e3:.0f}  "
              f"memory {used[-1][0]} MB, GPU {used[-1][1]} MB  {' '.join(s['warnings'])}", flush=True)
    took, n = time.monotonic() - began, engine.sent - sent
    if used:
        fps, share, growth = n / took, 100 * (engine.late - late) / n, used[-1][0] - used[min(3, len(used) - 1)][0]
        slow = float(np.percentile(list(engine.delays) or [0], 95)) * 1e3
        for name, value, good in (("pictures a second", f"{fps:.2f}", fps > 29.8), ("late", f"{share:.2f}%", share < 0.5),
                                  ("added delay p95", f"{slow:.0f} ms", slow < 100), ("memory growth", f"{growth} MB", growth < 100)):
            print(f"{'ok  ' if good else 'FAIL'} {name}: {value}")
        print(f"Measured for {took / 60:.1f} minutes.")
    engine.stop()


def main(minutes):
    with assemble() as engine:
        signal.signal(signal.SIGINT, lambda *_: engine.stop())
        signal.signal(signal.SIGTERM, lambda *_: engine.stop())
        threading.Thread(target=watch, args=(engine, minutes)).start()
        engine.run()
    print("Stopped. Camera settings are back to normal.")


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 30)
