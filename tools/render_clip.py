"""Render a recording through the real detector, state machine and effect, with sound.

render_clip.py VIDEO OUT.mp4 --photo START END [--fire T ...] [--cut A B] [--from S] [--to S] [--old-exposure]
  --photo         seconds during which the room is empty, for the photo
  --fire          toggle at these times instead of on the gesture
  --cut           skip this stretch; only sensible while gone, when it cannot be seen
  --old-exposure  the footage predates the camera lock: take the photo from that stretch without checking that it is
                  empty and still, and first level it to the picture without the usual limits
"""
import argparse
import subprocess
import wave

import cv2
import numpy as np

from slipring import sounds
from slipring.blink import H, W, Blink
from slipring.gesture import Event, HoldDetector
from slipring.hands import HandTracker
from slipring.matte import Matte
from slipring.room import RoomCapture, RoomMatch, _outside, _shrink
from slipring.state import Kind, Machine, Shot, State

a = argparse.ArgumentParser()
a.add_argument("video"), a.add_argument("out"), a.add_argument("--photo", nargs=2, type=float, required=True)
a.add_argument("--fire", nargs="*", type=float), a.add_argument("--cut", nargs=2, type=float, default=(1e9, 1e9))
a.add_argument("--from", dest="start", type=float, default=0), a.add_argument("--to", type=float, default=1e9)
a.add_argument("--old-exposure", action="store_true")
a = a.parse_args()

video, matte, capture = cv2.VideoCapture(a.video), Matte(), RoomCapture()


def frames(start, end):
    n = round(start * 30)
    video.set(cv2.CAP_PROP_POS_FRAMES, n)
    while n < end * 30:
        ok, frame = video.read()
        if not ok:
            return
        yield n / 30, frame
        n += 1


photo = np.median([f for _, f in frames(*a.photo)][::2], axis=0).astype(np.uint8) if a.old_exposure else None
for t, frame in frames(*a.photo) if photo is None else ():
    photo = capture.update(frame, matte.update(frame), t)
    if photo is not None:
        break
if photo is None:
    raise SystemExit("The room was never empty and still for a second in that stretch.")

matte.reset()
effect, machine = Blink(), Machine(State.PRESENT)
tracker, holding = (None if a.fire is not None else HandTracker()), HoldDetector()
encoder = subprocess.Popen(
    ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", "30", "-i", "-",
     "-c:v", "h264_nvenc", "-cq", "19", "-pix_fmt", "yuv420p", a.out + ".silent.mp4"], stdin=subprocess.PIPE)
track, room, hum_from, count = [], None, None, 0
fires = sorted(a.fire or [])
for t, frame in frames(a.start, a.to):
    if a.cut[0] <= t < a.cut[1]:
        continue
    person = matte.update(frame)
    if room is None:
        if a.old_exposure:
            clear = _outside(person) & (_shrink(photo).max(2) < 0.93) & (_shrink(photo).min(2) > 0.04)
            photo = np.clip(photo * np.median(_shrink(frame)[clear] / _shrink(photo)[clear], axis=0), 0, 255).astype(np.uint8)
        room = RoomMatch(photo)
    room.update(frame, person, count / 30)
    if tracker is None:
        event = Event.FIRE if fires and t >= fires[0] else None
        fires = fires[1:] if event else fires
    else:
        event = holding.update(tracker.pose(frame, t), t)
    if event is Event.HOLD_START:
        hum_from = count
    elif event and hum_from is not None:
        track.append((hum_from, sounds.hum(0.4)[:round((count - hum_from) / 30 * sounds.RATE)]))
        hum_from = None
    if event is Event.FIRE:
        print(f"{'vanish' if machine.state is State.PRESENT else 'arrive'} at {count / 30:.2f}s", flush=True)
        machine.toggle(matte.healthy, True)
    leaving = machine.state is State.VANISHING
    shot = machine.tick()
    if shot == Shot(Kind.BLINK, 1):
        track.append((count, sounds.vanish() if leaving else sounds.arrive()))
    encoder.stdin.write(effect.render(shot, room.photo(), frame if shot.needs_live else None,
                                      person if shot.kind is Kind.BLINK else None).tobytes())
    count += 1
encoder.stdin.close()
assert encoder.wait() == 0

sound = np.zeros(round(count / 30 * sounds.RATE) + 1, np.float32)
for at, samples in track:
    i = round(at / 30 * sounds.RATE)
    part = samples[:len(sound) - i]
    sound[i:i + len(part)] += part
with wave.open(a.out + ".wav", "wb") as w:
    w.setnchannels(1), w.setsampwidth(2), w.setframerate(sounds.RATE)
    w.writeframes((np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes())
subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", a.out + ".silent.mp4", "-i", a.out + ".wav", "-c:v", "copy", "-c:a", "aac",
                "-movflags", "+faststart", a.out], check=True)
subprocess.run(["rm", a.out + ".silent.mp4", a.out + ".wav"], check=True)
print(f"{a.out}: {count / 30:.1f}s")
