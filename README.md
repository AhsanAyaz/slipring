# Slipring

**Teleport out of your video calls.** Touch two fingers to your forehead, hold for 0.4 seconds, and you vanish in a flash.
Your chair is empty, but everyone can still hear you. Do it again to come back.

[![Someone in a Google Meet call touches two fingers to their forehead, turns into a white flash and is gone, then comes back the same way](docs/media/slipring-demo.webp)](docs/media/slipring-demo.mp4)

*Recorded live in Google Meet. [Watch the full clip with sound](docs/media/slipring-demo.mp4) (24 seconds, with bright flashes).*

Slipring sits between your webcam and Google Meet as a virtual camera and microphone. Everything runs on your own computer.

- **Gesture or hotkey** to vanish and appear
- **Your outline, not a box:** a body-shaped flash, tracked live on the graphics card
- **Your voice stays live** while you are gone, and a label on your own screen keeps reminding you
- **Works in OBS too**, for recording

## Will it work for me?
It was built for one desk: Arch Linux, Hyprland, an RTX 2070 Super, an OBSBOT Tiny 3 Lite and Google Meet in Chrome.
Nothing else has been tested.

| Needed | Notes |
|---|---|
| Linux with PipeWire | No Windows or macOS version |
| NVIDIA graphics card | Without one the outline runs on the processor, probably too slowly for the flash |
| A 1080p webcam | If its exposure, colour and focus cannot be controlled, Slipring leaves them on automatic |
| Headphones | Otherwise the call hears the sounds twice |
| A desktop with layer-shell, such as Hyprland, Sway or KDE | Only for the on-screen label |

## Install
On Arch:

    sudo pacman -S --needed uv git ffmpeg v4l-utils psmisc v4l2loopback-dkms linux-headers gtk4-layer-shell python-gobject
    git clone https://github.com/AhsanAyaz/slipring && cd slipring
    uv sync                                  # large: it includes NVIDIA's CUDA libraries
    uv run python tools/fetch_models.py      # 23 MB, checked against known checksums
    uv run python -m slipring.config         # creates ~/.config/slipring

`linux-headers` must match your kernel (`linux-lts-headers` for `linux-lts`, and so on).
Then follow [docs/setup.md](docs/setup.md) for the virtual camera, the `slipring` command and the hotkeys.

## Before a meeting (about a minute)
1. Set your lights and chair. Turn off any tracking the camera does itself. Put your headphones on.
2. Close whatever is using the webcam, then run `slipring run`. The first time, it asks which
   camera to use if you have several.
3. Sit still while the camera settles, step out when told, and come back after the beep.
4. In the call choose camera **Slipring**, mic **Slipring-Mic**, and **your headphones as speaker**. Never pick a speaker with
   Slipring in its name: the call would hear itself. If the camera is not listed, reload the page.

You start invisible. **Your mic is live the whole time.**

## Controls
| | |
|---|---|
| Two fingertips together at the forehead or temple, held 0.4 s | Vanish or appear |
| `slipring camera` | Choose another camera |
| `slipring toggle` | The same, even if the gesture is not seen |
| `slipring retake` | New room photo; 30 seconds to step out |
| `slipring mute` | Mute or unmute your voice; the effects are still heard. Works after Slipring has stopped, too |
| `slipring status` | What is happening now |
| `slipring quit`, Ctrl+C | Stop, and put the camera's settings back |

`toggle`, `retake` and `mute` make good hotkeys. The label shows on your own screens; sharing a whole screen shows it to others.

## If something goes wrong
- **Slipring stops during a call:** the call keeps your voice. Choose your real camera, or run `slipring run` again.
- **No voice after quitting:** a mute outlives Slipring. Run `slipring mute`, or choose your real mic in the call.
- **No beep after stepping out:** after 12 seconds, the terminal and the label say what is in the way and where in the picture:
  something shaped like a person, or something moving.
- **It stays at "look at the screen":** after about 12 seconds Slipring names the camera it is using. If it is the wrong one, stop
  Slipring and run `slipring camera`.
- **"The camera is in use":** the message names the program. Close it there.
- **You moved something, or the light changed a lot:** take a new room photo.
- **The virtual camera is missing after a kernel update:** restart the computer.

## Settings
`~/.config/slipring/config.toml`: sounds, hold time, where the label sits, camera and mic. The mic is your default one unless you
name another. Any audio file you have the rights to can be a sound. Test a new one in a real call first
(`uv run python tools/ping_test.py pings`): Meet's noise cancellation removes sounds that are unlike speech.

## How it works
MediaPipe finds the face and hand, Robust Video Matting cuts out the person, a small shader draws the flash, and a photo of the
empty room takes over. While you are gone, live camera pictures are never
sent. If the drawing fails, the call sees the empty room.

The [design](docs/superpowers/specs/2026-12-23-slipring-design.md), [plan](docs/superpowers/plans/2026-12-23-slipring.md) and
[measurements](docs/proofs.md) are all here. Tests: `uv run pytest -q -n 4`. Built with [Claude Code](https://claude.com/claude-code).

## Licence
Slipring is free software under the [GNU General Public License, version 3 or later](LICENSE): use it, change it and share it. If
you pass on a version, changed or not, it must come with its source under the same licence. It comes with no warranty.

Not included in this repository, and under their own terms:
- [Robust Video Matting](https://github.com/PeterL1n/RobustVideoMatting) model, GPL-3.0, downloaded by `fetch_models.py`
- [MediaPipe](https://github.com/google-ai-edge/mediapipe) and its hand and face models, Apache-2.0
- NVIDIA's CUDA libraries, proprietary, installed by `uv sync`
