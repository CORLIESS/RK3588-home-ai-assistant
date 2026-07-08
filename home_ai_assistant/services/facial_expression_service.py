import os
import time
from pathlib import Path

import cv2
import numpy as np


FER2013_LABELS = [
    "angry",
    "disgust",
    "fear",
    "happy",
    "sad",
    "surprise",
    "neutral",
]

PROJECT_EMOTION_MAP = {
    "angry": "angry",
    "disgust": "anxious",
    "fear": "anxious",
    "happy": "happy",
    "sad": "sad",
    "surprise": "anxious",
    "neutral": "calm",
}


def _softmax(values):
    arr = np.asarray(values, dtype=np.float32).reshape(-1)
    arr = arr - np.max(arr)
    exp = np.exp(arr)
    return exp / max(float(np.sum(exp)), 1e-6)


class FacialExpressionService:
    """Face crop + facial expression classifier.

    Runtime priority:
    1. RKNN model on RK3588 NPU when FER_RKNN_MODEL points to a .rknn file.
    2. ONNX model via OpenCV DNN when FER_ONNX_MODEL points to a .onnx file.
    3. No-classifier mode: face detection remains available, emotion is unknown.
    """

    def __init__(
        self,
        model_path=None,
        backend=None,
        source="face_expression",
        face_detector_path=None,
    ):
        self.source = source
        self.backend = (backend or os.getenv("FER_BACKEND", "auto")).lower()
        self.model_path = Path(
            model_path
            or os.getenv("FER_RKNN_MODEL")
            or os.getenv("FER_ONNX_MODEL")
            or "models/facial_expression/fer2013.rknn"
        )
        self.resize_size = int(os.getenv("FER_RESIZE_SIZE", "48"))
        self.input_size = int(os.getenv("FER_INPUT_SIZE", "44"))
        self.input_layout = os.getenv("FER_RKNN_INPUT_LAYOUT", "NCHW").upper()
        self.detect_width = int(os.getenv("FER_DETECT_WIDTH", "320"))
        self.labels = FER2013_LABELS
        self.rknn = None
        self.onnx_net = None
        self.runtime_backend = "none"

        cascade_path = face_detector_path or os.getenv("FER_FACE_CASCADE")
        if not cascade_path:
            cascade_path = str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml")
        self.face_detector = cv2.CascadeClassifier(cascade_path)
        if self.face_detector.empty():
            raise RuntimeError(f"Failed to load face detector: {cascade_path}")

        self._load_classifier()

    def _load_classifier(self):
        if self.backend in {"auto", "rknn"} and self.model_path.suffix.lower() == ".rknn":
            if self.model_path.exists() and self._load_rknn():
                print(f"face expression backend: rknn model={self.model_path}")
                return
            print(f"face expression rknn not loaded: {self.model_path}")
            if self.backend == "rknn":
                raise RuntimeError(f"RKNN model is not usable: {self.model_path}")

        onnx_path = Path(os.getenv("FER_ONNX_MODEL", str(self.model_path)))
        if self.backend in {"auto", "onnx"} and onnx_path.suffix.lower() == ".onnx" and onnx_path.exists():
            self.onnx_net = cv2.dnn.readNetFromONNX(str(onnx_path))
            self.runtime_backend = "onnx"
            self.model_path = onnx_path
            print(f"face expression backend: onnx model={self.model_path}")
            return

        print("face expression backend: none")
        self.runtime_backend = "none"

    def _load_rknn(self):
        try:
            from rknnlite.api import RKNNLite
        except ImportError:
            return False

        self.rknn = RKNNLite()
        ret = self.rknn.load_rknn(str(self.model_path))
        if ret != 0:
            self.rknn = None
            return False

        target = os.getenv("FER_RKNN_TARGET", "").strip()
        ret = self.rknn.init_runtime(target=target) if target else self.rknn.init_runtime()
        if ret != 0:
            self.rknn.release()
            self.rknn = None
            return False

        self.runtime_backend = "rknn"
        return True

    def release(self):
        if self.rknn is not None:
            self.rknn.release()
            self.rknn = None

    def detect_faces(self, frame):
        scale = 1.0
        detect_frame = frame
        if self.detect_width > 0 and frame.shape[1] > self.detect_width:
            scale = self.detect_width / float(frame.shape[1])
            detect_frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

        gray = cv2.cvtColor(detect_frame, cv2.COLOR_BGR2GRAY)
        faces = self.face_detector.detectMultiScale(
            gray,
            scaleFactor=float(os.getenv("FER_FACE_SCALE_FACTOR", "1.1")),
            minNeighbors=int(os.getenv("FER_FACE_MIN_NEIGHBORS", "5")),
            minSize=(int(os.getenv("FER_FACE_MIN_SIZE", "48")), int(os.getenv("FER_FACE_MIN_SIZE", "48"))),
        )
        if scale != 1.0:
            faces = [
                (
                    int(x / scale),
                    int(y / scale),
                    int(w / scale),
                    int(h / scale),
                )
                for x, y, w, h in faces
            ]
        return sorted(faces, key=lambda box: box[2] * box[3], reverse=True)

    def _preprocess_face(self, frame, box):
        x, y, w, h = [int(v) for v in box]
        pad = int(0.12 * max(w, h))
        x0 = max(x - pad, 0)
        y0 = max(y - pad, 0)
        x1 = min(x + w + pad, frame.shape[1])
        y1 = min(y + h + pad, frame.shape[0])
        crop = frame[y0:y1, x0:x1]
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        resized = cv2.resize(gray, (self.resize_size, self.resize_size), interpolation=cv2.INTER_AREA)
        if self.resize_size > self.input_size:
            offset = (self.resize_size - self.input_size) // 2
            resized = resized[offset:offset + self.input_size, offset:offset + self.input_size]
        rgb_like = np.repeat(resized[:, :, None], 3, axis=2)
        return rgb_like

    def _infer_rknn(self, face):
        if self.input_layout == "NCHW":
            model_input = np.transpose(face.astype(np.uint8), (2, 0, 1))[None, :, :, :]
        else:
            model_input = face.astype(np.uint8)[None, :, :, :]
        outputs = self.rknn.inference(inputs=[model_input])
        return np.asarray(outputs[0]).reshape(-1)

    def _infer_onnx(self, face):
        blob = face.astype(np.float32) / 255.0
        blob = np.transpose(blob, (2, 0, 1))[None, :, :, :]
        self.onnx_net.setInput(blob)
        return self.onnx_net.forward().reshape(-1)

    def classify_face(self, frame, box):
        if self.runtime_backend == "none":
            return {
                "raw_label": "unknown",
                "emotion": "unknown",
                "confidence": 0.0,
            }

        face = self._preprocess_face(frame, box)
        if self.runtime_backend == "rknn":
            logits = self._infer_rknn(face)
        else:
            logits = self._infer_onnx(face)

        probs = _softmax(logits)
        index = int(np.argmax(probs))
        raw_label = self.labels[index] if index < len(self.labels) else "unknown"
        return {
            "raw_label": raw_label,
            "emotion": PROJECT_EMOTION_MAP.get(raw_label, "unknown"),
            "confidence": float(probs[index]),
        }

    def analyze_frame(self, camera_frame):
        frame = camera_frame.frame
        faces = self.detect_faces(frame)
        timestamp = int(getattr(camera_frame, "timestamp", time.time()))

        if not faces:
            return {
                "face_detected": False,
                "face_count": 0,
                "emotion": "unknown",
                "confidence": 0.0,
                "raw_label": "unknown",
                "bbox": None,
                "source": self.source,
                "backend": self.runtime_backend,
                "timestamp": timestamp,
            }

        box = faces[0]
        result = self.classify_face(frame, box)
        x, y, w, h = [int(v) for v in box]
        return {
            "face_detected": True,
            "face_count": len(faces),
            "emotion": result["emotion"],
            "confidence": result["confidence"],
            "raw_label": result["raw_label"],
            "bbox": {"x": x, "y": y, "w": w, "h": h},
            "source": self.source,
            "backend": self.runtime_backend,
            "timestamp": timestamp,
        }
