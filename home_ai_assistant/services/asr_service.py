from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
import tempfile
import time
import uuid
import audioop
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode

from services.text_normalizer import ASRTextNormalizer


@dataclass(frozen=True)
class ASRConfig:
    backend: str = os.getenv("ASR_BACKEND", "whisper").strip().lower()
    whisper_bin: Path = Path(
        os.getenv(
            "ASR_WHISPER_BIN",
            "/home/elf/home_ai_assistant/third_party/whisper.cpp/build/bin/whisper-cli",
        )
    )
    model_path: Path = Path(
        os.getenv(
            "ASR_WHISPER_MODEL",
            "/home/elf/home_ai_assistant/third_party/whisper.cpp/models/ggml-base.bin",
        )
    )
    language: str = os.getenv("ASR_LANGUAGE", "zh")
    timeout_seconds: int = int(os.getenv("ASR_TIMEOUT_SECONDS", "60"))
    sox_bin: str = os.getenv("ASR_SOX_BIN", "sox")
    preprocess_enabled: bool = os.getenv("ASR_PREPROCESS_ENABLED", "1") != "0"
    preprocess_sample_rate: int = int(os.getenv("ASR_PREPROCESS_SAMPLE_RATE", "16000"))
    preprocess_channels: int = int(os.getenv("ASR_PREPROCESS_CHANNELS", "1"))
    highpass_hz: int = int(os.getenv("ASR_HIGHPASS_HZ", "120"))
    lowpass_hz: int = int(os.getenv("ASR_LOWPASS_HZ", "7000"))
    gain_db: int = int(os.getenv("ASR_GAIN_DB", "-6"))
    beam_size: int = int(os.getenv("ASR_BEAM_SIZE", "1"))
    best_of: int = int(os.getenv("ASR_BEST_OF", "2"))
    temperature: float = float(os.getenv("ASR_TEMPERATURE", "0.0"))
    no_fallback: bool = os.getenv("ASR_NO_FALLBACK", "0") in {"1", "true", "True"}
    initial_prompt: str = os.getenv(
        "ASR_INITIAL_PROMPT",
        "小智，小暖，管家，客厅灯，打开客厅灯，关闭客厅灯，调亮到80，暖色灯，今天的天气怎么样。",
    )
    xfyun_url: str = os.getenv(
        "XF_ASR_URL",
        "wss://office-api-ast-dx.iflyaisol.com/ast/communicate/v1",
    )
    xfyun_app_id: str = os.getenv("XF_ASR_APPID", os.getenv("XF_APPID", ""))
    xfyun_api_key: str = os.getenv("XF_ASR_API_KEY", os.getenv("XF_API_KEY", ""))
    xfyun_api_secret: str = os.getenv(
        "XF_ASR_API_SECRET", os.getenv("XF_API_SECRET", "")
    )
    xfyun_lang: str = os.getenv("XF_ASR_LANG", "autodialect")
    xfyun_punc: str = os.getenv("XF_ASR_PUNC", "1")
    xfyun_vad_mdn: str = os.getenv("XF_ASR_VAD_MDN", "1")
    xfyun_chunk_bytes: int = int(os.getenv("XF_ASR_CHUNK_BYTES", "1280"))
    xfyun_chunk_interval: float = float(os.getenv("XF_ASR_CHUNK_INTERVAL", "0.04"))


class ASRService:
    """Speech-to-text service backed by whisper.cpp CLI."""

    _TIMESTAMP_LINE = re.compile(
        r"^\s*\[[0-9:. ]+-->\s*[0-9:. ]+\]\s*(?P<text>.*)$"
    )

    def __init__(self, config: ASRConfig | None = None) -> None:
        self.config = config or ASRConfig()
        self.normalizer = ASRTextNormalizer()

    def transcribe(self, audio_path: str | Path) -> str:
        start = time.perf_counter()
        source = Path(audio_path)
        try:
            if self.config.backend in {"xfyun", "xfyun_llm", "rtasr_llm"}:
                return self.normalizer.normalize(self._transcribe_xfyun_llm(source))
            if self.config.backend != "whisper":
                raise ValueError(f"unsupported ASR_BACKEND: {self.config.backend}")

            self._validate_whisper_paths(source)

            with tempfile.TemporaryDirectory(prefix="asr_") as tmp_dir:
                whisper_input = self._prepare_audio(source, Path(tmp_dir))
                output_prefix = Path(tmp_dir) / "result"
                command = [
                    str(self.config.whisper_bin),
                    "-m",
                    str(self.config.model_path),
                    "-f",
                    str(whisper_input),
                    "-l",
                    self.config.language,
                    "-otxt",
                    "-of",
                    str(output_prefix),
                    "-nt",
                    "--temperature",
                    str(self.config.temperature),
                ]
                if self.config.beam_size > 1:
                    command.extend(["--beam-size", str(self.config.beam_size)])
                elif self.config.best_of > 1:
                    command.extend(["--best-of", str(self.config.best_of)])
                if self.config.no_fallback:
                    command.append("--no-fallback")
                if self.config.initial_prompt:
                    command.extend(["--prompt", self.config.initial_prompt])

                completed = subprocess.run(
                    command,
                    check=False,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=self.config.timeout_seconds,
                )
                if completed.returncode != 0:
                    raise RuntimeError(
                        "whisper.cpp failed: "
                        + (completed.stderr.strip() or completed.stdout.strip() or "unknown error")
                    )

                txt_path = output_prefix.with_suffix(".txt")
                if txt_path.exists():
                    text = txt_path.read_text(encoding="utf-8", errors="ignore")
                else:
                    text = completed.stdout

            return self.normalizer.normalize(self._clean_text(text))
        finally:
            print(f"[TIMING] asr.transcribe total_ms={(time.perf_counter() - start) * 1000:.0f}")

    def transcribe_while_recording(self, recorder, output_path: str | Path, max_seconds: float) -> str:
        if self.config.backend not in {"xfyun", "xfyun_llm", "rtasr_llm"}:
            recorded = recorder.record_until_silence(output_path, max_seconds=max_seconds)
            return self.transcribe(recorded) if recorded is not None else ""
        return self.normalizer.normalize(
            self._transcribe_xfyun_while_recording(recorder, Path(output_path), max_seconds)
        )

    def _prepare_audio(self, source: Path, tmp_dir: Path) -> Path:
        if not self.config.preprocess_enabled:
            return source

        target = tmp_dir / "input_16k.wav"
        command = [
            self.config.sox_bin,
            str(source),
            "-r",
            str(self.config.preprocess_sample_rate),
            "-c",
            str(self.config.preprocess_channels),
            "-b",
            "16",
            str(target),
            "highpass",
            str(self.config.highpass_hz),
            "lowpass",
            str(self.config.lowpass_hz),
            "gain",
            str(self.config.gain_db),
        ]

        completed = subprocess.run(
            command,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=self.config.timeout_seconds,
        )
        if completed.returncode != 0:
            raise RuntimeError(
                "sox preprocess failed: "
                + (completed.stderr.strip() or completed.stdout.strip() or "unknown error")
            )
        if not target.exists() or target.stat().st_size == 0:
            raise RuntimeError(f"preprocessed audio was not created: {target}")

        return target

    def _prepare_pcm16k(self, source: Path, tmp_dir: Path) -> Path:
        target = tmp_dir / "input_16k_s16le.pcm"
        command = [
            self.config.sox_bin,
            str(source),
            "-r",
            "16000",
            "-c",
            "1",
            "-b",
            "16",
            "-e",
            "signed-integer",
            "-t",
            "raw",
            str(target),
            "highpass",
            str(self.config.highpass_hz),
            "lowpass",
            str(self.config.lowpass_hz),
            "gain",
            str(self.config.gain_db),
        ]
        completed = subprocess.run(
            command,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=self.config.timeout_seconds,
        )
        if completed.returncode != 0:
            raise RuntimeError(
                "sox pcm preprocess failed: "
                + (completed.stderr.strip() or completed.stdout.strip() or "unknown error")
            )
        if not target.exists() or target.stat().st_size == 0:
            raise RuntimeError(f"pcm audio was not created: {target}")
        return target

    def _transcribe_xfyun_llm(self, source: Path) -> str:
        if not source.exists():
            raise FileNotFoundError(f"audio file not found: {source}")
        if (
            not self.config.xfyun_app_id
            or not self.config.xfyun_api_key
            or not self.config.xfyun_api_secret
        ):
            raise RuntimeError(
                "Missing iFlytek ASR credentials. Set XF_ASR_APPID, "
                "XF_ASR_API_KEY and XF_ASR_API_SECRET."
            )

        try:
            import websocket
        except ImportError as exc:
            raise RuntimeError("Missing dependency. Run: pip install websocket-client") from exc

        with tempfile.TemporaryDirectory(prefix="xfyun_asr_") as tmp_dir:
            pcm_path = self._prepare_pcm16k(source, Path(tmp_dir))
            audio = pcm_path.read_bytes()

        request_id = uuid.uuid4().hex
        session_id = request_id
        url = self._build_xfyun_asr_url(request_id, self.config.xfyun_url)
        results: dict[int, str] = {}
        partials: dict[int, str] = {}

        ws = self._connect_xfyun_asr(websocket, url)
        try:
            offset = 0
            while offset < len(audio):
                chunk = audio[offset : offset + self.config.xfyun_chunk_bytes]
                ws.send_binary(chunk)
                offset += len(chunk)
                time.sleep(self.config.xfyun_chunk_interval)

            ws.send(json.dumps({"end": True, "sessionId": session_id}, ensure_ascii=False))

            while True:
                raw = ws.recv()
                if not raw:
                    continue
                message = json.loads(raw)
                if message.get("action") == "started" or message.get("msg_type") == "started":
                    session_id = message.get("sid") or session_id
                    continue
                if message.get("action") == "error" or message.get("msg_type") == "error":
                    raise RuntimeError(f"iFlytek ASR failed: {message}")

                text, seg_id, is_final, is_last = self._parse_xfyun_asr_message(message)
                if text:
                    if is_final:
                        results[seg_id] = text
                    else:
                        partials[seg_id] = text
                if is_last:
                    break
        finally:
            ws.close()

        merged = results or partials
        return "".join(merged[key] for key in sorted(merged)).strip()

    def _transcribe_xfyun_while_recording(self, recorder, output_path: Path, max_seconds: float) -> str:
        self._validate_xfyun_credentials()

        try:
            import websocket
        except ImportError as exc:
            raise RuntimeError("Missing dependency. Run: pip install websocket-client") from exc

        request_id = uuid.uuid4().hex
        session_id = request_id
        url = self._build_xfyun_asr_url(request_id, self.config.xfyun_url)
        results: dict[int, str] = {}
        partials: dict[int, str] = {}
        rate_state = None
        bytes_sent = 0

        connect_start = time.perf_counter()
        ws = self._connect_xfyun_asr(websocket, url)
        print(f"[TIMING] asr_ws_connect_ms={(time.perf_counter() - connect_start) * 1000:.0f}")

        def send_chunk(chunk: bytes, sample_rate: int, channels: int) -> None:
            nonlocal rate_state, bytes_sent
            if sample_rate != 16000:
                converted, rate_state = audioop.ratecv(
                    chunk,
                    2,
                    channels,
                    sample_rate,
                    16000,
                    rate_state,
                )
            else:
                converted = chunk
            if converted:
                ws.send_binary(converted)
                bytes_sent += len(converted)

        try:
            record_start = time.perf_counter()
            recorded = recorder.record_until_silence(
                output_path,
                max_seconds=max_seconds,
                on_audio_chunk=send_chunk,
            )
            print(f"[TIMING] record_with_stream_ms={(time.perf_counter() - record_start) * 1000:.0f}")
            print(f"[TIMING] asr_stream_bytes_sent={bytes_sent}")
            if bytes_sent == 0:
                return ""

            ws.send(json.dumps({"end": True, "sessionId": session_id}, ensure_ascii=False))
            recv_start = time.perf_counter()
            while True:
                raw = ws.recv()
                if not raw:
                    continue
                message = json.loads(raw)
                if message.get("action") == "started" or message.get("msg_type") == "started":
                    session_id = message.get("sid") or session_id
                    continue
                if message.get("action") == "error" or message.get("msg_type") == "error":
                    raise RuntimeError(f"iFlytek ASR failed: {message}")

                text, seg_id, is_final, is_last = self._parse_xfyun_asr_message(message)
                if text:
                    if is_final:
                        results[seg_id] = text
                    else:
                        partials[seg_id] = text
                if is_last:
                    break
            print(f"[TIMING] asr_final_recv_ms={(time.perf_counter() - recv_start) * 1000:.0f}")
        finally:
            ws.close()

        merged = results or partials
        return "".join(merged[key] for key in sorted(merged)).strip()

    def _validate_xfyun_credentials(self) -> None:
        if (
            not self.config.xfyun_app_id
            or not self.config.xfyun_api_key
            or not self.config.xfyun_api_secret
        ):
            raise RuntimeError(
                "Missing iFlytek ASR credentials. Set XF_ASR_APPID, "
                "XF_ASR_API_KEY and XF_ASR_API_SECRET."
            )

    def _connect_xfyun_asr(self, websocket_module, url: str):
        candidates = [url]
        if "?" in url:
            base, query = url.split("?", 1)
            if not base.endswith("/"):
                candidates.append(base + "/?" + query)

        last_error: Exception | None = None
        for candidate in candidates:
            try:
                return websocket_module.create_connection(
                    candidate, timeout=self.config.timeout_seconds
                )
            except Exception as exc:
                last_error = exc
                message = str(exc)
                if "Handshake status 404" not in message:
                    break

        raise RuntimeError(
            "iFlytek ASR websocket connect failed. "
            f"url={self._redact_url(candidates[0])}; error={last_error}"
        ) from last_error

    def _redact_url(self, url: str) -> str:
        redacted = re.sub(r"(accessKeyId=)[^&]+", r"\1***", url)
        redacted = re.sub(r"(signature=)[^&]+", r"\1***", redacted)
        return redacted

    def _build_xfyun_asr_url(self, request_id: str, request_url: str) -> str:
        utc = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%dT%H:%M:%S%z")
        params = {
            "accessKeyId": self.config.xfyun_api_key,
            "appId": self.config.xfyun_app_id,
            "audio_encode": "pcm_s16le",
            "eng_punc": self.config.xfyun_punc,
            "eng_vad_mdn": self.config.xfyun_vad_mdn,
            "lang": self.config.xfyun_lang,
            "samplerate": "16000",
            "utc": utc,
            "uuid": request_id,
        }
        encoded_parts = [
            f"{quote(key, safe='')}={quote(str(params[key]), safe='')}"
            for key in sorted(params)
        ]
        base_string = "&".join(encoded_parts)
        digest = hmac.new(
            self.config.xfyun_api_secret.encode("utf-8"),
            base_string.encode("utf-8"),
            hashlib.sha1,
        ).digest()
        params["signature"] = base64.b64encode(digest).decode("utf-8")
        separator = "&" if "?" in request_url else "?"
        return request_url + separator + urlencode(params, quote_via=quote)

    def _parse_xfyun_asr_message(self, message: dict) -> tuple[str, int, bool, bool]:
        if "code" in message and str(message.get("code")) not in {"0", ""}:
            raise RuntimeError(f"iFlytek ASR failed: {message}")
        data = message.get("data") or {}
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except json.JSONDecodeError:
                return "", 0, False, False

        if isinstance(data, dict) and data.get("normal") is False:
            raise RuntimeError(f"iFlytek ASR failed: {message}")

        data = data.get("result") if isinstance(data.get("result"), dict) else data
        seg_id = int(data.get("seg_id") or data.get("segId") or 0)
        cn = data.get("cn") or {}
        st = cn.get("st") or {}
        is_final = str(st.get("type", "1")) == "0"
        is_last = bool(data.get("ls"))

        words: list[str] = []
        for rt in st.get("rt") or []:
            for ws in rt.get("ws") or []:
                cws = ws.get("cw") or []
                if not cws:
                    continue
                word = str(cws[0].get("w") or "")
                if word:
                    words.append(word)

        return "".join(words).strip(), seg_id, is_final, is_last

    def _validate_whisper_paths(self, audio_path: Path) -> None:
        if not self.config.whisper_bin.exists():
            raise FileNotFoundError(f"whisper binary not found: {self.config.whisper_bin}")
        if not self.config.model_path.exists():
            raise FileNotFoundError(f"whisper model not found: {self.config.model_path}")
        if not audio_path.exists():
            raise FileNotFoundError(f"audio file not found: {audio_path}")

    def _clean_text(self, raw_text: str) -> str:
        lines: list[str] = []
        for line in raw_text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            match = self._TIMESTAMP_LINE.match(stripped)
            if match:
                stripped = match.group("text").strip()
            if stripped and not stripped.startswith("whisper_"):
                lines.append(stripped)

        return " ".join(lines).strip()
