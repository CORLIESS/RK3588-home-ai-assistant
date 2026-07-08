from __future__ import annotations

import sys
import os
from pathlib import Path

from services.asr_service import ASRService
from services.audio_recorder import AudioRecorder
from services.memory_service import MemoryService
from services.tts_service import TTSService


def _load_text_pipeline():
    try:
        from main import handle_user_text  # type: ignore
    except ImportError:
        return None
    return handle_user_text


def _extract_reply(result: object) -> str:
    if isinstance(result, dict):
        reply = result.get("reply")
        if isinstance(reply, str):
            return reply.strip()
    return ""


def main() -> None:
    recorder = AudioRecorder()
    asr = ASRService()
    tts = TTSService()
    memory = MemoryService()
    handle_user_text = _load_text_pipeline()
    wake_required = os.getenv("WAKE_WORD_REQUIRED", "0") in {"1", "true", "True"}

    if handle_user_text is None:
        print(
            "未找到 main.handle_user_text(text)。请先把现有 main.py 的单轮处理逻辑封装成该函数。",
            file=sys.stderr,
        )
        print("当前程序仍会完成录音和 ASR，并打印识别文本。")

    audio_path = Path("logs/asr_input_raw.wav")
    print("语音对话模式已启动。按回车开始录音，输入 q 后回车退出。")
    print(f"当前助手名字：{memory.assistant_name}；唤醒词：{', '.join(memory.wake_words)}")
    if wake_required:
        print("唤醒词过滤：已开启。没有唤醒词的语音会被忽略。")

    while True:
        command = input("> ").strip().lower()
        if command in {"q", "quit", "exit"}:
            break

        print("开始录音。")
        recorder.record(audio_path)
        print("识别中。")
        text = asr.transcribe(audio_path)
        if not text:
            print("没有识别到有效文本。")
            continue

        print(f"ASR: {text}")
        if wake_required:
            wake_word = memory.wake_word_in_text(text)
            if wake_word is None:
                print("未检测到唤醒词，忽略本次语音。")
                continue
            text = memory.strip_leading_wake_word(text) or text
            print(f"唤醒词：{wake_word}；指令：{text}")
        if handle_user_text is None:
            continue

        result = handle_user_text(text)
        reply = _extract_reply(result)
        if not reply:
            print("未从处理结果中读取到 reply，跳过语音播报。")
            continue

        print(f"TTS: {reply}")
        try:
            tts.speak(reply)
        except Exception as exc:
            print(f"TTS 播报失败，已跳过本次播放：{exc}", file=sys.stderr)


if __name__ == "__main__":
    main()
