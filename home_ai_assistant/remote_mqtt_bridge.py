from __future__ import annotations

import json
import os
import queue
import signal
import threading
import time
import uuid
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any

import paho.mqtt.client as mqtt

from main import handle_user_text


REMOTE_IN_TOPIC = os.getenv("REMOTE_MQTT_IN_TOPIC", "home/remote/user/message")
REMOTE_CHAT_TOPIC = os.getenv("REMOTE_MQTT_CHAT_TOPIC", "home/remote/chat/message")
SNAPSHOT_TOPIC = os.getenv("REMOTE_MQTT_SNAPSHOT_TOPIC", "home/assistant/snapshot")
SUBSCRIBE_TOPIC = os.getenv("REMOTE_MQTT_SUBSCRIBE_TOPIC", "home/#")
ALERT_TOPIC = os.getenv("REMOTE_MQTT_ALERT_TOPIC", "home/ai/alert/state")

FALL_ALERT_COOLDOWN_SECONDS = float(os.getenv("FALL_ALERT_COOLDOWN_SECONDS", "90"))
FALL_ALERT_PROACTIVE_URL = os.getenv("FALL_ALERT_PROACTIVE_URL", "http://127.0.0.1:8765/api/proactive")
FALL_ALERT_PROACTIVE_ENABLED = os.getenv("FALL_ALERT_PROACTIVE_ENABLED", "1") in {"1", "true", "True"}
FALL_ALERT_SPEAK = os.getenv("FALL_ALERT_SPEAK", "1") in {"1", "true", "True"}
FALL_ALERT_PROACTIVE_TIMEOUT_SECONDS = float(os.getenv("FALL_ALERT_PROACTIVE_TIMEOUT_SECONDS", "30"))
FALL_ALERT_ACCEPT_STATE_FALLEN = os.getenv("FALL_ALERT_ACCEPT_STATE_FALLEN", "0") in {"1", "true", "True"}


DEVICE_TOPICS = {
    "home/livingroom/light/set": "livingroom_light",
    "home/livingroom/light/state": "livingroom_light",
    "home/curtain/set": "curtain",
    "home/curtain/state": "curtain",
    "home/fan/set": "fan",
    "home/fan/state": "fan",
    "home/ambient/light/set": "ambient_light",
    "home/ambient/light/state": "ambient_light",
    "home/speaker/set": "speaker",
    "home/speaker/state": "speaker",
}


DEVICE_NAMES = {
    "livingroom_light": "客厅灯",
    "curtain": "窗帘",
    "fan": "风扇",
    "ambient_light": "氛围灯",
    "speaker": "音响",
}


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def parse_payload(payload: bytes | str | dict[str, Any]) -> Any:
    if isinstance(payload, dict):
        return payload
    if isinstance(payload, bytes):
        payload = payload.decode("utf-8", errors="ignore")
    if isinstance(payload, str):
        text = payload.strip()
        if not text:
            return {}
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"text": text}
    return payload


def bool_from_payload(payload: dict[str, Any]) -> bool | None:
    for key in ("on", "power", "enabled", "state"):
        if key not in payload:
            continue
        value = payload.get(key)
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        value_text = str(value).strip().lower()
        if value_text in {"on", "open", "true", "1", "开启", "打开"}:
            return True
        if value_text in {"off", "close", "closed", "false", "0", "关闭", "关"}:
            return False
    return None


def control_cmd_to_on(cmd: str) -> bool | None:
    cmd = str(cmd or "").strip().lower()
    if cmd in {"turn_on", "on", "open"}:
        return True
    if cmd in {"turn_off", "off", "close"}:
        return False
    return None


def looks_like_status_query(text: str) -> bool:
    compact = "".join(str(text or "").split())
    markers = (
        "家里有没有人",
        "家里面有没有人",
        "家中有人",
        "家中无人",
        "有没有陌生人",
        "陌生人",
        "设备状态",
        "设备开启",
        "哪些设备",
        "外设状态",
        "开关情况",
        "心情怎么样",
        "情绪怎么样",
        "家里情况",
        "家里面现在",
    )
    return any(marker in compact for marker in markers)


def looks_like_control_request(text: str) -> bool:
    compact = "".join(str(text or "").split())
    devices = ("灯", "窗帘", "风扇", "氛围灯", "音响")
    actions = ("打开", "关闭", "调到", "调成", "设置", "设成", "切换")
    return any(device in compact for device in devices) and any(action in compact for action in actions)


class RemoteState:
    def __init__(self) -> None:
        self.devices: dict[str, dict[str, Any]] = {
            device_id: {
                "id": device_id,
                "name": name,
                "on": False,
                "brightness": 0,
                "mode": "",
                "updated_at": "",
            }
            for device_id, name in DEVICE_NAMES.items()
        }
        self.presence = {
            "person_detected": False,
            "person_count": 0,
            "known": False,
            "stranger": False,
            "name": "",
            "emotion": "unknown",
            "confidence": 0.0,
            "room": "",
            "updated_at": "",
        }
        self.pose = {
            "pose": "unknown",
            "fall_suspected": False,
            "fall_confirmed": False,
            "still_seconds": 0,
            "confidence": 0.0,
            "updated_at": "",
        }
        self.ai = {
            "emotion": "unknown",
            "confidence": 0.0,
            "last_user": "",
            "last_reply": "",
            "updated_at": "",
        }
        self.last_topic = ""
        self.updated_at = ""
        self.lock = threading.Lock()

    def update_from_mqtt(self, topic: str, payload: Any) -> bool:
        if not isinstance(payload, dict):
            return False
        with self.lock:
            self.last_topic = topic
            self.updated_at = now_iso()
            changed = False

            if topic in DEVICE_TOPICS:
                device_id = DEVICE_TOPICS[topic]
                device = self.devices.setdefault(
                    device_id,
                    {"id": device_id, "name": DEVICE_NAMES.get(device_id, device_id)},
                )
                cmd = payload.get("cmd") or payload.get("action")
                on_value = control_cmd_to_on(str(cmd or ""))
                if on_value is None:
                    on_value = bool_from_payload(payload)
                if on_value is not None:
                    device["on"] = on_value
                    changed = True
                if cmd == "set_brightness" or "brightness" in payload:
                    try:
                        device["brightness"] = int(payload.get("value", payload.get("brightness", 0)))
                        changed = True
                    except (TypeError, ValueError):
                        pass
                if cmd == "set_mode" or "mode" in payload:
                    device["mode"] = str(payload.get("value", payload.get("mode", "")))
                    changed = True
                device["updated_at"] = self.updated_at

            elif topic == "home/vision/person/state":
                self.presence["person_detected"] = bool(payload.get("person_detected", payload.get("detected", False)))
                self.presence["person_count"] = int(payload.get("count", payload.get("person_count", 0)) or 0)
                self.presence["room"] = str(payload.get("room", payload.get("location", "")) or "")
                self.presence["updated_at"] = self.updated_at
                changed = True

            elif topic == "home/vision/emotion/state":
                if "face_detected" in payload or "face_count" in payload:
                    self.presence["person_detected"] = bool(payload.get("face_detected", False))
                    self.presence["person_count"] = int(payload.get("face_count", 1 if payload.get("face_detected") else 0) or 0)
                self.presence["emotion"] = str(payload.get("emotion", self.presence["emotion"]) or "unknown")
                self.presence["confidence"] = float(payload.get("confidence", self.presence["confidence"]) or 0)
                self.presence["known"] = bool(payload.get("known", payload.get("face_known", self.presence["known"])))
                self.presence["stranger"] = bool(payload.get("stranger", payload.get("unknown", self.presence["stranger"])))
                self.presence["name"] = str(payload.get("name", payload.get("member", self.presence["name"])) or "")
                self.presence["room"] = str(payload.get("room", payload.get("location", self.presence["room"])) or "")
                self.presence["updated_at"] = self.updated_at
                changed = True

            elif topic == "home/vision/pose/state":
                self.pose["pose"] = str(payload.get("pose", self.pose["pose"]) or "unknown")
                self.pose["fall_suspected"] = bool(payload.get("fall_suspected", False))
                self.pose["fall_confirmed"] = bool(payload.get("fall_confirmed", False))
                self.pose["still_seconds"] = int(payload.get("still_seconds", 0) or 0)
                self.pose["confidence"] = float(payload.get("confidence", 0) or 0)
                self.pose["updated_at"] = self.updated_at
                changed = True

            elif topic == "home/ai/dialog/state":
                self.ai["last_user"] = str(payload.get("user", "") or "")
                self.ai["last_reply"] = str(payload.get("reply", "") or "")
                self.ai["emotion"] = str(payload.get("emotion", self.ai["emotion"]) or "unknown")
                self.ai["confidence"] = float(payload.get("confidence", self.ai["confidence"]) or 0)
                self.ai["updated_at"] = self.updated_at
                changed = True

            elif topic == "home/ai/emotion/state":
                self.ai["emotion"] = str(payload.get("emotion", self.ai["emotion"]) or "unknown")
                self.ai["confidence"] = float(payload.get("confidence", self.ai["confidence"]) or 0)
                self.ai["updated_at"] = self.updated_at
                changed = True

            return changed

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return {
                "devices": list(self.devices.values()),
                "presence": dict(self.presence),
                "pose": dict(self.pose),
                "ai": dict(self.ai),
                "last_topic": self.last_topic,
                "updated_at": self.updated_at or now_iso(),
            }

    def summary_text(self) -> str:
        snap = self.snapshot()
        presence = snap["presence"]
        devices = snap["devices"]
        pose = snap["pose"]

        if presence.get("person_detected"):
            if presence.get("stranger"):
                person_text = f"家里检测到 {presence.get('person_count', 1)} 个人，其中可能有陌生人。"
            elif presence.get("name"):
                person_text = f"家里有人，当前识别到 {presence['name']}。"
            else:
                person_text = f"家里有人，检测人数 {presence.get('person_count', 1)}。"
        else:
            person_text = "目前没有检测到家里有人。"

        if presence.get("emotion") and presence.get("emotion") != "unknown":
            person_text += f" 当前表情/情绪是 {presence['emotion']}，置信度约 {round(float(presence.get('confidence') or 0) * 100)}%。"

        if pose.get("fall_confirmed"):
            person_text += " 紧急提醒：姿态检测已确认有人疑似摔倒。"
        elif pose.get("fall_suspected"):
            person_text += " 注意：姿态检测提示可能存在摔倒风险。"

        on_devices = [d["name"] for d in devices if d.get("on")]
        off_devices = [d["name"] for d in devices if not d.get("on")]
        device_text = "当前开启的设备：" + ("、".join(on_devices) if on_devices else "暂无") + "。"
        if off_devices:
            device_text += " 关闭的设备：" + "、".join(off_devices) + "。"

        return person_text + " " + device_text


class RemoteBridge:
    def __init__(self) -> None:
        self.host = os.getenv("MQTT_HOST", "47.106.204.187")
        self.port = int(os.getenv("MQTT_PORT", "1883"))
        self.qos = int(os.getenv("MQTT_QOS", "1"))
        self.retain_snapshot = os.getenv("REMOTE_MQTT_RETAIN_SNAPSHOT", "1") in {"1", "true", "True"}
        self.snapshot_interval = float(os.getenv("REMOTE_MQTT_SNAPSHOT_INTERVAL_SECONDS", "5"))
        self.state = RemoteState()
        self.queue: queue.Queue[dict[str, Any]] = queue.Queue()
        self.running = threading.Event()
        self.running.set()
        self.fall_alert_active = False
        self.last_fall_alert_at = 0.0

        self.client = mqtt.Client()
        username = os.getenv("MQTT_USER")
        password = os.getenv("MQTT_PASSWORD")
        if username:
            self.client.username_pw_set(username, password)
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message
        self.client.on_disconnect = self.on_disconnect

    def on_connect(self, client, userdata, flags, rc):
        if rc == 0:
            print(f"[remote_mqtt] connected {self.host}:{self.port}")
            client.subscribe(SUBSCRIBE_TOPIC, qos=self.qos)
            print(f"[remote_mqtt] subscribed {SUBSCRIBE_TOPIC}")
            self.publish_snapshot()
        else:
            print(f"[remote_mqtt] connect failed rc={rc}")

    def on_disconnect(self, client, userdata, rc):
        print(f"[remote_mqtt] disconnected rc={rc}")

    def on_message(self, client, userdata, msg):
        topic = msg.topic or ""
        payload = parse_payload(msg.payload)
        if topic == REMOTE_IN_TOPIC:
            text = str((payload or {}).get("text", "") if isinstance(payload, dict) else payload).strip()
            if text:
                self.queue.put(
                    {
                        "text": text,
                        "sender": (payload or {}).get("sender", "owner") if isinstance(payload, dict) else "owner",
                        "request_id": (payload or {}).get("request_id", str(uuid.uuid4())) if isinstance(payload, dict) else str(uuid.uuid4()),
                        "raw": payload,
                    }
                )
            return

        if self.state.update_from_mqtt(topic, payload):
            self.publish_snapshot()
            if topic == "home/vision/pose/state" and isinstance(payload, dict):
                self.handle_pose_alert(payload)

    def publish_json(self, topic: str, payload: dict[str, Any], retain: bool = False) -> None:
        self.client.publish(
            topic,
            json.dumps(payload, ensure_ascii=False),
            qos=self.qos,
            retain=retain,
        )

    def publish_chat(self, role: str, text: str, request_id: str = "", extra: dict[str, Any] | None = None) -> None:
        payload = {
            "id": str(uuid.uuid4()),
            "role": role,
            "name": "主人" if role == "user" else "小智",
            "text": text,
            "request_id": request_id,
            "ts": now_iso(),
            "source": "rk_remote_bridge",
        }
        if extra:
            payload.update(extra)
        self.publish_json(REMOTE_CHAT_TOPIC, payload)

    def publish_snapshot(self) -> None:
        self.publish_json(SNAPSHOT_TOPIC, self.state.snapshot(), retain=self.retain_snapshot)

    def handle_pose_alert(self, payload: dict[str, Any]) -> None:
        fall_confirmed = bool(payload.get("fall_confirmed", False)) or (
            FALL_ALERT_ACCEPT_STATE_FALLEN and str(payload.get("state", "")).lower() == "fallen"
        )
        if not fall_confirmed:
            if self.fall_alert_active and str(payload.get("state", "")).lower() in {"normal", "recovered", "standing"}:
                self.fall_alert_active = False
            return

        now = time.time()
        if self.fall_alert_active and now - self.last_fall_alert_at < FALL_ALERT_COOLDOWN_SECONDS:
            return
        if now - self.last_fall_alert_at < FALL_ALERT_COOLDOWN_SECONDS:
            return

        self.fall_alert_active = True
        self.last_fall_alert_at = now
        text = self.build_fall_alert_text(payload)
        request_id = f"fall_{int(now)}"
        alert_payload = {
            "alert_type": "fall",
            "severity": "critical",
            "text": text,
            "source": payload.get("source") or "qt_rknn_pose",
            "pose": payload,
            "ts": now_iso(),
        }
        print(f"[remote_mqtt] fall alert: {text}")
        self.publish_json(ALERT_TOPIC, alert_payload)
        self.publish_chat(
            "assistant",
            text,
            request_id=request_id,
            extra={
                "alert": True,
                "alert_type": "fall",
                "severity": "critical",
                "emotion": "concerned",
                "confidence": payload.get("confidence", 1.0),
            },
        )
        if FALL_ALERT_PROACTIVE_ENABLED and FALL_ALERT_PROACTIVE_URL:
            threading.Thread(
                target=self.post_proactive_alert,
                args=(text, payload),
                daemon=True,
            ).start()

    def build_fall_alert_text(self, payload: dict[str, Any]) -> str:
        room = str(payload.get("room") or payload.get("location") or "").strip()
        source = str(payload.get("source") or "").strip()
        still_seconds = payload.get("still_seconds", 0)
        confidence = payload.get("confidence", 0)

        place = room or ("摄像头画面中" if source else "家中")
        try:
            still = float(still_seconds)
        except (TypeError, ValueError):
            still = 0.0
        try:
            confidence_pct = round(float(confidence) * 100)
        except (TypeError, ValueError):
            confidence_pct = 0

        detail = f"，已持续约 {still:.1f} 秒" if still > 0 else ""
        confidence_text = f"，置信度约 {confidence_pct}%" if confidence_pct > 0 else ""
        return f"紧急提醒：{place}检测到有人疑似摔倒{detail}{confidence_text}。请尽快查看摄像头或联系家人确认安全。"

    def post_proactive_alert(self, text: str, payload: dict[str, Any]) -> None:
        body = {
            "reply": text,
            "speak": FALL_ALERT_SPEAK,
            "chime": True,
            "emotion": "concerned",
            "confidence": payload.get("confidence", 1.0),
            "source": payload.get("source") or "qt_rknn_pose",
            "async_tts": False,
        }
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            FALL_ALERT_PROACTIVE_URL,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=FALL_ALERT_PROACTIVE_TIMEOUT_SECONDS) as response:
                response.read(256)
            print("[remote_mqtt] fall proactive request sent")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            print(f"[remote_mqtt] fall proactive request failed: {exc}")

    def handle_remote_text(self, item: dict[str, Any]) -> None:
        text = item["text"]
        request_id = item["request_id"]
        self.publish_chat("user", text, request_id=request_id)

        try:
            if looks_like_status_query(text) and not looks_like_control_request(text):
                reply = self.state.summary_text()
                result = {
                    "reply": reply,
                    "emotion": "calm",
                    "confidence": 1.0,
                    "actions": [],
                }
                self.publish_json(
                    "home/ai/dialog/state",
                    {
                        "user": text,
                        "reply": reply,
                        "emotion": "calm",
                        "confidence": 1.0,
                        "actions": [],
                    },
                )
                self.publish_json("home/ai/emotion/state", {"emotion": "calm", "confidence": 1.0})
            else:
                result = handle_user_text(text)
                if looks_like_status_query(text):
                    result = dict(result)
                    result["reply"] = f"{str(result.get('reply', '')).strip()} {self.state.summary_text()}".strip()

            self.publish_chat(
                "assistant",
                str(result.get("reply", "")),
                request_id=request_id,
                extra={
                    "emotion": result.get("emotion", "calm"),
                    "confidence": result.get("confidence", 0),
                    "actions": result.get("actions", []),
                },
            )
            self.publish_snapshot()
        except Exception as exc:
            print(f"[remote_mqtt] handle text failed: {exc}")
            self.publish_chat(
                "assistant",
                f"远程请求处理失败：{exc}",
                request_id=request_id,
                extra={"error": True},
            )

    def worker_loop(self) -> None:
        last_snapshot = 0.0
        while self.running.is_set():
            try:
                item = self.queue.get(timeout=0.2)
            except queue.Empty:
                item = None

            if item is not None:
                self.handle_remote_text(item)

            now = time.time()
            if now - last_snapshot >= self.snapshot_interval:
                self.publish_snapshot()
                last_snapshot = now

    def run(self) -> None:
        self.client.connect(self.host, self.port, int(os.getenv("MQTT_CONNECT_TIMEOUT", "5")))
        self.client.loop_start()
        worker = threading.Thread(target=self.worker_loop, daemon=True)
        worker.start()
        print(
            f"[remote_mqtt] remote input={REMOTE_IN_TOPIC} chat={REMOTE_CHAT_TOPIC} snapshot={SNAPSHOT_TOPIC}"
        )

        def stop(signum, frame):
            self.running.clear()

        signal.signal(signal.SIGINT, stop)
        signal.signal(signal.SIGTERM, stop)
        while self.running.is_set():
            time.sleep(0.2)
        self.client.loop_stop()
        self.client.disconnect()


def main() -> None:
    RemoteBridge().run()


if __name__ == "__main__":
    main()
