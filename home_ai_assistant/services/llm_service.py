import json
import os
import requests


ALLOWED_EMOTIONS = {"calm", "happy", "sad", "angry", "anxious", "tired", "danger"}


class LLMService:
    def __init__(self, base_url=None, model=None):
        base_url = base_url or os.getenv("LLM_BASE_URL", "http://127.0.0.1:8080")
        model = model or os.getenv("LLM_MODEL", "qwen2.5")
        self.base_url = base_url.rstrip("/")
        self.model = model

    def chat_raw(self, user_text, system_prompt=None, max_tokens=None, temperature=None):
        max_tokens = int(max_tokens or os.getenv("LLM_MAX_TOKENS", "80"))
        temperature = float(
            temperature if temperature is not None else os.getenv("LLM_TEMPERATURE", "0.4")
        )
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_text})

        resp = requests.post(
            f"{self.base_url}/v1/chat/completions",
            json={
                "model": self.model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
            },
            timeout=120,
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"].strip()

    def chat(self, user_text, system_prompt=None):
        try:
            raw = self.chat_raw(user_text, system_prompt=system_prompt)
        except requests.RequestException as exc:
            fallback_reply = os.getenv(
                "LLM_FALLBACK_REPLY",
                "\u6211\u8fd9\u8fb9\u672c\u5730\u5927\u6a21\u578b\u6682\u65f6\u6ca1\u8fde\u4e0a\uff0c\u4f46\u6211\u5df2\u7ecf\u542c\u5230\u4e86\u3002",
            )
            print(f"[LLM] request failed base_url={self.base_url} model={self.model}: {exc}", flush=True)
            return {
                "reply": fallback_reply,
                "emotion": "calm",
                "confidence": 0.0,
                "need_confirm": False,
                "actions": [],
            }
        return self._parse_response(raw)

    def _parse_response(self, raw):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return {
                "reply": raw,
                "emotion": "calm",
                "confidence": 0.0,
                "need_confirm": False,
                "actions": [],
            }

        if not isinstance(data, dict):
            return {
                "reply": str(data),
                "emotion": "calm",
                "confidence": 0.0,
                "need_confirm": False,
                "actions": [],
            }

        emotion = data.get("emotion", "calm")
        if emotion not in ALLOWED_EMOTIONS:
            emotion = "calm"

        confidence = data.get("confidence", 0.0)
        try:
            confidence = float(confidence)
        except (TypeError, ValueError):
            confidence = 0.0
        confidence = max(0.0, min(1.0, confidence))

        actions = data.get("actions", [])
        if not isinstance(actions, list):
            actions = []

        return {
            "reply": str(data.get("reply", "")),
            "emotion": emotion,
            "confidence": confidence,
            "need_confirm": bool(data.get("need_confirm", False)),
            "actions": actions,
        }
