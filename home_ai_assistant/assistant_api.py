from __future__ import annotations

import json
import os
import signal
import subprocess
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from main import handle_user_text
from services.asr_service import ASRService
from services.audio_recorder import AudioRecorder
from services.context_service import ContextService
from services.face_registry_service import FaceRegistryService
from services.memory_service import MemoryService
from services.tts_service import TTSService


context_service = ContextService()
face_registry = FaceRegistryService()
memory_service = MemoryService()
voice_lock = threading.Lock()
tts_lock = threading.Lock()
ui_event_lock = threading.Lock()
ui_events: list[dict] = []


def _ts() -> str:
    now = time.time()
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)) + f".{int(now * 1000) % 1000:03d}"


def _request_kws_pause(seconds: float) -> None:
    if seconds <= 0:
        return
    pause_file = Path(os.getenv("KWS_PAUSE_FILE", "logs/kws_pause_until"))
    try:
        pause_file.parent.mkdir(parents=True, exist_ok=True)
        pause_until = time.time() + seconds
        pause_file.write_text(f"{pause_until:.3f}", encoding="utf-8")
        print(
            f"[{_ts()}][assistant_api] requested KWS pause seconds={seconds:.1f} file={pause_file}",
            flush=True,
        )
    except Exception as exc:
        print(f"[{_ts()}][assistant_api] request KWS pause failed: {exc}", flush=True)


def _terminate_competing_arecords() -> None:
    if os.getenv("QT_WAKE_TERMINATE_BUSY_ARECORD", "1") in {"0", "false", "False"}:
        return
    try:
        completed = subprocess.run(
            ["pgrep", "-x", "arecord"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=1,
        )
    except Exception as exc:
        print(f"[{_ts()}][assistant_api] pgrep arecord failed: {exc}", flush=True)
        return
    pids = []
    for line in completed.stdout.splitlines():
        try:
            pids.append(int(line.strip()))
        except ValueError:
            pass
    if not pids:
        return
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
            print(f"[{_ts()}][assistant_api] terminated competing arecord pid={pid}", flush=True)
        except ProcessLookupError:
            pass
        except Exception as exc:
            print(f"[{_ts()}][assistant_api] terminate arecord pid={pid} failed: {exc}", flush=True)
    time.sleep(float(os.getenv("QT_WAKE_AFTER_TERMINATE_ARECORD_DELAY_SECONDS", "0.25")))


def _json_response(handler: BaseHTTPRequestHandler, status: int, payload: dict) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _push_ui_event(event_type: str, payload: dict | None = None) -> dict:
    event = {
        "id": int(time.time() * 1000),
        "type": event_type,
        "payload": payload or {},
        "ts": time.time(),
    }
    with ui_event_lock:
        ui_events.append(event)
        del ui_events[:-20]
    return event


def _push_assistant_state(state: str, *, mode: str = "wake") -> None:
    if not state:
        return
    _push_ui_event("assistant_state", {"state": state, "mode": mode})


def _pop_ui_events(after_id: int = 0) -> list[dict]:
    with ui_event_lock:
        events = [event for event in ui_events if int(event.get("id") or 0) > after_id]
        if events:
            newest_id = max(int(event.get("id") or 0) for event in events)
            ui_events[:] = [
                event
                for event in ui_events
                if int(event.get("id") or 0) > newest_id
            ]
    return events


class AssistantApiHandler(BaseHTTPRequestHandler):
    server_version = "HomeAssistantAPI/0.1"

    def log_message(self, fmt: str, *args) -> None:
        path = urlparse(self.path).path
        if path == "/api/ui/events" and os.getenv("ASSISTANT_API_LOG_UI_POLL", "0") != "1":
            return
        print(f"[{_ts()}][assistant_api] " + fmt % args)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/status":
            _json_response(
                self,
                200,
                {
                    "ok": True,
                    "status": "ready",
                    "assistant": memory_service.assistant_name,
                    "wake_words": memory_service.wake_words,
                    "context": context_service.all_context(),
                },
            )
            return
        if path == "/api/ui/events":
            query = urlparse(self.path).query
            after_id = 0
            for part in query.split("&"):
                if part.startswith("after_id="):
                    try:
                        after_id = int(part.split("=", 1)[1])
                    except ValueError:
                        after_id = 0
            _json_response(self, 200, {"ok": True, "events": _pop_ui_events(after_id)})
            return
        if path == "/api/memory/profile":
            _json_response(self, 200, {"ok": True, "profile": memory_service.profile})
            return
        if path == "/api/face/list":
            _json_response(self, 200, {"ok": True, "people": face_registry.list_people()})
            return
        _json_response(self, 404, {"ok": False, "error": f"unknown path: {path}"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        payload = self._read_json()
        try:
            self._ingest_inline_context(payload)
            if path == "/api/chat":
                text = str(payload.get("text") or payload.get("message") or "").strip()
                if not text:
                    _json_response(self, 400, {"ok": False, "error": "missing text"})
                    return
                result = handle_user_text(text)
                if payload.get("speak", False) and str(result.get("reply", "")).strip():
                    self._speak_reply(str(result.get("reply", "")))
                _json_response(self, 200, {"ok": True, "result": result})
                return

            if path == "/api/wake":
                print(f"[{_ts()}][assistant_api] POST /api/wake received payload_keys={list(payload.keys())}", flush=True)
                if payload.get("listen", True):
                    result = self._run_voice_once(payload)
                    _json_response(
                        self,
                        200,
                        {
                            "ok": True,
                            "reply": str(result.get("reply", "")),
                            "result": result,
                        },
                    )
                    return

                mode = str(payload.get("mode") or "chat")
                reply = "AI 助手已就绪" if mode != "todo" else "待办语音流程已就绪"
                _json_response(self, 200, {"ok": True, "reply": reply})
                return

            if path == "/api/context/weather":
                weather = context_service.update_weather(payload)
                _json_response(self, 200, {"ok": True, "weather": weather})
                return

            if path == "/api/remind_todo":
                todo_time = str(payload.get("time") or "").strip()
                content = str(payload.get("content") or "").strip()
                if not content:
                    _json_response(self, 400, {"ok": False, "error": "missing todo content"})
                    return
                reply = f"主人，提醒一下，{todo_time} 你要{content}。现在差不多可以准备了。"
                if payload.get("speak", True):
                    self._speak_reply(reply)
                _json_response(self, 200, {"ok": True, "reply": reply})
                return

            if path == "/api/speak":
                reply = str(payload.get("reply") or payload.get("text") or payload.get("message") or "").strip()
                if not reply:
                    _json_response(self, 400, {"ok": False, "error": "missing reply"})
                    return
                result = {
                    "reply": reply,
                    "emotion": str(payload.get("emotion") or "calm"),
                    "confidence": float(payload.get("confidence") or 1.0),
                    "need_confirm": False,
                    "actions": [],
                }
                if payload.get("speak", True):
                    if payload.get("chime", False):
                        self._play_chime()
                    _push_assistant_state(reply)
                    self._speak_reply(
                        reply,
                        async_allowed=payload.get("async_tts", os.getenv("ASSISTANT_API_ASYNC_TTS", "1") in {"1", "true", "True"}),
                    )
                _json_response(self, 200, {"ok": True, "reply": reply, "result": result})
                return

            if path == "/api/proactive":
                reply = str(payload.get("reply") or payload.get("text") or payload.get("message") or "").strip()
                if not reply:
                    _json_response(self, 400, {"ok": False, "error": "missing reply"})
                    return

                _push_assistant_state("正在加载AI助手")
                if payload.get("chime", True):
                    self._play_chime()
                _push_assistant_state(reply)
                if payload.get("speak", True):
                    self._speak_reply(reply, async_allowed=False)

                final_result = {
                    "reply": reply,
                    "emotion": str(payload.get("emotion") or "calm"),
                    "confidence": float(payload.get("confidence") or 1.0),
                    "need_confirm": False,
                    "actions": [],
                }
                max_turns = int(os.getenv("PROACTIVE_FOLLOWUP_TURNS", "2"))
                for _ in range(max(0, max_turns)):
                    listen_payload = dict(payload)
                    listen_payload.update(
                        {
                            "listen": True,
                            "speak": True,
                            "chime": False,
                            "async_tts": False,
                            "silent_on_no_speech": True,
                            "source": "proactive_followup",
                        }
                    )
                    turn_result = self._run_voice_once(listen_payload)
                    if turn_result.get("no_speech"):
                        break
                    final_result = turn_result

                _json_response(self, 200, {"ok": True, "reply": str(final_result.get("reply", reply)), "result": final_result})
                return

            if path == "/api/face/register":
                person = face_registry.register(
                    str(payload.get("name") or "").strip(),
                    payload.get("embedding") or [],
                    str(payload.get("id") or "").strip() or None,
                )
                _json_response(self, 200, {"ok": True, "person": person})
                return

            if path == "/api/face/recognize":
                threshold = payload.get("threshold")
                result = face_registry.recognize(
                    payload.get("embedding") or [],
                    float(threshold) if threshold is not None else None,
                )
                _json_response(self, 200, {"ok": True, "result": result})
                return

            if path == "/api/ui/wake_event":
                event = _push_ui_event(
                    "wake",
                    {
                        "keyword": str(payload.get("keyword") or "").strip(),
                        "source": str(payload.get("source") or "wake_bridge").strip(),
                    },
                )
                print(f"[{_ts()}][assistant_api] wake_event queued event_id={event['id']} payload={event['payload']}", flush=True)
                _json_response(self, 200, {"ok": True, "event": event})
                return

            if path == "/api/context/vision":
                vision = context_service.update_vision(payload)
                _json_response(self, 200, {"ok": True, "vision": vision})
                return

            if path == "/api/memory/update":
                updated = self._update_memory(payload)
                _json_response(self, 200, {"ok": True, "profile": updated})
                return

            _json_response(self, 404, {"ok": False, "error": f"unknown path: {path}"})
        except Exception as exc:
            traceback.print_exc()
            _json_response(self, 500, {"ok": False, "error": str(exc)})

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}

    def _update_memory(self, payload: dict) -> dict:
        allowed = {"user_name", "reply_style", "habits", "preferences", "family_members"}
        for key in allowed:
            if key in payload:
                memory_service.profile[key] = payload[key]
        memory_service.save()
        return memory_service.profile

    def _ingest_inline_context(self, payload: dict) -> None:
        weather = payload.get("weather")
        if isinstance(weather, dict) and context_service.is_valid_weather_payload(weather):
            context_service.update_weather(weather)

    def _play_chime(self) -> None:
        if os.getenv("ASSISTANT_CHIME_ENABLED", "1") in {"0", "false", "False"}:
            return
        chime_path = Path(os.getenv("ASSISTANT_CHIME_PATH", "assets/assistant_chime.mp3"))
        if not chime_path.exists():
            print(f"[assistant_api] chime skipped: file not found {chime_path}", flush=True)
            return
        try:
            with tts_lock:
                TTSService().play(chime_path)
        except Exception as exc:
            print(f"[assistant_api] chime skipped: {exc}", flush=True)

    def _speak_reply_blocking(self, reply: str) -> None:
        try:
            with tts_lock:
                TTSService().speak(reply)
        except Exception as exc:
            print(f"[assistant_api] TTS skipped: {exc}")

    def _speak_reply(self, reply: str, *, async_allowed: bool | None = None) -> None:
        if async_allowed is None:
            async_allowed = os.getenv("ASSISTANT_API_ASYNC_TTS", "1") in {"1", "true", "True"}
        if async_allowed:
            threading.Thread(
                target=self._speak_reply_blocking,
                args=(reply,),
                daemon=True,
            ).start()
            print("[assistant_api] TTS queued async")
            return
        self._speak_reply_blocking(reply)

    def _run_voice_once(self, payload: dict) -> dict:
        if not voice_lock.acquire(blocking=False):
            print(f"[{_ts()}][assistant_api] /api/wake rejected: voice_lock busy", flush=True)
            return {
                "reply": "我正在处理上一条语音，请稍等。",
                "emotion": "calm",
                "confidence": 1.0,
                "need_confirm": False,
                "actions": [],
            }

        try:
            recorder = AudioRecorder()
            asr = ASRService()
            command_path = Path(os.getenv("QT_WAKE_AUDIO_PATH", "logs/qt_wake_input.wav"))
            command_seconds = int(os.getenv("QT_WAKE_RECORD_SECONDS", os.getenv("COMMAND_RECORD_SECONDS", "8")))
            speak = payload.get("speak", True)
            start_delay_seconds = float(os.getenv("QT_WAKE_START_DELAY_SECONDS", "0.4"))
            kws_pause_seconds = float(os.getenv("QT_WAKE_KWS_PAUSE_SECONDS", "10"))
            mic_busy_retries = int(os.getenv("QT_WAKE_MIC_BUSY_RETRIES", "8"))
            mic_busy_retry_delay = float(os.getenv("QT_WAKE_MIC_BUSY_RETRY_DELAY_SECONDS", "0.7"))
            async_tts = payload.get("async_tts", os.getenv("ASSISTANT_API_ASYNC_TTS", "1") in {"1", "true", "True"})
            silent_on_no_speech = payload.get("silent_on_no_speech", False)

            print(
                f"[{_ts()}][assistant_api] Qt wake: preparing ASR and recording "
                f"device={recorder.config.device} seconds={command_seconds} "
                f"stream={os.getenv('ASR_STREAM_WHILE_RECORDING', '1')}",
                flush=True,
            )
            start = time.perf_counter()
            _push_assistant_state("正在加载AI助手")
            if payload.get("chime", True):
                self._play_chime()
            _request_kws_pause(kws_pause_seconds)
            _terminate_competing_arecords()
            if start_delay_seconds > 0:
                print(
                    f"[{_ts()}][assistant_api] wait {start_delay_seconds:.1f}s before opening microphone",
                    flush=True,
                )
                time.sleep(start_delay_seconds)
            for attempt in range(mic_busy_retries + 1):
                try:
                    print(
                        f"[{_ts()}][assistant_api] opening microphone now attempt={attempt + 1}/{mic_busy_retries + 1}",
                        flush=True,
                    )
                    _push_assistant_state("嗯嗯，我正在认真听")
                    if os.getenv("ASR_STREAM_WHILE_RECORDING", "1") != "0":
                        text = asr.transcribe_while_recording(
                            recorder,
                            command_path,
                            max_seconds=command_seconds,
                        )
                    else:
                        recorded = recorder.record_until_silence(command_path, max_seconds=command_seconds)
                        text = asr.transcribe(recorded) if recorded is not None else ""
                    break
                except RuntimeError as exc:
                    if "Device or resource busy" not in str(exc) or attempt >= mic_busy_retries:
                        raise
                    _request_kws_pause(kws_pause_seconds)
                    _terminate_competing_arecords()
                    print(
                        f"[{_ts()}][assistant_api] microphone busy, retry after "
                        f"{mic_busy_retry_delay:.1f}s error={exc}",
                        flush=True,
                    )
                    time.sleep(mic_busy_retry_delay)

            text = memory_service.strip_leading_wake_word(text) or text
            print(f"[{_ts()}][assistant_api] Qt wake ASR: {text}", flush=True)
            if not text:
                if silent_on_no_speech:
                    _push_assistant_state("")
                    return {
                        "reply": "",
                        "emotion": "calm",
                        "confidence": 0.0,
                        "need_confirm": False,
                        "actions": [],
                        "asr_text": "",
                        "no_speech": True,
                    }
                if speak:
                    _push_assistant_state("没有听清，你可以再说一遍。")
                    self._speak_reply("没有听清，你可以再说一遍。", async_allowed=async_tts)
                return {
                    "reply": "没有听清，你可以再说一遍。",
                    "emotion": "calm",
                    "confidence": 0.0,
                    "need_confirm": False,
                    "actions": [],
                    "asr_text": "",
                }

            _push_assistant_state("正在思考")
            result = handle_user_text(text)
            result["asr_text"] = text
            if speak and str(result.get("reply", "")).strip():
                reply_text = str(result.get("reply", ""))
                _push_assistant_state(reply_text)
                self._speak_reply(reply_text, async_allowed=async_tts)
            print(f"[TIMING] qt_wake_total_ms={(time.perf_counter() - start) * 1000:.0f}")
            return result
        finally:
            voice_lock.release()


def main() -> None:
    host = os.getenv("ASSISTANT_API_HOST", "127.0.0.1")
    port = int(os.getenv("ASSISTANT_API_PORT", "8765"))
    server = ThreadingHTTPServer((host, port), AssistantApiHandler)
    print(f"assistant_api listening on http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()