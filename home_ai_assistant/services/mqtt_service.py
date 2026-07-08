import json
import os
import time
from datetime import datetime

import paho.mqtt.client as mqtt


class MQTTService:
    def __init__(self, host=None, port=None, connect_timeout=None):
        self.host = host or os.getenv("MQTT_HOST", "47.106.204.187")
        self.port = int(port or os.getenv("MQTT_PORT", "1883"))
        self.connect_timeout = int(connect_timeout or os.getenv("MQTT_CONNECT_TIMEOUT", "5"))
        self.publish_qos = int(os.getenv("MQTT_QOS", "1"))
        self.retain = os.getenv("MQTT_RETAIN", "0") in {"1", "true", "True"}
        self.connected = False

        self.client = mqtt.Client()
        username = os.getenv("MQTT_USER")
        password = os.getenv("MQTT_PASSWORD")
        if username:
            self.client.username_pw_set(username, password)

        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.connect(self.host, self.port, self.connect_timeout)
        self.client.loop_start()
        self._wait_connected()

    def _on_connect(self, client, userdata, flags, rc):
        self.connected = rc == 0
        if self.connected:
            print(f"MQTT：已连接 {self.host}:{self.port}")
        else:
            print(f"MQTT：连接失败 rc={rc}")

    def _on_disconnect(self, client, userdata, rc):
        self.connected = False
        print(f"MQTT：连接断开 rc={rc}")

    def _wait_connected(self):
        deadline = time.time() + self.connect_timeout
        while time.time() < deadline:
            if self.connected:
                return
            time.sleep(0.1)
        raise TimeoutError(f"MQTT 连接超时：{self.host}:{self.port}")

    def publish_json(self, topic, payload):
        info = self.client.publish(
            topic,
            json.dumps(payload, ensure_ascii=False),
            qos=self.publish_qos,
            retain=self.retain,
        )
        if self.publish_qos > 0:
            info.wait_for_publish(timeout=3)

        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError(f"MQTT 发布失败 topic={topic} rc={info.rc}")

        return info

    def publish_dialog_state(self, user_text, result):
        self.publish_json("home/ai/dialog/state", {
            "user": user_text,
            "reply": result["reply"],
            "emotion": result["emotion"],
            "confidence": result["confidence"],
            "actions": result["actions"],
        })

    def publish_emotion_state(self, result):
        self.publish_json("home/ai/emotion/state", {
            "emotion": result["emotion"],
            "confidence": result["confidence"],
        })

    def publish_device_action(self, action):
        payload = {
            "device": action["device"],
            "cmd": action["action"],
            "value": action["value"],
            "source": os.getenv("MQTT_SOURCE", "voice_assistant"),
            "ts": datetime.now().isoformat(timespec="seconds"),
        }
        self.publish_json(action["topic"], payload)

    def publish_person_state(self, payload):
        self.publish_json("home/vision/person/state", payload)

    def publish_pose_state(self, payload):
        self.publish_json("home/vision/pose/state", payload)

    def publish_vision_emotion_state(self, payload):
        self.publish_json("home/vision/emotion/state", payload)

    def publish_vision_alert(self, payload):
        self.publish_json("home/ai/alert/state", payload)
