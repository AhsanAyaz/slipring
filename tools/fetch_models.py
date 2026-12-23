"""Download the tracking models once and check they are the exact files we tested."""
import hashlib
import urllib.request

from slipring.hands import MODELS

MP = "https://storage.googleapis.com/mediapipe-models"
FILES = {
    "rvm.onnx": ("https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp32.onnx",
                 "88d4531297118f595bf2fd60f6f566aec2e559393802d1f436c380f0cbbd2828"),
    "hand.task": (f"{MP}/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task",
                  "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1"),
    "face.tflite": (f"{MP}/face_detector/blaze_face_short_range/float16/latest/blaze_face_short_range.tflite",
                    "b4578f35940bf5a1a655214a1cce5cab13eba73c1297cd78e1a04c2380b0152f"),
}
MODELS.mkdir(exist_ok=True)
for name, (url, digest) in FILES.items():
    path = MODELS / name
    if not path.exists():
        data = urllib.request.urlopen(url, timeout=60).read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit(f"{name}: checksum mismatch, not saved")
        path.write_bytes(data)
    elif hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise SystemExit(f"{name}: existing file does not match, delete it and retry")
    print("ok", name)
