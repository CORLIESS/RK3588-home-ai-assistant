from __future__ import annotations

import re


_CN_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "俩": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


class TodoService:
    """Rule-based todo parser for voice commands.

    The assistant uses this before the LLM so todo commands are deterministic and
    device words inside todo content, e.g. "7点打开窗帘", are not executed now.
    """

    _time_colon_re = re.compile(
        r"(?P<period>凌晨|清晨|早上|上午|中午|下午|傍晚|晚上|今晚)?\s*"
        r"(?P<hour>\d{1,2})[:：](?P<minute>\d{1,2})"
    )
    _time_point_re = re.compile(
        r"(?P<period>凌晨|清晨|早上|上午|中午|下午|傍晚|晚上|今晚)?\s*"
        r"(?P<hour>\d{1,2}|[零〇一二两俩三四五六七八九十]{1,4})\s*[点时]"
        r"(?P<minute>半|一刻|三刻|\d{1,2}|[零〇一二两俩三四五六七八九十]{1,4})?"
        r"\s*分?"
    )

    def try_handle(self, text: str) -> dict | None:
        raw = self._clean(text)
        if not raw:
            return None

        update = self._parse_update(raw)
        if update:
            return self._result(update)

        delete = self._parse_delete(raw)
        if delete:
            return self._result(delete)

        create = self._parse_create(raw)
        if create:
            return self._result(create)

        return None

    def _result(self, action: dict) -> dict:
        op = action.get("operation")
        if op == "create":
            reply = self._scheduled_action_reply(action["time"], action["content"])
            if not reply:
                reply = f"我已经帮你添加待办：{action['time']}，{action['content']}。"
        elif op == "delete":
            target = action.get("target_content") or "这个待办"
            if action.get("target_time"):
                target = f"{action['target_time']}的{target}"
            reply = f"我会帮你删除{target}。"
        elif op == "update":
            reply = self._scheduled_action_reply(action["time"], action["content"])
            if reply:
                reply = reply
            else:
                reply = f"我会把待办改为：{action['time']}，{action['content']}。"
        else:
            reply = "待办事项已经处理。"

        return {
            "reply": reply,
            "emotion": "calm",
            "confidence": 1.0,
            "need_confirm": False,
            "actions": [],
            "todo_actions": [action],
        }

    def _parse_create(self, text: str) -> dict | None:
        if not self._looks_like_todo(text):
            return None
        found = self._find_time(text)
        if not found:
            return None

        time_text, start, end = found
        after = self._strip_content(text[end:])
        before = self._strip_content(text[:start])
        content = after or before
        content = self._remove_create_words(content)
        if not content:
            return None
        return {"operation": "create", "time": time_text, "content": content}

    def _parse_delete(self, text: str) -> dict | None:
        if not any(word in text for word in ("删除", "删掉", "取消", "去掉", "移除")):
            return None
        if not any(word in text for word in ("待办", "事项", "提醒")) and not self._find_time(text):
            return None

        found = self._find_time(text)
        target_time = found[0] if found else ""
        rest = text
        if found:
            rest = text[: found[1]] + text[found[2] :]
        target_content = self._strip_content(
            re.sub(r"(帮我|给我|把|将|删除|删掉|取消|去掉|移除|这个|那个|的?(待办事项|待办|事项|提醒))", "", rest)
        )
        return {
            "operation": "delete",
            "target_time": target_time,
            "target_content": target_content,
        }

    def _parse_update(self, text: str) -> dict | None:
        split = re.search(r"(改成|改为|改到|调整到|换成|换到|修改为|修改成)", text)
        if not split:
            return None
        if not any(word in text for word in ("待办", "事项", "提醒", "把", "将")):
            return None

        left = text[: split.start()]
        right = text[split.end() :]
        new_time_found = self._find_time(right)
        old_time_found = self._find_time(left)

        new_time = new_time_found[0] if new_time_found else ""
        old_time = old_time_found[0] if old_time_found else ""
        new_content = right
        old_content = left
        if new_time_found:
            new_content = right[: new_time_found[1]] + right[new_time_found[2] :]
        if old_time_found:
            old_content = left[: old_time_found[1]] + left[old_time_found[2] :]

        target_content = self._strip_content(
            re.sub(r"(帮我|给我|把|将|这个|那个|的?(待办事项|待办|事项|提醒))", "", old_content)
        )
        content = self._strip_content(
            re.sub(r"(帮我|给我|设置|提醒我|我要|我需要|需要|的?(待办事项|待办|事项|提醒))", "", new_content)
        )

        # If the user only changes time, keep the target content.
        if not content:
            content = target_content
        # If the user only changes content, keep the old time.
        if not new_time:
            new_time = old_time

        if not new_time or not content:
            return None

        return {
            "operation": "update",
            "target_time": old_time,
            "target_content": target_content,
            "time": new_time,
            "content": content,
        }

    def _looks_like_todo(self, text: str) -> bool:
        if self._find_time(text) and self._looks_like_scheduled_action(text):
            return True
        return any(
            word in text
            for word in (
                "待办",
                "提醒",
                "记一下",
                "记个",
                "设置",
                "安排",
                "到点",
                "叫我",
            )
        )

    def _looks_like_scheduled_action(self, text: str) -> bool:
        has_action = any(
            word in text
            for word in (
                "打开",
                "开启",
                "关闭",
                "关掉",
                "拉开",
                "拉上",
                "合上",
                "设置",
                "调到",
                "调成",
                "安静",
                "动感",
                "酷炫",
                "炫彩",
            )
        )
        has_device = any(
            word in text
            for word in (
                "窗帘",
                "灯",
                "台灯",
                "氛围灯",
                "气氛灯",
                "灯带",
                "风扇",
                "音响",
                "音箱",
            )
        )
        return has_action and has_device

    def _scheduled_action_reply(self, time_text: str, content: str) -> str:
        action_text = self._human_device_action(content)
        if not action_text:
            return ""
        return f"我会在{time_text}{action_text}。"

    def _human_device_action(self, content: str) -> str:
        text = self._clean(content)
        if not any(word in text for word in ("窗帘", "灯", "台灯", "客厅灯", "照明", "氛围灯", "气氛灯", "灯带", "风扇", "音响", "音箱")):
            return ""

        brightness = self._extract_brightness(text)
        if brightness is not None and any(word in text for word in ("灯", "台灯", "客厅灯", "照明")):
            return f"把客厅灯亮度调到{brightness}"

        if any(word in text for word in ("安静", "静音")) and any(word in text for word in ("氛围灯", "气氛灯", "灯带")):
            return "把氛围灯切换到安静模式"
        if "动感" in text and any(word in text for word in ("氛围灯", "气氛灯", "灯带")):
            return "把氛围灯切换到动感模式"
        if any(word in text for word in ("酷炫", "炫彩", "彩色")) and any(word in text for word in ("氛围灯", "气氛灯", "灯带")):
            return "把氛围灯切换到酷炫模式"

        close_action = any(word in text for word in ("关闭", "关掉", "关上", "拉上", "合上"))
        open_action = any(word in text for word in ("打开", "开启", "开", "拉开"))
        if not open_action and not close_action:
            return ""

        if "窗帘" in text:
            return "关闭窗帘" if close_action else "打开窗帘"
        if any(word in text for word in ("氛围灯", "气氛灯", "灯带")):
            return "关闭氛围灯" if close_action else "打开氛围灯"
        if "风扇" in text:
            return "关闭风扇" if close_action else "打开风扇"
        if any(word in text for word in ("音响", "音箱")):
            return "关闭音响" if close_action else "打开音响"
        if any(word in text for word in ("客厅灯", "台灯", "照明", "灯")):
            return "关闭客厅灯" if close_action else "打开客厅灯"
        return ""

    def _extract_brightness(self, text: str) -> int | None:
        patterns = (
            r"亮度(?:调到|调成|设置为|设置成|设成)?(\d{1,3})",
            r"(\d{1,3})(?:%|％)?(?:的)?亮度",
            r"(?:调到|调成|设置为|设置成|设成)(\d{1,3})",
        )
        for pattern in patterns:
            match = re.search(pattern, text)
            if not match:
                continue
            value = int(match.group(1))
            return max(0, min(value, 100))
        return None

    def _find_time(self, text: str) -> tuple[str, int, int] | None:
        matches: list[tuple[int, int, str]] = []
        for pattern in (self._time_colon_re, self._time_point_re):
            for match in pattern.finditer(text):
                hour = self._parse_number(match.group("hour"))
                minute_raw = match.groupdict().get("minute") or "0"
                minute = self._parse_minute(minute_raw)
                if hour is None or minute is None:
                    continue
                hour = self._apply_period(hour, match.groupdict().get("period") or "")
                if 0 <= hour <= 23 and 0 <= minute <= 59:
                    matches.append((match.start(), match.end(), f"{hour:02d}:{minute:02d}"))
        if not matches:
            return None
        start, end, time_text = sorted(matches, key=lambda item: item[0])[0]
        return time_text, start, end

    def _parse_minute(self, raw: str) -> int | None:
        raw = (raw or "").strip()
        if not raw:
            return 0
        if raw == "半":
            return 30
        if raw == "一刻":
            return 15
        if raw == "三刻":
            return 45
        return self._parse_number(raw.rstrip("分"))

    def _parse_number(self, raw: str) -> int | None:
        raw = (raw or "").strip()
        if not raw:
            return None
        if raw.isdigit():
            return int(raw)
        if raw in _CN_DIGITS:
            return _CN_DIGITS[raw]
        if "十" in raw:
            left, _, right = raw.partition("十")
            tens = self._parse_number(left) if left else 1
            ones = self._parse_number(right) if right else 0
            if tens is None or ones is None:
                return None
            return tens * 10 + ones
        value = 0
        for char in raw:
            if char not in _CN_DIGITS:
                return None
            value = value * 10 + _CN_DIGITS[char]
        return value

    def _apply_period(self, hour: int, period: str) -> int:
        if period in {"下午", "傍晚", "晚上", "今晚"} and 1 <= hour < 12:
            return hour + 12
        if period == "中午" and 1 <= hour <= 10:
            return hour + 12
        if period == "凌晨" and hour == 12:
            return 0
        return hour

    def _clean(self, text: str) -> str:
        return re.sub(r"\s+", "", text.strip().replace("，", ",").replace("。", ""))

    def _strip_content(self, text: str) -> str:
        text = text.strip(" ,，。；;：:的")
        text = re.sub(r"^(然后|到时候|的时候|我|请|帮我|给我|提醒我|叫我|我要|我需要|需要|要|去)", "", text)
        text = re.sub(r"(这个|那个|一条|一个)?的?(待办事项|待办|事项|提醒)$", "", text)
        return text.strip(" ,，。；;：:的")

    def _remove_create_words(self, text: str) -> str:
        text = re.sub(
            r"(帮我|给我|设置|创建|添加|新增|安排|记一下|记个|一个|一条|待办事项|待办|事项|提醒|提醒我|叫我|我要|我需要|需要|到点)",
            "",
            text,
        )
        return self._strip_content(text)
