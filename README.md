# Slipring

Vanish from, and appear in, a video call with a held gesture, a hard blink and a sound. The call sees an empty room
while you are gone, and still hears you.

## Before a meeting (about a minute)
1. Set your lights and chair. Turn the camera's own AI tracking off. Wear headphones.
2. Close whatever is using the webcam, then run `slipring run`.
3. Sit still while the camera settles, step out when told, and come back after the beep.
4. In the call choose camera **Slipring**, mic **Slipring-Mic**, and **your headphones as speaker**. Never pick a speaker with
   Slipring in its name: the call would hear itself. If the camera is not listed, reload the page.

You start invisible. **Your mic is live the whole time.**

## Controls
| | |
|---|---|
| Two fingertips together at the forehead or temple, held 0.4 s | Vanish or appear |
| `SUPER + X`, `slipring toggle` | The same, even if the gesture is not seen |
| `SUPER + SHIFT + X`, `slipring retake` | New room photo; 30 seconds to step out |
| `SUPER + M`, `slipring mute` | Mute or unmute your voice; the effects are still heard. Works after Slipring has stopped, too |
| `slipring status` | What is happening now |
| `slipring quit`, Ctrl+C | Stop, and put the camera's settings back |

A label on your own screens says INVISIBLE, MIC LIVE while you are gone. Sharing that screen shows it to others.

## If something goes wrong
- **Slipring stops during a call:** the call keeps your voice. Choose your real camera, or run `slipring run` again.
- **No voice after quitting:** a mute outlives Slipring. Press `SUPER + M`, or choose your real mic in the call.
- **"The camera is in use":** the message names the program. Close it there.
- **You moved something, or the light changed a lot:** take a new room photo.

## Settings
`~/.config/slipring/config.toml`: sounds (any audio file you have the rights to), hold time, where the label sits, camera, mic.
Hear a new sound in a real call before relying on it: `uv run python tools/ping_test.py pings`. Noise cancellation removes some.

## Setting up a machine
`uv sync`, `uv run python tools/fetch_models.py`, then [docs/setup.md](docs/setup.md) for the virtual camera and hotkeys.
The label needs `gtk4-layer-shell` and `python-gobject`. Tests: `uv run pytest -q -n 4`. Measurements: [docs/proofs.md](docs/proofs.md).

## Licence note
The outline model, Robust Video Matting, is GPL-3.0. Fine for personal use; check what it asks of you before sharing Slipring.
