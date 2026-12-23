"""Finds the user's face and hand, and watches for the gesture on its own thread."""
import logging
import os
import threading
from pathlib import Path

os.environ.setdefault("GLOG_minloglevel", "2")

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as tasks
from mediapipe.tasks.python import vision

from .gesture import Box, HoldDetector, is_pose, pick_face

MODELS = Path(__file__).resolve().parent.parent / "models"
CROP = 2.2          # half-width of the hand crop, in face widths; tighter crops lose the hand when the head turns
FACE_MEMORY = 2.0   # seconds to keep the last face while a hand hides it
log = logging.getLogger(__name__)


def _image(bgr):
    return mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)))


def neutral(bgr: np.ndarray) -> np.ndarray:
    """Cancel coloured light. The hand model barely sees skin that looks teal. Tracking only, never shown."""
    middle = np.median(bgr[::4, ::4].reshape(-1, 3), axis=0) + 1
    table = np.clip(np.arange(256)[:, None] * middle.mean() / middle, 0, 255).astype(np.uint8)
    return cv2.LUT(bgr, table.reshape(256, 1, 3))


class HandTracker:
    def __init__(self, models: Path = MODELS):
        options = lambda name: tasks.BaseOptions(model_asset_path=str(models / name))
        self._hands = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
            base_options=options("hand.task"), running_mode=vision.RunningMode.VIDEO, num_hands=2,
            min_hand_detection_confidence=0.2, min_hand_presence_confidence=0.2, min_tracking_confidence=0.2))
        self._faces = vision.FaceDetector.create_from_options(vision.FaceDetectorOptions(
            base_options=options("face.tflite"), running_mode=vision.RunningMode.IMAGE, min_detection_confidence=0.4))
        self._face, self._face_t, self._ms = None, 0.0, -1

    def _find_face(self, frame, t):
        h, w = frame.shape[:2]
        left = (w - h) // 2
        square = cv2.resize(frame[:, left:left + h], (540, 540))
        k = h / 540
        found = [Box(b.origin_x * k + left, b.origin_y * k, b.width * k, b.height * k)
                 for b in (d.bounding_box for d in self._faces.detect(_image(square)).detections)]
        if self._face and t - self._face_t > FACE_MEMORY:
            self._face = None
        face = pick_face(found, self._face)
        if face:
            old = self._face or face
            self._face, self._face_t = Box(*(0.7 * a + 0.3 * b for a, b in zip(old, face))), t
        return self._face

    def pose(self, frame: np.ndarray, t: float) -> bool:
        face = self._find_face(frame, t)
        if face is None:
            return False
        r = int(max(face.w, face.h) * CROP)
        cx, cy = face.centre
        x0, y0 = int(cx - r), int(cy - r * 0.75)
        h, w = frame.shape[:2]
        crop = np.zeros((2 * r, 2 * r, 3), np.uint8)
        xa, ya, xb, yb = max(x0, 0), max(y0, 0), min(x0 + 2 * r, w), min(y0 + 2 * r, h)
        if xb <= xa or yb <= ya:
            return False
        crop[ya - y0:yb - y0, xa - x0:xb - x0] = frame[ya:yb, xa:xb]
        self._ms = max(self._ms + 1, int(t * 1000))  # MediaPipe needs strictly increasing times
        result = self._hands.detect_for_video(_image(neutral(cv2.resize(crop, (512, 512), interpolation=cv2.INTER_AREA))), self._ms)
        return any(is_pose(np.array([[p.x * 2 * r + x0, p.y * 2 * r + y0] for p in hand]), face)
                   for hand in result.hand_landmarks)

    def close(self):
        self._hands.close()
        self._faces.close()


class HandWatcher:
    def __init__(self, on_event, tracker=None, hold: float = 0.4):
        self._on_event, self._tracker, self._detector = on_event, tracker or HandTracker(), HoldDetector(hold)
        self._newest, self._wake, self._closing, self.healthy = None, threading.Condition(), False, True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def submit(self, frame: np.ndarray, t: float):
        with self._wake:
            self._newest = (frame, t)
            self._wake.notify()

    def _run(self):
        while True:
            with self._wake:
                self._wake.wait_for(lambda: self._newest or self._closing)
                if self._closing:
                    return
                (frame, t), self._newest = self._newest, None
            try:
                event = self._detector.update(self._tracker.pose(frame, t), t)
                self.healthy = True
            except Exception:
                if self.healthy:
                    log.exception("Gesture tracking failed; the hotkey still works")
                self.healthy = False
                continue
            if event:
                self._on_event(event)

    def close(self):
        with self._wake:
            self._closing = True
            self._wake.notify()
        self._thread.join(timeout=2)
        self._tracker.close()
