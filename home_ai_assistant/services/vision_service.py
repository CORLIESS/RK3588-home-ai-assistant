import os
import time

from services.facial_expression_service import FacialExpressionService


class VisionService:
    def __init__(self, mqtt_service=None, source="hikvision_rtsp"):
        self.mqtt = mqtt_service
        self.source = source
        self.last_frame = None
        self.still_started_at = None
        self.face_expression = None
        if os.getenv("VISION_FACE_EMOTION_ENABLED", "1") not in {"0", "false", "False"}:
            try:
                self.face_expression = FacialExpressionService(source=source)
            except Exception as exc:
                print(f"face expression service disabled: {exc}")

    def analyze_frame(self, camera_frame):
        # 第一版先完成摄像头项目匹配和状态闭环，不在这里承诺人体识别精度。
        self.last_frame = camera_frame
        if self.face_expression is not None:
            emotion_state = self.face_expression.analyze_frame(camera_frame)
        else:
            emotion_state = {
                "face_detected": False,
                "face_count": 0,
                "emotion": "unknown",
                "confidence": 0.0,
                "raw_label": "unknown",
                "bbox": None,
                "source": self.source,
                "backend": "disabled",
                "timestamp": int(camera_frame.timestamp),
            }
        return {
            "person": {
                "person_detected": False,
                "count": 0,
                "confidence": 0.0,
                "source": self.source,
                "frame_width": camera_frame.width,
                "frame_height": camera_frame.height,
                "timestamp": int(camera_frame.timestamp),
            },
            "pose": {
                "person_id": None,
                "pose": "unknown",
                "fall_suspected": False,
                "still_seconds": 0,
                "confidence": 0.0,
                "source": "vision_service_placeholder",
                "timestamp": int(camera_frame.timestamp),
            },
            "emotion": emotion_state,
        }

    def publish_state(self, state):
        if self.mqtt is None:
            return

        self.mqtt.publish_person_state(state["person"])
        self.mqtt.publish_pose_state(state["pose"])
        self.mqtt.publish_vision_emotion_state(state["emotion"])

    def build_alert(self, alert_type, level="warning", message=None, need_confirm=True):
        return {
            "type": alert_type,
            "level": level,
            "message": message or "检测到疑似异常视觉状态，请确认。",
            "need_confirm": need_confirm,
            "confirmed": False,
            "source": "vision",
            "timestamp": int(time.time()),
            "actions": [],
        }

    def publish_alert(self, alert):
        if self.mqtt is not None:
            self.mqtt.publish_vision_alert(alert)
