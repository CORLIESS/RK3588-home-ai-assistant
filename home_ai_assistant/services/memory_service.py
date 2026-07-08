from __future__ import annotations

import json
import re
import time
from pathlib import Path
import os


DEFAULT_PROFILE = {
    "assistant_name": "小智",
    "wake_words": ["小智"],
    "user_name": "",
    "conversation_history": [],
}

FORBIDDEN_MEMORY_TERMS = {
    "什么",
    "什么名字",
    "啥名字",
    "名字",
    "请回答我",
    "回答我",
    "告诉我",
}


class MemoryService:
    def __init__(self, profile_path: str | Path = "memory/user_profile.json") -> None:
        self.profile_path = Path(profile_path)
        self.profile = self._load_profile()

    def _load_profile(self) -> dict:
        if not self.profile_path.exists():
            self.profile_path.parent.mkdir(parents=True, exist_ok=True)
            profile = dict(DEFAULT_PROFILE)
            self._write_profile(profile)
            return profile

        try:
            data = json.loads(self.profile_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = {}

        profile = dict(DEFAULT_PROFILE)
        profile.update(data if isinstance(data, dict) else {})
        assistant_name = self._clean_name(str(profile.get("assistant_name", "")))
        if self._is_forbidden_term(assistant_name):
            assistant_name = DEFAULT_PROFILE["assistant_name"]
        profile["assistant_name"] = assistant_name
        profile["wake_words"] = self._normalize_words(profile.get("wake_words", []))
        if not profile["wake_words"]:
            profile["wake_words"] = [profile["assistant_name"]]
        if not isinstance(profile.get("conversation_history"), list):
            profile["conversation_history"] = []
        self.profile = profile
        self.save()
        return profile

    def _write_profile(self, profile: dict) -> None:
        self.profile_path.write_text(
            json.dumps(profile, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def save(self) -> None:
        self.profile_path.parent.mkdir(parents=True, exist_ok=True)
        self._write_profile(self.profile)

    @property
    def assistant_name(self) -> str:
        return str(self.profile.get("assistant_name") or DEFAULT_PROFILE["assistant_name"])

    @property
    def wake_words(self) -> list[str]:
        return self._normalize_words(self.profile.get("wake_words", []))

    def set_assistant_name(self, name: str) -> None:
        name = self._clean_name(name)
        if not name or self._is_forbidden_term(name):
            return
        self.profile["assistant_name"] = name
        words = self.wake_words
        if name not in words:
            words.insert(0, name)
        self.profile["wake_words"] = words[:8]
        self.save()

    def add_wake_word(self, word: str) -> bool:
        word = self._clean_name(word)
        if not word or self._is_forbidden_term(word):
            return False
        words = self.wake_words
        if word in words:
            return False
        words.append(word)
        self.profile["wake_words"] = words[:8]
        self.save()
        return True

    def append_turn(self, user_text: str, result: dict) -> None:
        history = self.profile.setdefault("conversation_history", [])
        history.append(
            {
                "timestamp": int(time.time()),
                "user": user_text,
                "reply": str(result.get("reply", "")),
                "emotion": str(result.get("emotion", "calm")),
                "actions": result.get("actions", []),
            }
        )
        keep_turns = int(os.getenv("MEMORY_KEEP_TURNS", "12"))
        self.profile["conversation_history"] = history[-keep_turns:]
        self.save()

    def build_context_prompt(self, base_prompt: str) -> str:
        history_lines = []
        context_turns = int(os.getenv("MEMORY_CONTEXT_TURNS", "3"))
        for item in self.profile.get("conversation_history", [])[-context_turns:]:
            user = str(item.get("user", "")).strip()
            reply = str(item.get("reply", "")).strip()
            emotion = str(item.get("emotion", "")).strip()
            if user or reply:
                history_lines.append(f"用户：{user}；助手：{reply}；情绪：{emotion}")

        context = [
            "",
            "当前助手身份与记忆：",
            f"- 你的名字是：{self.assistant_name}",
            f"- 当前唤醒词：{', '.join(self.wake_words)}",
        ]
        if history_lines:
            context.append("- 最近对话记录：")
            context.extend(f"  {line}" for line in history_lines)

        context.extend(
            [
                "",
                "个性化规则：",
                "1. 当用户询问你的名字时，必须使用当前名字回答。",
                "2. 当用户表达疲惫、难过、焦虑时，结合最近对话给出更有陪伴感的回复。",
                "3. 不要在 reply 中重复完整历史记录，只自然延续上下文。",
            ]
        )
        return base_prompt.rstrip() + "\n" + "\n".join(context)

    def apply_user_settings(self, user_text: str) -> str | None:
        text = user_text.strip()
        compact_text = re.sub(r"\s+", "", text)

        if any(query in compact_text for query in ("你叫什么名字", "你叫啥", "你的名字是什么")):
            return f"我叫{self.assistant_name}，你可以用{self.primary_wake_word()}来叫醒我。"

        name_patterns = [
            r"(?:我想叫你|以后我喊你|以后就喊你|从今天开始你叫|你就叫)(?P<name>[\u4e00-\u9fa5A-Za-z0-9_]{2,12})",
            r"我给你起个名字(?:叫)?(?P<name>[\u4e00-\u9fa5A-Za-z0-9_]{2,12})",
            r"你的新名字是(?P<name>[\u4e00-\u9fa5A-Za-z0-9_]{2,12})",
            r"你的名字(?:叫|改成|设为)(?P<name>[\u4e00-\u9fa5A-Za-z0-9_]{2,12})",
            r"(?:你以后|以后你|给你|我给你)?(?:叫|取名叫|命名为)(?!你|什么名字|啥名字|什么)(?P<name>[\u4e00-\u9fa5A-Za-z0-9_]{2,12})",
        ]
        for pattern in name_patterns:
            match = re.search(pattern, text)
            if match:
                name = self._clean_name(match.group("name"))
                if name and not self._is_forbidden_term(name):
                    self.set_assistant_name(name)
                    return f"好的，我记住了，以后你可以叫我{name}。"

        wake_patterns = [
            r"(?:添加|增加|新增|设置)(?:一个)?唤醒词(?:为|叫)?(?P<word>[\u4e00-\u9fa5A-Za-z0-9_]{2,12})",
            r"把(?P<word>[\u4e00-\u9fa5A-Za-z0-9_]{2,12})也(?:作为|设为)?唤醒词",
        ]
        for pattern in wake_patterns:
            match = re.search(pattern, text)
            if match:
                word = self._clean_name(match.group("word"))
                if self._is_forbidden_term(word):
                    return "这个词不适合作为唤醒词，你可以换一个更明确的名字。"
                if self.add_wake_word(word):
                    return f"好的，我已经把{word}加入唤醒词。"
                return f"{word}已经是唤醒词了。"

        return None

    def primary_wake_word(self) -> str:
        words = self.wake_words
        if self.assistant_name in words:
            return self.assistant_name
        return words[0] if words else self.assistant_name

    def wake_word_in_text(self, text: str) -> str | None:
        compact_text = re.sub(r"\s+", "", text)
        for word in self.wake_words:
            if word and word in compact_text:
                return word
        return None

    def strip_wake_word(self, text: str) -> str:
        stripped = text
        for word in self.wake_words:
            stripped = stripped.replace(word, "")
        return stripped.strip(" ，,。.!！？?；;")

    def strip_leading_wake_word(self, text: str) -> str:
        stripped = text.strip()
        changed = True
        while changed:
            changed = False
            for word in sorted(self.wake_words, key=len, reverse=True):
                if stripped.startswith(word):
                    stripped = stripped[len(word):]
                    stripped = stripped.strip(" ，,。.!！？?；;")
                    changed = True
                    break
        for noisy_prefix in ("安今天", "安你", "安请", "安帮", "安把"):
            if stripped.startswith(noisy_prefix):
                stripped = stripped[1:]
                break
        return stripped.strip(" ，,。.!！？?；;")

    def clean_assistant_reply(self, reply: str) -> str:
        cleaned = reply.strip()
        cleaned = self._remove_generic_followup(cleaned)
        for name in sorted({self.assistant_name, *self.wake_words}, key=len, reverse=True):
            if not name:
                continue
            if cleaned.startswith(f"我是{name}") or cleaned.startswith(f"我叫{name}"):
                return cleaned
            if cleaned.startswith(name):
                rest = cleaned[len(name):].lstrip(" ，,。.!！？?；;")
                if rest:
                    return self._remove_generic_followup(rest)
        return cleaned

    def _remove_generic_followup(self, text: str) -> str:
        patterns = [
            r"[，,。；;！! ]*还有什么(?:我)?可以帮(?:你|您)(?:的)?吗[？?。!！]*$",
            r"[，,。；;！! ]*有什么(?:我)?可以帮(?:你|您)(?:的)?吗[？?。!！]*$",
            r"[，,。；;！! ]*还有什么需要(?:我)?帮忙的吗[？?。!！]*$",
            r"[，,。；;！! ]*还需要(?:我)?帮忙吗[？?。!！]*$",
            r"[，,。；;！! ]*我还能帮(?:你|您)什么吗[？?。!！]*$",
        ]
        cleaned = text.strip()
        changed = True
        while changed:
            changed = False
            for pattern in patterns:
                new_text = re.sub(pattern, "", cleaned).strip()
                if new_text != cleaned:
                    cleaned = new_text
                    changed = True
        return cleaned.strip(" ，,；;")

    def _normalize_words(self, words: object) -> list[str]:
        if not isinstance(words, list):
            return []
        normalized = []
        for word in words:
            cleaned = self._clean_name(str(word))
            if cleaned and not self._is_forbidden_term(cleaned) and cleaned not in normalized:
                normalized.append(cleaned)
        return normalized

    def _clean_name(self, value: str) -> str:
        value = re.sub(r"[\s，,。.!！？?；;：:]+", "", value.strip())
        value = re.sub(r"[吧呀啊啦了呢哦]+$", "", value)
        return value[:12]

    def _is_forbidden_term(self, value: str) -> bool:
        if not value:
            return True
        if value in FORBIDDEN_MEMORY_TERMS:
            return True
        return any(term in value for term in ("什么名字", "啥名字", "请回答", "回答我"))
