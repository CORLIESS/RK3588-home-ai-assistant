from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np


def _ts() -> str:
    now = time.time()
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)) + f".{int(now * 1000) % 1000:03d}"


@dataclass(frozen=True)
class WakeWordConfig:
    model_dir: Path = Path(
        os.getenv(
            "KWS_MODEL_DIR",
            "/home/elf/home_ai_assistant/models/sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01",
        )
    )
    encoder: str = os.getenv(
        "KWS_ENCODER", "encoder-epoch-12-avg-2-chunk-16-left-64.onnx"
    )
    decoder: str = os.getenv(
        "KWS_DECODER", "decoder-epoch-12-avg-2-chunk-16-left-64.onnx"
    )
    joiner: str = os.getenv(
        "KWS_JOINER", "joiner-epoch-12-avg-2-chunk-16-left-64.int8.onnx"
    )
    tokens: str = os.getenv("KWS_TOKENS", "tokens.txt")
    keywords_raw: Path = Path(os.getenv("KWS_KEYWORDS_RAW", "models/kws_keywords_raw.txt"))
    keywords_file: Path = Path(
        os.getenv("KWS_KEYWORDS_FILE", "models/kws_keywords_tokens.txt")
    )
    tokens_type: str = os.getenv("KWS_TOKENS_TYPE", "ppinyin")
    score: float = float(os.getenv("KWS_KEYWORDS_SCORE", "2.0"))
    threshold: float = float(os.getenv("KWS_KEYWORDS_THRESHOLD", "0.35"))
    num_threads: int = int(os.getenv("KWS_NUM_THREADS", "2"))
    provider: str = os.getenv("KWS_PROVIDER", "cpu")
    sample_rate: int = int(os.getenv("KWS_SAMPLE_RATE", "16000"))
    channels: int = int(os.getenv("KWS_CHANNELS", "1"))
    sample_format: str = os.getenv("KWS_SAMPLE_FORMAT", "S16_LE")
    audio_device: str = os.getenv("KWS_AUDIO_DEVICE", os.getenv("ASR_AUDIO_DEVICE", "plughw:4,0"))
    chunk_seconds: float = float(os.getenv("KWS_CHUNK_SECONDS", "0.1"))
    debug: bool = os.getenv("KWS_DEBUG", "0") in {"1", "true", "True"}
    audio_log: bool = os.getenv("KWS_AUDIO_LOG", "0") in {"1", "true", "True"}
    auto_variants: bool = os.getenv("KWS_AUTO_VARIANTS", "1") != "0"


class WakeWordService:
    """Local keyword spotting backed by sherpa-onnx KWS."""

    def __init__(self, wake_words: list[str], config: WakeWordConfig | None = None) -> None:
        self.config = config or WakeWordConfig()
        override = os.getenv("KWS_WAKE_WORDS", "").strip()
        if override:
            wake_words = [word.strip() for word in override.split(",")]
        extra = os.getenv("KWS_EXTRA_WAKE_WORDS", "").strip()
        if extra:
            wake_words.extend(word.strip() for word in extra.split(","))
        self.wake_words = self._expand_wake_words(
            [word.strip() for word in wake_words if word.strip()]
        )
        if not self.wake_words:
            raise ValueError("wake_words must not be empty")
        self._ensure_keywords_file()
        self.spotter = self._create_spotter()

    def wait_for_wake(self, timeout_seconds: float | None = None) -> str | None:
        stream = self.spotter.create_stream()
        deadline = time.time() + timeout_seconds if timeout_seconds else None
        command = [
            "arecord",
            "-D",
            self.config.audio_device,
            "-f",
            self.config.sample_format,
            "-r",
            str(self.config.sample_rate),
            "-c",
            str(self.config.channels),
            "-t",
            "raw",
            "-q",
        ]
        bytes_per_sample = 2
        chunk_bytes = int(
            self.config.sample_rate
            * self.config.channels
            * bytes_per_sample
            * self.config.chunk_seconds
        )
        chunk_bytes = max(chunk_bytes, 3200)

        print(
            f"[{_ts()}][KWS] starting arecord device={self.config.audio_device} "
            f"rate={self.config.sample_rate} channels={self.config.channels} "
            f"chunk_seconds={self.config.chunk_seconds}",
            flush=True,
        )
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        print(f"[{_ts()}][KWS] arecord started pid={process.pid}", flush=True)
        last_audio_log_at = 0.0
        max_rms = 0.0
        try:
            if process.stdout is None:
                raise RuntimeError("failed to open arecord stdout")

            while True:
                chunk = process.stdout.read(chunk_bytes)
                if not chunk:
                    stderr = process.stderr.read().decode("utf-8", errors="ignore") if process.stderr else ""
                    raise RuntimeError(f"arecord stopped while waiting for wake word: {stderr.strip()}")

                samples = np.frombuffer(chunk, dtype=np.int16).astype(np.float32) / 32768.0
                if self.config.audio_log:
                    rms = float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0
                    max_rms = max(max_rms, rms)
                    now = time.time()
                    if now - last_audio_log_at >= 0.5:
                        print(
                            f"[{_ts()}][KWS][audio] rms={rms:.5f} max_rms={max_rms:.5f}",
                            flush=True,
                        )
                        last_audio_log_at = now
                stream.accept_waveform(self.config.sample_rate, samples)

                while self.spotter.is_ready(stream):
                    self.spotter.decode_stream(stream)

                keyword = self._extract_keyword(self.spotter.get_result(stream))
                if keyword:
                    print(f"[{_ts()}][KWS] detected keyword={keyword}; returning to bridge", flush=True)
                    self._reset_stream(stream)
                    return keyword
                if deadline is not None and time.time() >= deadline:
                    print(f"[{_ts()}][KWS] timeout without keyword; returning None", flush=True)
                    return None
        finally:
            print(f"[{_ts()}][KWS] terminating arecord pid={process.pid}", flush=True)
            process.terminate()
            try:
                process.wait(timeout=1)
                print(
                    f"[{_ts()}][KWS] arecord exited pid={process.pid} returncode={process.returncode}",
                    flush=True,
                )
            except subprocess.TimeoutExpired:
                print(f"[{_ts()}][KWS] arecord did not exit; killing pid={process.pid}", flush=True)
                process.kill()
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
                print(
                    f"[{_ts()}][KWS] arecord killed pid={process.pid} returncode={process.returncode}",
                    flush=True,
                )

    def _create_spotter(self):
        try:
            import sherpa_onnx
        except ImportError as exc:
            raise RuntimeError("Missing sherpa-onnx. Run: pip install sherpa-onnx") from exc

        return sherpa_onnx.KeywordSpotter(
            tokens=str(self.config.model_dir / self.config.tokens),
            encoder=str(self.config.model_dir / self.config.encoder),
            decoder=str(self.config.model_dir / self.config.decoder),
            joiner=str(self.config.model_dir / self.config.joiner),
            keywords_file=str(self.config.keywords_file),
            num_threads=self.config.num_threads,
            keywords_score=self.config.score,
            keywords_threshold=self.config.threshold,
            provider=self.config.provider,
        )

    def _ensure_keywords_file(self) -> None:
        self._validate_model_files()
        raw_content = "\n".join(
            f"{word} :{self.config.score} #{self.config.threshold} @{word}"
            for word in self.wake_words
        ) + "\n"

        self.config.keywords_raw.parent.mkdir(parents=True, exist_ok=True)
        current = (
            self.config.keywords_raw.read_text(encoding="utf-8")
            if self.config.keywords_raw.exists()
            else ""
        )
        if current != raw_content or not self.config.keywords_file.exists():
            self.config.keywords_raw.write_text(raw_content, encoding="utf-8")
            self._convert_keywords()
        if self.config.debug:
            print(f"KWS raw keywords: {self.config.keywords_raw}", flush=True)
            print(self.config.keywords_raw.read_text(encoding="utf-8"), flush=True)
            print(f"KWS token keywords: {self.config.keywords_file}", flush=True)
            print(self.config.keywords_file.read_text(encoding="utf-8"), flush=True)

    def _convert_keywords(self) -> None:
        command = [
            "sherpa-onnx-cli",
            "text2token",
            "--tokens",
            str(self.config.model_dir / self.config.tokens),
            "--tokens-type",
            self.config.tokens_type,
            str(self.config.keywords_raw),
            str(self.config.keywords_file),
        ]
        completed = subprocess.run(
            command,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if completed.returncode != 0:
            raise RuntimeError(
                "failed to convert KWS keywords: "
                + (completed.stderr.strip() or completed.stdout.strip() or "unknown error")
            )

    def _validate_model_files(self) -> None:
        required = [
            self.config.model_dir / self.config.encoder,
            self.config.model_dir / self.config.decoder,
            self.config.model_dir / self.config.joiner,
            self.config.model_dir / self.config.tokens,
        ]
        for path in required:
            if not path.exists():
                raise FileNotFoundError(f"KWS model file not found: {path}")

    def _reset_stream(self, stream) -> None:
        if hasattr(self.spotter, "reset_stream"):
            self.spotter.reset_stream(stream)
        elif hasattr(self.spotter, "reset"):
            self.spotter.reset(stream)

    def _extract_keyword(self, result) -> str:
        if isinstance(result, str):
            return result.strip()
        keyword = getattr(result, "keyword", "")
        if keyword:
            return str(keyword).strip()
        tokens = getattr(result, "tokens", "")
        if isinstance(tokens, str):
            return tokens.strip()
        return ""

    def _expand_wake_words(self, words: list[str]) -> list[str]:
        expanded: list[str] = []
        for word in words:
            if word and word not in expanded:
                expanded.append(word)
            if not self.config.auto_variants:
                continue
            variants = []
            if 2 <= len(word) <= 4:
                variants.extend([word + word, f"{word}同学", f"{word}管家"])
            for variant in variants:
                if variant not in expanded:
                    expanded.append(variant)
        return expanded[:16]
