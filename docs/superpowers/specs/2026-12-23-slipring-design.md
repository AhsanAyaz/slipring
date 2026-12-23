# Slipring: design

Status: approved by the user on 2026-12-23.

## Intent
Vanish from and appear in online meetings with a held gesture, a hard blink and a ping. Made for the fun of
teleporting, for two uses: a live online workshop, and a video for the author's audience.
Success: it fires when meant to, never when not, and feels instant.

**Originality.** Slipring has its own name, look and synthesized sound. It does not copy the visuals or audio of any
show, and ships no third-party effect audio.

## Goals
- Gesture toggles present/gone. The person stays in their seat throughout.
- While gone, the meeting sees an empty-room photo and still hears the voice (deliberate gag).
- Start in "gone", so one can join as an empty room and then appear.
- Same setup works for live calls and for recording in OBS.

## Non-goals (v1)
Packaging for other people or machines, Windows/macOS, multiple effects, a settings UI, in-room projector workshops,
automatically joining or leaving calls.

## Anti-goals
- A frozen or black picture mid-workshop.
- Firing while talking, scratching or adjusting glasses.
- Leaking a live camera frame while gone.
- Forgetting the mic is live.

## Approaches
1. OBS scene transition between camera and room photo. Most reliable, but no body-shaped effect or gesture.
2. **OBS plus a body-tracking program. Chosen by the user.** Effect follows the body and a gesture can trigger it.
   Costs GPU work and more moving parts.
3. Stand-alone virtual camera app replacing OBS. Most control, but rebuilds what OBS does.

## User experience
1. Start Slipring, seated in the normal spot, with the camera's AI tracking already turned off by the user. Slipring lets
   exposure, white balance and focus settle on the seated person, then locks all three. It never pans, tilts or zooms.
2. It asks the person to step out, putting the chair back. When the scene has been still and person-free for 1 s, it
   takes the room photo with those same locked settings and confirms with a beep.
3. State is GONE. Join the call, gesture, appear.
4. Gesture again to vanish.

| Control | Action |
|---|---|
| Gesture | Toggle |
| Toggle hotkey | Toggle; works even if tracking has failed |
| Retake hotkey | New room photo; refused while a person is visible |
| Mute hotkey | Mute/unmute voice only, never the ping |
| Quit | Restore the camera's previous exposure, white-balance and focus settings |

While GONE, a small always-visible local indicator says **INVISIBLE, MIC LIVE** (or MIC MUTED). It must never appear in
the meeting video. It will show in a full-screen share, so its position is configurable.

## Gesture
Index and middle fingertips together at the forehead or temple, hand raised. Held 0.4 s to fire. It re-arms only after
the hand has been away for 0.5 s, so one hold cannot fire twice.
Spike finding: whole-frame hand detection failed entirely. Video-mode tracking on a crop around the last known face
caught 2 of 2 gestures, with 0 false triggers in about 37 s of footage. Checks took about 36 ms on CPU, so they run on their own
thread using the newest frame, never blocking video. Hold is measured in time, not frames.
If both targets cannot be met, **no false fires wins**: lengthen the hold first (up to 0.8 s), then rely on the hotkey.

## Blink (about 0.13 s)
Body brightens with a coral rim; solid white silhouette over the room photo; silhouette pinches inward; four-point
glint; gone. The room gives a small decaying shudder (about 0.3 s). Arrival is the reverse, without the shudder.
Fix from spike: the pinched silhouette must not show a flat cut at the frame's bottom edge.
Reference: `reference/take-three.mp4` is the look and timing to match; `reference/render3.py` has the exact colours,
curves and pitches. It is throwaway code: read values from it, do not build on it. `reference/` is personal footage and
is git-ignored.

## Sound
A faint hum rises during the hold and stops if the hold is abandoned. The ping lands on the white silhouette frame.
Vanish is a short hiss into a ringing tone; arrive is a rising sung chime. Both are voice-like
so Meet's noise cancellation keeps them; it removed the ping in `reference/render3.py`, which these replace. Sounds are synthesized to WAV files; the config can point to another
file that the user has the rights to use.

## How it fits together
```
OBSBOT camera -> Slipring -> virtual camera "Slipring" -> meeting app, or OBS as a source
Shure MV7 mic -> virtual mic "Slipring Mic" <- hum and ping      (also played locally)
                          -> meeting app, or OBS
```
- Python program, 1920x1080 at 30 fps, on this Arch/Hyprland machine with an RTX 2070 Super.
- Threads: capture; gesture; render/output. Output keeps a steady 30 fps clock whatever the others do.
- PRESENT passes camera frames through untouched. Outline tracking is kept warm so the blink starts without delay.
  Spike: 13 ms median, 17 ms p95 on the GPU at 960x540.
- GONE sends only the stored photo.
- The video device is a new v4l2loopback device. `/dev/video42` belongs to the OBSBOT software and is left alone.
- The virtual mic uses PipeWire. The voice path is a PipeWire link, not Python, so it survives a program crash.
- Hotkeys are Hyprland binds that call a small `slipring` command, which talks to the program over a local socket.
- No network use at run time. No camera frame is written to disk except the room photo, kept for the session only.

## When things go wrong
| Failure | Behaviour |
|---|---|
| Outline tracking fails or is late | 0.15 s cross-fade instead of blink; state still changes |
| Gesture tracking fails | Hotkey still works; local warning |
| Camera stalls while PRESENT | Hold last frame, local warning, keep retrying |
| Camera stalls while GONE | Room photo continues; refuse to appear until frames return |
| Program crashes | Voice continues; video stops. Recovery is choosing the real camera in the meeting app |
| Camera is busy at start | Say which program holds it; never close it |
| Room changed since the photo | Local warning suggesting a retake |

## Constraints
- **Must work: Google Meet in Chrome** on this machine. Other meeting apps are best effort.
- The user wears headphones, so hum and ping play locally with no echo handling. Slipring reminds them at start.
- System changes (loopback device, Hyprland binds) are shown to the user and applied only with their approval.
- The outline model used in the spike, Robust Video Matting, is GPL-3.0. Fine for personal use; revisit before sharing.
- Only one program can read the camera, so OBS must use the Slipring device rather than the camera.

## Prove first, in this order
1. **Ping through Google Meet in Chrome**, heard from a second participant, with Meet's noise cancellation on and off.
   If it is swallowed when on, reshape the ping first; turning noise cancellation off is the fallback.
2. **Whole live pipeline** holds 30 fps for 30 minutes, with under 100 ms added delay, while a call is running.
3. **Gesture reliability** on a longer recording: many gestures, plus talking, scratching and adjusting glasses.
4. **Exposure, white-balance and focus lock** works on this camera, and the room does not visibly jump.

## Done when
- 20 deliberate gestures: at least 19 fire. 30 minutes of normal talking: 0 fire.
- No live frame appears in recorded output during GONE, including at both edges of the blink.
- Every failure in the table has been provoked and behaves as described.
- A full rehearsal succeeds: join gone, appear, talk, vanish, talk while gone, leave.

State logic, gesture rules and the no-leak rule get automated tests; camera, sound and call behaviour are checked live.

## Left to the builder
Module layout, libraries, socket format, indicator technology, config format, thresholds within the limits above.
