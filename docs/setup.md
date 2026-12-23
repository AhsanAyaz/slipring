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
