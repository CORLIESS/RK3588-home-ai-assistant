from __future__ import annotations

import re

from services.text_normalizer import ASRTextNormalizer


class CommandService:
    def __init__(self) -> None:
        self.normalizer = ASRTextNormalizer()
        self.switch_devices = [
            {
                "device": "curtain",
                "names": ("窗帘", "帘子"),
                "on_words": ("打开", "开启", "拉开", "开窗帘", "打开窗帘"),
                "off_words": ("关闭", "关掉", "拉上", "合上", "关窗帘", "关闭窗帘"),
            },
            {
                "device": "fan",
                "names": ("风扇", "电扇"),
                "on_words": ("打开", "开启", "开风扇", "吹风", "转起来"),
                "off_words": ("关闭", "关掉", "关风扇", "停掉", "停下来"),
            },
            {
                "device": "ambient_light",
                "names": ("氛围灯", "气氛灯", "灯带"),
                "on_words": ("打开", "开启", "开灯", "亮起来", "开一下"),
                "off_words": ("关闭", "关掉", "关灯", "熄灭", "关一下"),
            },
            {
                "device": "speaker",
                "names": ("音响", "音箱", "喇叭"),
                "on_words": ("打开", "开启", "开音响", "开音箱"),
                "off_words": ("关闭", "关掉", "关音响", "关音箱", "静音"),
            },
        ]

    def infer_actions(self, user_text: str, existing_actions: list) -> list:
        if existing_actions:
            return existing_actions

        segments = self.split_segments(user_text)
        actions = []

        for segment in segments:
            action = self._infer_one_action(segment)
            if action is not None:
                self._append_unique(actions, action)

        return actions

    def split_segments(self, user_text: str) -> list[str]:
        normalized = self.normalizer.normalize(user_text)
        text = re.sub(r"\s+", "", normalized)
        segments = [
            re.sub(r"\s+", "", item)
            for item in re.split(r"[，,。.!！？?；;、]|然后|再|同时|并且|还有|以及|另外", normalized)
            if item.strip()
        ]
        if text and not segments:
            segments.append(text)
        return segments

    def extract_non_control_text(self, user_text: str) -> str:
        kept: list[str] = []
        for segment in self.split_segments(user_text):
            action = self._infer_one_action(segment)
            if action is None:
                kept.append(segment)
        return "，".join(kept).strip(" ，,。.!！？?；;")

    def _infer_one_action(self, text: str) -> dict | None:
        if any(word in text for word in ("台灯", "桌灯", "小台灯", "书桌灯")):
            ambient_mode = self._parse_ambient_mode(text)
            if ambient_mode is not None:
                return {
                    "device": "ambient_light",
                    "action": "set_mode",
                    "value": ambient_mode,
                }

            if any(word in text for word in ("打开", "开启", "开灯", "开台灯", "亮起来", "开一下")):
                return {
                    "device": "ambient_light",
                    "action": "turn_on",
                    "value": True,
                }

            if any(word in text for word in ("关闭", "关掉", "关灯", "关台灯", "熄灭", "关一下")):
                return {
                    "device": "ambient_light",
                    "action": "turn_off",
                    "value": True,
                }

        for item in self.switch_devices:
            if any(name in text for name in item["names"]):
                if item["device"] == "ambient_light":
                    ambient_mode = self._parse_ambient_mode(text)
                    if ambient_mode is not None:
                        return {
                            "device": "ambient_light",
                            "action": "set_mode",
                            "value": ambient_mode,
                        }
                if any(word in text for word in item["on_words"]):
                    return {
                        "device": item["device"],
                        "action": "turn_on",
                        "value": True,
                    }
                if any(word in text for word in item["off_words"]):
                    return {
                        "device": item["device"],
                        "action": "turn_off",
                        "value": True,
                    }

        if "客厅" in text and "灯" in text:
            brightness = self._parse_brightness(text)
            if brightness is not None:
                return {
                    "device": "livingroom_light",
                    "action": "set_brightness",
                    "value": brightness,
                }

            if any(word in text for word in ("打开", "开启", "开灯", "亮起来", "开一下")):
                return {
                    "device": "livingroom_light",
                    "action": "turn_on",
                    "value": True,
                }

            if any(word in text for word in ("关闭", "关掉", "关灯", "熄灭", "关一下")):
                return {
                    "device": "livingroom_light",
                    "action": "turn_off",
                    "value": True,
                }

            color_temp = self._parse_color_temp(text)
            if color_temp is not None:
                return {
                    "device": "livingroom_light",
                    "action": "set_color_temp",
                    "value": color_temp,
                }

        if "灯" in text and not any(word in text for word in ("氛围灯", "气氛灯", "灯带")):
            brightness = self._parse_brightness(text)
            if brightness is not None:
                return {
                    "device": "livingroom_light",
                    "action": "set_brightness",
                    "value": brightness,
                }
            if any(word in text for word in ("打开", "开启", "开灯", "亮起来", "开一下")):
                return {
                    "device": "livingroom_light",
                    "action": "turn_on",
                    "value": True,
                }
            if any(word in text for word in ("关闭", "关掉", "关灯", "熄灭", "关一下")):
                return {
                    "device": "livingroom_light",
                    "action": "turn_off",
                    "value": True,
                }
            color_temp = self._parse_color_temp(text)
            if color_temp is not None:
                return {
                    "device": "livingroom_light",
                    "action": "set_color_temp",
                    "value": color_temp,
                }

        return None

    def _append_unique(self, actions: list, action: dict) -> None:
        key = (action.get("device"), action.get("action"), action.get("value"))
        for existing in actions:
            existing_key = (
                existing.get("device"),
                existing.get("action"),
                existing.get("value"),
            )
            if existing_key == key:
                return
        actions.append(action)

    def _parse_brightness(self, text: str) -> int | None:
        if not any(word in text for word in ("亮度", "调亮", "调暗", "亮到", "调到")):
            return None
        match = re.search(r"(\d{1,3})", text)
        if not match:
            return None
        value = int(match.group(1))
        if 1 <= value <= 100:
            return value
        return None

    def _parse_color_temp(self, text: str) -> str | None:
        if any(word in text for word in ("暖色", "暖光", "调暖")):
            return "warm"
        if any(word in text for word in ("冷色", "冷光", "调冷")):
            return "cool"
        if any(word in text for word in ("中性", "自然光")):
            return "neutral"
        return None

    def _parse_ambient_mode(self, text: str) -> str | None:
        if any(word in text for word in ("安静模式", "安静", "静音模式", "柔和", "舒缓")):
            return "quiet"
        if any(word in text for word in ("动感模式", "动感", "律动", "音乐模式", "节奏")):
            return "dynamic"
        if any(word in text for word in ("酷炫模式", "酷炫", "炫彩", "彩虹", "闪烁")):
            return "cool"
        return None
