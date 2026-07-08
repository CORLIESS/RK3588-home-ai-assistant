from __future__ import annotations

import re
import unicodedata


CHAR_MAP = str.maketrans(
    {
        "開": "开",
        "關": "关",
        "閉": "闭",
        "燈": "灯",
        "廳": "厅",
        "調": "调",
        "聲": "声",
        "麼": "么",
        "嗎": "吗",
        "號": "号",
        "個": "个",
        "這": "这",
        "裡": "里",
        "裏": "里",
        "點": "点",
        "讓": "让",
        "幫": "帮",
        "會": "会",
        "體": "体",
        "後": "后",
        "將": "将",
        "為": "为",
        "與": "与",
        "語": "语",
        "請": "请",
        "謝": "谢",
        "聽": "听",
        "喚": "唤",
        "詞": "词",
        "識": "识",
        "別": "别",
    }
)


PHRASE_REPLACEMENTS = [
    ("客廳", "客厅"),
    ("客庭", "客厅"),
    ("客斤", "客厅"),
    ("客听", "客厅"),
    ("客厅的登", "客厅的灯"),
    ("客厅登", "客厅灯"),
    ("客厅等", "客厅灯"),
    ("客厅燈", "客厅灯"),
    ("开登", "开灯"),
    ("關燈", "关灯"),
    ("关登", "关灯"),
    ("管登", "关灯"),
    ("灯光打开", "灯打开"),
    ("灯光关掉", "灯关掉"),
    ("小字", "小智"),
    ("小制", "小智"),
    ("小志", "小智"),
    ("小知", "小智"),
    ("小置", "小智"),
    ("小至", "小智"),
    ("小暖暖", "小暖"),
    ("管佳", "管家"),
    ("官家", "管家"),
    ("莞家", "管家"),
]


class ASRTextNormalizer:
    def normalize(self, text: str) -> str:
        normalized = unicodedata.normalize("NFKC", text or "")
        normalized = normalized.translate(CHAR_MAP)
        normalized = self._remove_asr_noise(normalized)
        normalized = re.sub(r"\s+", " ", normalized).strip()

        compact = normalized.replace(" ", "")
        for old, new in PHRASE_REPLACEMENTS:
            compact = compact.replace(old, new)
        compact = self._normalize_numbers(compact)
        compact = self._normalize_light_command(compact)

        return compact

    def _remove_asr_noise(self, text: str) -> str:
        text = re.sub(r"\(字幕[:：]?.*?\)", "", text)
        text = re.sub(r"\[.*?\]", "", text)
        return text

    def _normalize_numbers(self, text: str) -> str:
        digit_words = {
            "一": "1",
            "二": "2",
            "两": "2",
            "三": "3",
            "四": "4",
            "五": "5",
            "六": "6",
            "七": "7",
            "八": "8",
            "九": "9",
            "十": "10",
        }
        for word, digit in digit_words.items():
            text = re.sub(rf"调(?:亮|到){word}(?=$|[度%])", lambda m, d=digit: m.group(0).replace(word, d), text)
        return text

    def _normalize_light_command(self, text: str) -> str:
        if "客厅" not in text:
            return text
        text = text.replace("客厅的灯", "客厅灯")
        text = text.replace("客厅里灯", "客厅灯")
        text = text.replace("客厅里面灯", "客厅灯")
        return text
