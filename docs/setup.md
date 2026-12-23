# System setup

## Virtual camera
Close OBS, the OBSBOT software, and any browser tab using a camera. Then:

    sudo install -m 644 system/obsbot-virtual-camera.conf /etc/modprobe.d/obsbot-virtual-camera.conf
    sudo modprobe -r v4l2loopback && sudo modprobe v4l2loopback

Check with `v4l2-ctl --list-devices`: 42 is "OBSBOT Virtual Camera", 43 is "Slipring".

If the second command says the module is in use, find the program with `fuser -v /dev/video42`, close it, and retry.

### Undo

    sudo rm /etc/modprobe.d/obsbot-virtual-camera.conf
    sudo modprobe -r v4l2loopback && sudo modprobe v4l2loopback

## Hotkeys
In `~/.config/hypr/hyprland.lua`, next to the other binds (reload with `hyprctl reload`):

    -- Slipring: X = vanish/appear, SHIFT+X = new room photo, M = mute/unmute voice
    hl.bind(key("X"),             exec("/home/ahsan/projects/slipring/.venv/bin/slipring toggle"))
    hl.bind(key("SHIFT + X"),     exec("/home/ahsan/projects/slipring/.venv/bin/slipring retake"))
    hl.bind(key("M"),             exec("/home/ahsan/projects/slipring/.venv/bin/slipring mute"))

To undo, delete those lines.
