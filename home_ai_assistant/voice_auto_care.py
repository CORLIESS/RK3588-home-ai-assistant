from __future__ import annotations

import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from services.asr_service import ASRService
from services.audio_recorder import AudioRecorder
from services.memory_service import MemoryService
from services.tts_service import TTSService
from services.wake_word_service import WakeWordService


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
            return reply.strip(" \t\r\n：:，,")
    return ""


def _env_bool(name: str, default: str = "0") -> bool:
    return os.getenv(name, default) in {"1", "true", "True", "yes", "YES"}


def _speak(tts: TTSService, text: str) -> None:
    if not text:
        return
    print(f"TTS: {text}")
    try:
        tts.speak(text)
    except Exception as exc:
        print(f"TTS 播报失败，已跳过本次播放：{exc}", file=sys.stderr)


def _safe_cache_name(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fa5_-]+", "_", text).strip("_")[:40] or "tts"


def _speak_cached(tts: TTSService, text: str, cache_key: str = "wake_ack") -> None:
    if not text:
        return
    cache_enabled = _env_bool("WAKE_ACK_CACHE_ENABLED", "1")
    if not cache_enabled:
        _speak(tts, text)
        return
    cache_dir = Path(os.getenv("TTS_CACHE_DIR", "logs/tts_cache"))
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / f"{cache_key}_{_safe_cache_name(text)}{tts.config.output_suffix}"
    try:
        if cache_path.exists() and cache_path.stat().st_size > 0:
            print(f"TTS(cache): {text}")
            play_start = time.perf_counter()
            tts.play(cache_path)
            print(f"[TIMING] wake_ack_cached_play_ms={(time.perf_counter() - play_start) * 1000:.0f}")
            return
        print(f"TTS(cache miss): {text}")
        synth_start = time.perf_counter()
        tts._synthesize_to_file(text, cache_path)
        print(f"[TIMING] wake_ack_cache_synth_ms={(time.perf_counter() - synth_start) * 1000:.0f}")
        if not (tts.config.backend.lower() == "command" and tts.config.command_plays_audio):
            tts.play(cache_path)
    except Exception as exc:
        print(f"TTS 缓存播报失败，改用普通播报：{exc}", file=sys.stderr)
        _speak(tts, text)


def _proactive_prompt(memory: MemoryService) -> str:
    now = datetime.now()
    hour = now.hour
    wake_word = memory.primary_wake_word()
    if 6 <= hour < 11:
        return f"主动关怀：现在是早上。请用{memory.assistant_name}的身份，主动向用户问候，并提醒用户可以叫{wake_word}来找你。"
    if 11 <= hour < 14:
        return f"主动关怀：现在接近午间。请用{memory.assistant_name}的身份，简短关心用户是否需要休息或喝水。"
    if 18 <= hour < 23:
        return f"主动关怀：现在是晚上。请用{memory.assistant_name}的身份，温和询问用户今天是否辛苦，是否需要你帮忙。"
    return f"主动关怀：请用{memory.assistant_name}的身份，简短告诉用户你在后台待命，有需要可以叫{wake_word}。"


def _handle_text(handle_user_text, tts: TTSService, text: str) -> str:
    if handle_user_text is None:
        print("未找到 main.handle_user_text(text)，只打印识别文本。")
        return ""

    try:
        result = handle_user_text(text)
    except Exception as exc:
        print(f"文本处理失败，已跳过本轮：{exc}", file=sys.stderr)
        return ""
    reply = _extract_reply(result)
    if reply:
        _speak(tts, reply)
        return reply
    else:
        print("未从处理结果中读取到 reply，跳过语音播报。")
        return ""


def _reply_wants_next_turn(reply: str) -> bool:
    if not _env_bool("CONTINUOUS_REPLY_DRIVEN", "1"):
        return True

    text = reply.strip()
    if not text:
        return False
    if os.getenv("CONTINUOUS_MODE", "ask_only").strip().lower() == "single":
        return False

    negative_patterns = os.getenv(
        "CONTINUOUS_STOP_PATTERNS",
        "不用了|没事了|再见|退出|结束|先这样|不需要",
    ).split("|")
    generic_followup_patterns = os.getenv(
        "CONTINUOUS_GENERIC_FOLLOWUP_PATTERNS",
        "有什么我可以帮|有什么可以帮|还有什么|还需要我帮|我还能帮",
    ).split("|")
    real_question_patterns = os.getenv(
        "CONTINUOUS_REAL_QUESTION_PATTERNS",
        "要设置为|要调到|你想|你要|是否确认|确认|哪一个|哪个|几点|多少|需要打开|需要关闭|要不要",
    ).split("|")

    if any(pattern and pattern in text for pattern in negative_patterns):
        return False
    if any(pattern and pattern in text for pattern in generic_followup_patterns):
        return False
    if "？" not in text and "?" not in text:
        return False
    return any(pattern and pattern in text for pattern in real_question_patterns)


def _user_wants_stop(text: str) -> bool:
    compact = re.sub(r"\s+", "", text)
    stop_patterns = os.getenv(
        "CONTINUOUS_USER_STOP_PATTERNS",
        "退下|先退下|不用了|没事了|没问题了|再见|退出|结束|先这样|不需要|你先忙|我先忙|我还有事|我还有事情",
    ).split("|")
    return any(pattern and pattern in compact for pattern in stop_patterns if pattern)


def _record_and_handle_command(
    recorder: AudioRecorder,
    asr: ASRService,
    tts: TTSService,
    memory: MemoryService,
    handle_user_text,
    command_path: Path,
    command_seconds: int,
) -> bool:
    turn_start = time.perf_counter()
    print("开始录制指令。")
    auto_stop = _env_bool("COMMAND_AUTO_STOP", "1")
    if auto_stop:
        if _env_bool("ASR_STREAM_WHILE_RECORDING", "1"):
            try:
                print("正在准备录音和ASR连接。")
                asr_start = time.perf_counter()
                command_text = asr.transcribe_while_recording(
                    recorder,
                    command_path,
                    max_seconds=command_seconds,
                )
                print(f"[TIMING] asr_stream_total_ms={(time.perf_counter() - asr_start) * 1000:.0f}")
            except Exception as exc:
                print(f"流式ASR失败，回退到录完再识别：{exc}", file=sys.stderr)
                record_start = time.perf_counter()
                recorded = recorder.record_until_silence(command_path, max_seconds=command_seconds)
                print(f"[TIMING] record_ms={(time.perf_counter() - record_start) * 1000:.0f}")
                if recorded is None:
                    print("未检测到有效人声。")
                    return False
                print("识别指令中。")
                asr_start = time.perf_counter()
                command_text = asr.transcribe(command_path)
                print(f"[TIMING] asr_total_ms={(time.perf_counter() - asr_start) * 1000:.0f}")
        else:
            record_start = time.perf_counter()
            recorded = recorder.record_until_silence(command_path, max_seconds=command_seconds)
            print(f"[TIMING] record_ms={(time.perf_counter() - record_start) * 1000:.0f}")
            if recorded is None:
                print("未检测到有效人声。")
                return False
            print("识别指令中。")
            asr_start = time.perf_counter()
            command_text = asr.transcribe(command_path)
            print(f"[TIMING] asr_total_ms={(time.perf_counter() - asr_start) * 1000:.0f}")
    else:
        record_start = time.perf_counter()
        recorder.record(command_path, seconds=command_seconds)
        print(f"[TIMING] record_ms={(time.perf_counter() - record_start) * 1000:.0f}")
        print("识别指令中。")
        asr_start = time.perf_counter()
        command_text = asr.transcribe(command_path)
        print(f"[TIMING] asr_total_ms={(time.perf_counter() - asr_start) * 1000:.0f}")
    if command_text:
        command_text = memory.strip_leading_wake_word(command_text) or command_text
        print(f"指令ASR: {command_text}")
        if _user_wants_stop(command_text):
            _speak(tts, os.getenv("CONTINUOUS_STOP_REPLY", "好的，我先退下。"))
            return False
        handle_start = time.perf_counter()
        reply = _handle_text(handle_user_text, tts, command_text)
        print(f"[TIMING] handle_and_reply_ms={(time.perf_counter() - handle_start) * 1000:.0f}")
        print(f"[TIMING] dialog_turn_total_ms={(time.perf_counter() - turn_start) * 1000:.0f}")
        return _reply_wants_next_turn(reply)

    print("没有识别到有效指令。")
    print(f"[TIMING] dialog_turn_total_ms={(time.perf_counter() - turn_start) * 1000:.0f}")
    return False


def _run_dialog_session(
    recorder: AudioRecorder,
    asr: ASRService,
    tts: TTSService,
    memory: MemoryService,
    handle_user_text,
    command_path: Path,
    command_seconds: int,
) -> None:
    wake_ack = os.getenv("WAKE_ACK_TEXT", "").strip()
    wake_start = time.perf_counter()
    _speak_cached(tts, wake_ack, "wake_ack")
    print(f"[TIMING] wake_ack_total_ms={(time.perf_counter() - wake_start) * 1000:.0f}")
    cooldown = float(os.getenv("WAKE_COOLDOWN_SECONDS", "0.2"))
    if cooldown > 0:
        time.sleep(cooldown)

    max_turns = int(os.getenv("CONTINUOUS_MAX_TURNS", "3"))
    continuous_enabled = _env_bool("CONTINUOUS_DIALOG_ENABLED", "1")
    followup_prompt = os.getenv("CONTINUOUS_PROMPT_TEXT", "").strip()
    followup_seconds = int(os.getenv("CONTINUOUS_RECORD_SECONDS", str(command_seconds)))

    for turn in range(max(1, max_turns)):
        seconds = command_seconds if turn == 0 else followup_seconds
        wants_next = _record_and_handle_command(
            recorder,
            asr,
            tts,
            memory,
            handle_user_text,
            command_path,
            seconds,
        )
        if not continuous_enabled or not wants_next or turn >= max_turns - 1:
            break
        if followup_prompt:
            _speak(tts, followup_prompt)
            cooldown = float(os.getenv("WAKE_COOLDOWN_SECONDS", "0.2"))
            if cooldown > 0:
                time.sleep(cooldown)


def main() -> None:
    recorder = AudioRecorder()
    asr = ASRService()
    tts = TTSService()
    memory = MemoryService()
    handle_user_text = _load_text_pipeline()

    listen_seconds = int(os.getenv("WAKE_LISTEN_SECONDS", "3"))
    command_seconds = int(os.getenv("COMMAND_RECORD_SECONDS", os.getenv("ASR_RECORD_SECONDS", "8")))
    cooldown_seconds = float(os.getenv("WAKE_COOLDOWN_SECONDS", "0.2"))
    wake_backend = os.getenv("WAKE_BACKEND", "sherpa_kws").strip().lower()
    kws_check_seconds = float(os.getenv("KWS_CHECK_SECONDS", "5"))
    proactive_enabled = _env_bool("PROACTIVE_ENABLED", "1")
    proactive_interval = int(os.getenv("PROACTIVE_INTERVAL_SECONDS", "1800"))
    proactive_after_idle = int(os.getenv("PROACTIVE_IDLE_SECONDS", "300"))

    listen_path = Path("logs/wake_listen_raw.wav")
    command_path = Path("logs/asr_input_raw.wav")
    last_interaction_at = time.time()
    last_proactive_at = time.time()

    print("后台唤醒 + 主动关怀模式已启动。按 Ctrl+C 退出。")
    print(f"当前助手名字：{memory.assistant_name}；唤醒词：{', '.join(memory.wake_words)}")
    print(f"唤醒提示：{os.getenv('WAKE_ACK_TEXT', '') or '关闭'}")
    if os.getenv("WAKE_ACK_TEXT", "").strip():
        print("提示：唤醒提示播放期间不会录制指令，若用户抢话会丢前半句；追求速度建议设置 WAKE_ACK_TEXT=\"\"。")
    print(f"唤醒后指令录音：{command_seconds}s。")
    if wake_backend in {"sherpa", "sherpa_kws", "kws"}:
        print("唤醒监听：sherpa-onnx 本地关键词检测。")
    else:
        print(f"唤醒监听：云 ASR 轮询，每次录音 {listen_seconds}s。")
    if proactive_enabled:
        print(f"主动关怀：已开启；空闲 {proactive_after_idle}s 后，每 {proactive_interval}s 最多触发一次。")
    else:
        print("主动关怀：已关闭。")

    try:
        if wake_backend in {"sherpa", "sherpa_kws", "kws"}:
            wake_service = WakeWordService(memory.wake_words)
            while True:
                try:
                    keyword = wake_service.wait_for_wake(timeout_seconds=kws_check_seconds)
                except Exception as exc:
                    print(f"本地唤醒监听失败：{exc}", file=sys.stderr)
                    time.sleep(2)
                    continue

                now = time.time()
                if not keyword:
                    if proactive_enabled:
                        idle_for = now - last_interaction_at
                        since_last = now - last_proactive_at
                        if idle_for >= proactive_after_idle and since_last >= proactive_interval:
                            print("触发主动关怀。")
                            _handle_text(handle_user_text, tts, _proactive_prompt(memory))
                            last_proactive_at = time.time()
                            last_interaction_at = time.time()
                    continue

                print(f"唤醒词：{keyword}")
                last_interaction_at = now
                _run_dialog_session(
                    recorder,
                    asr,
                    tts,
                    memory,
                    handle_user_text,
                    command_path,
                    command_seconds,
                )
                last_interaction_at = time.time()

                if proactive_enabled:
                    last_proactive_at = time.time()

        # Fallback path: use full ASR to detect wake words. It is expensive and
        # should only be used when local KWS is unavailable.
        while True:
            try:
                recorder.record(listen_path, seconds=listen_seconds)
                text = asr.transcribe(listen_path)
            except Exception as exc:
                print(f"唤醒监听失败：{exc}", file=sys.stderr)
                time.sleep(2)
                continue

            now = time.time()
            if text:
                print(f"监听ASR: {text}")

            wake_word = memory.wake_word_in_text(text)
            if wake_word:
                command_text = memory.strip_leading_wake_word(text)
                print(f"唤醒词：{wake_word}")
                last_interaction_at = now

                if command_text:
                    print(f"指令：{command_text}")
                    _handle_text(handle_user_text, tts, command_text)
                else:
                    _run_dialog_session(
                        recorder,
                        asr,
                        tts,
                        memory,
                        handle_user_text,
                        command_path,
                        command_seconds,
                    )

                last_interaction_at = time.time()
                time.sleep(cooldown_seconds)
                continue

            if proactive_enabled:
                idle_for = now - last_interaction_at
                since_last = now - last_proactive_at
                if idle_for >= proactive_after_idle and since_last >= proactive_interval:
                    print("触发主动关怀。")
                    _handle_text(handle_user_text, tts, _proactive_prompt(memory))
                    last_proactive_at = time.time()
                    last_interaction_at = time.time()

    except KeyboardInterrupt:
        print("\n后台唤醒模式已退出。")


if __name__ == "__main__":
    main()
