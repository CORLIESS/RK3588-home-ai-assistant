from __future__ import annotations

import asyncio
import os
import shlex
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TTSConfig:
    backend: str = os.getenv("TTS_BACKEND", "edge")
    voice: str = os.getenv("TTS_EDGE_VOICE", "zh-CN-XiaoxiaoNeural")
    rate: str = os.getenv("TTS_EDGE_RATE", "+0%")
    volume: str = os.getenv("TTS_EDGE_VOLUME", "+0%")
    pitch: str = os.getenv("TTS_EDGE_PITCH", "+0Hz")
    output_dir: Path = Path(os.getenv("TTS_OUTPUT_DIR", "logs/tts"))
    output_suffix: str = os.getenv("TTS_OUTPUT_SUFFIX", ".mp3")
    player: str = os.getenv("TTS_PLAYER", "auto")
    audio_device: str = os.getenv("TTS_AUDIO_DEVICE", "pulse")
    fallback_audio_devices: tuple[str, ...] = tuple(
        item.strip()
        for item in os.getenv("TTS_FALLBACK_AUDIO_DEVICES", "").split(",")
        if item.strip()
    )
    command: str = os.getenv("TTS_COMMAND", "")
    command_plays_audio: bool = os.getenv("TTS_COMMAND_PLAYS_AUDIO", "0") in {"1", "true", "True"}
    timeout_seconds: int = int(os.getenv("TTS_TIMEOUT_SECONDS", "60"))
    retries: int = int(os.getenv("TTS_RETRIES", "3"))
    retry_delay_seconds: float = float(os.getenv("TTS_RETRY_DELAY_SECONDS", "1.5"))
    enabled: bool = os.getenv("TTS_ENABLED", "1") != "0"


class TTSService:
    """Text-to-speech service with Edge online and local command backends."""

    def __init__(self, config: TTSConfig | None = None) -> None:
        self.config = config or TTSConfig()

    def speak(self, text: str) -> Path | None:
        text = text.strip()
        if not self.config.enabled or not text:
            return None

        self.config.output_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=self.config.output_dir,
            prefix="reply_",
            suffix=self.config.output_suffix,
            delete=False,
        ) as tmp_file:
            audio_path = Path(tmp_file.name)

        try:
            total_start = time.perf_counter()
            synth_start = time.perf_counter()
            self._synthesize_to_file(text, audio_path)
            print(f"[TIMING] tts_synth_ms={(time.perf_counter() - synth_start) * 1000:.0f}")
            if not (self.config.backend.lower() == "command" and self.config.command_plays_audio):
                play_start = time.perf_counter()
                self.play(audio_path)
                print(f"[TIMING] tts_play_ms={(time.perf_counter() - play_start) * 1000:.0f}")
            print(f"[TIMING] tts_total_ms={(time.perf_counter() - total_start) * 1000:.0f}")
            return audio_path
        except Exception:
            audio_path.unlink(missing_ok=True)
            raise

    def _synthesize_to_file(self, text: str, audio_path: Path) -> None:
        backend = self.config.backend.lower()
        if backend == "edge":
            asyncio.run(self._synthesize_edge(text, audio_path))
            return
        if backend == "command":
            self._synthesize_command(text, audio_path)
            return
        raise ValueError(f"Unsupported TTS_BACKEND: {self.config.backend}")

    async def _synthesize_edge(self, text: str, audio_path: Path) -> None:
        try:
            import edge_tts
        except ImportError as exc:
            raise RuntimeError(
                "edge-tts is not installed. Run: pip install edge-tts"
            ) from exc

        last_error: Exception | None = None
        attempts = max(1, self.config.retries)
        for attempt in range(1, attempts + 1):
            try:
                audio_path.unlink(missing_ok=True)
                communicate = edge_tts.Communicate(
                    text=text,
                    voice=self.config.voice,
                    rate=self.config.rate,
                    volume=self.config.volume,
                    pitch=self.config.pitch,
                )
                await communicate.save(str(audio_path))

                if not audio_path.exists() or audio_path.stat().st_size == 0:
                    raise RuntimeError(f"TTS audio was not created: {audio_path}")
                return
            except Exception as exc:
                last_error = exc
                if attempt >= attempts:
                    break
                print(
                    f"TTS synthesis failed, retrying {attempt}/{attempts}: {exc}",
                    flush=True,
                )
                await asyncio.sleep(self.config.retry_delay_seconds)

        raise RuntimeError(f"TTS synthesis failed after {attempts} attempt(s): {last_error}")

    def _synthesize_command(self, text: str, audio_path: Path) -> None:
        if not self.config.command:
            raise RuntimeError(
                "TTS_BACKEND=command requires TTS_COMMAND. "
                "Use {text} and {output} placeholders in the command."
            )

        command = (
            self.config.command
            .replace("{text}", shlex.quote(text))
            .replace("{output}", shlex.quote(str(audio_path)))
            .replace("__TEXT__", shlex.quote(text))
            .replace("__OUTPUT__", shlex.quote(str(audio_path)))
        )
        completed = subprocess.run(
            command,
            shell=True,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=self.config.timeout_seconds,
        )
        if completed.returncode != 0:
            raise RuntimeError(
                "local TTS command failed: "
                + (completed.stderr.strip() or completed.stdout.strip() or "unknown error")
            )
        if not audio_path.exists() or audio_path.stat().st_size == 0:
            raise RuntimeError(f"local TTS audio was not created: {audio_path}")

    def play(self, audio_path: str | Path) -> None:
        path = Path(audio_path)
        player = self._resolve_player()
        errors: list[str] = []
        tried_devices: set[str] = set()
        devices = [self.config.audio_device, *self.config.fallback_audio_devices]

        for device in devices:
            if device in tried_devices:
                continue
            tried_devices.add(device)
            command = self._build_play_command(player, path, audio_device=device)
            print(
                f"[TTS] play command player={Path(player).name} device={device or 'default'}",
                flush=True,
            )

            completed = subprocess.run(
                command,
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=self.config.timeout_seconds,
            )
            if completed.returncode == 0:
                return

            detail = completed.stderr.strip() or completed.stdout.strip() or "unknown error"
            errors.append(f"device={device or 'default'} error={detail}")
            print(f"[TTS] playback failed on {device or 'default'}: {detail}", flush=True)

        raise RuntimeError("audio playback failed: " + " | ".join(errors))

    def _resolve_player(self) -> str:
        if self.config.player != "auto":
            if shutil.which(self.config.player) is None:
                raise FileNotFoundError(f"TTS player not found: {self.config.player}")
            return self.config.player

        if self.config.output_suffix.lower() == ".wav":
            preferred_players = ("aplay", "mpv", "ffplay")
        elif self.config.audio_device:
            preferred_players = ("mpv", "ffplay", "mpg123")
        else:
            preferred_players = (
            "mpv",
            "ffplay",
            "mpg123",
            )
        for candidate in preferred_players:
            if shutil.which(candidate) is not None:
                return candidate

        raise FileNotFoundError(
            "No supported audio player found. Install one of: mpv, ffmpeg, mpg123"
        )

    def _build_play_command(
        self,
        player: str,
        audio_path: Path,
        audio_device: str | None = None,
    ) -> list[str]:
        device = self.config.audio_device if audio_device is None else audio_device
        player_name = Path(player).name

        if player_name == "mpv":
            command = [player, "--no-video", "--really-quiet"]
            if device:
                if device == "pulse":
                    command.append("--ao=pulse")
                elif device.startswith("pulse/"):
                    command.extend(["--ao=pulse", f"--audio-device={device}"])
                else:
                    command.extend(["--ao=alsa", f"--audio-device=alsa/{device}"])
            command.append(str(audio_path))
            return command

        if player_name == "ffplay":
            # ffplay 通常会自动走系统默认 PulseAudio 输出
            return [player, "-nodisp", "-autoexit", "-loglevel", "error", str(audio_path)]

        if player_name == "aplay":
            command = [player]
            if device:
                command.extend(["-D", device])
            command.append(str(audio_path))
            return command

        if player_name == "mpg123":
            if device == "pulse" or (device and device.startswith("pulse/")):
                command = [player, "-q", "-o", "pulse"]
            else:
                command = [player, "-q", "-o", "alsa"]
                if device:
                    command.extend(["-a", device])
            command.append(str(audio_path))
            return command

        return [player, str(audio_path)]