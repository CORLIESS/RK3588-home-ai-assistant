from __future__ import annotations

import audioop
import os
import subprocess
import time
import wave
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from glob import glob
from pathlib import Path


def _ts() -> str:
    now = time.time()
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)) + f".{int(now * 1000) % 1000:03d}"


def _audio_device_users() -> str:
    snd_paths = glob("/dev/snd/*")
    commands = [
        ["fuser", "-v", *snd_paths] if snd_paths else [],
        ["lsof", "/dev/snd"],
    ]
    for command in commands:
        if not command:
            continue
        try:
            completed = subprocess.run(
                command,
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=2,
            )
        except Exception:
            continue
        output = (completed.stdout + completed.stderr).strip()
        if output:
            return output
    return "no /dev/snd users reported by fuser/lsof"


@dataclass(frozen=True)
class AudioRecorderConfig:
    device: str = os.getenv("ASR_AUDIO_DEVICE", "plughw:4,0")
    sample_rate: int = int(os.getenv("ASR_SAMPLE_RATE", "48000"))
    channels: int = int(os.getenv("ASR_CHANNELS", "1"))
    seconds: int = int(os.getenv("ASR_RECORD_SECONDS", "8"))
    sample_format: str = os.getenv("ASR_SAMPLE_FORMAT", "S16_LE")
    file_type: str = os.getenv("ASR_AUDIO_FILE_TYPE", "wav")
    buffer_time_us: int = int(os.getenv("ASR_BUFFER_TIME_US", "50000"))
    period_time_us: int = int(os.getenv("ASR_PERIOD_TIME_US", "10000"))


class AudioRecorder:
    """Small wrapper around ALSA arecord for RK3588 Ubuntu deployments."""

    def __init__(self, config: AudioRecorderConfig | None = None) -> None:
        self.config = config or AudioRecorderConfig()

    def record(self, output_path: str | Path, seconds: int | None = None) -> Path:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)

        duration = seconds if seconds is not None else self.config.seconds
        command = [
            "arecord",
            "-D",
            self.config.device,
            "-f",
            self.config.sample_format,
            "-r",
            str(self.config.sample_rate),
            "-c",
            str(self.config.channels),
            "--buffer-time",
            str(self.config.buffer_time_us),
            "--period-time",
            str(self.config.period_time_us),
            "-d",
            str(duration),
            "-t",
            self.config.file_type,
            str(target),
        ]

        print(
            f"[{_ts()}][AUDIO] record fixed start device={self.config.device} "
            f"seconds={duration} command={' '.join(command)}",
            flush=True,
        )
        completed = subprocess.run(
            command,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if completed.returncode != 0:
            print(f"[{_ts()}][AUDIO] arecord fixed failed users:\n{_audio_device_users()}", flush=True)
            raise RuntimeError(
                "arecord failed: "
                + (completed.stderr.strip() or completed.stdout.strip() or "unknown error")
            )

        if not target.exists() or target.stat().st_size == 0:
            raise RuntimeError(f"recording was not created: {target}")

        return target

    def record_until_silence(
        self,
        output_path: str | Path,
        max_seconds: float | None = None,
        min_seconds: float | None = None,
        silence_seconds: float | None = None,
        start_rms: int | None = None,
        silence_rms: int | None = None,
        chunk_seconds: float | None = None,
        pre_roll_seconds: float | None = None,
        on_audio_chunk: Callable[[bytes, int, int], None] | None = None,
    ) -> Path | None:
        if self.config.sample_format != "S16_LE":
            raise ValueError("record_until_silence currently supports S16_LE only")

        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)

        max_seconds = max_seconds or float(os.getenv("COMMAND_MAX_SECONDS", str(self.config.seconds)))
        min_seconds = min_seconds or float(os.getenv("COMMAND_MIN_SECONDS", "0.8"))
        silence_seconds = silence_seconds or float(os.getenv("COMMAND_SILENCE_SECONDS", "0.65"))
        start_rms = start_rms or int(os.getenv("COMMAND_START_RMS", "300"))
        silence_rms = silence_rms or int(os.getenv("COMMAND_SILENCE_RMS", "600"))
        chunk_seconds = chunk_seconds or float(os.getenv("COMMAND_CHUNK_SECONDS", "0.03"))
        pre_roll_seconds = pre_roll_seconds or float(os.getenv("COMMAND_PRE_ROLL_SECONDS", "0.25"))
        stream_all_chunks = (
            on_audio_chunk is not None
            and os.getenv("COMMAND_STREAM_ALL_CHUNKS", "0") in {"1", "true", "True"}
        )

        bytes_per_sample = 2
        chunk_bytes = int(
            self.config.sample_rate
            * self.config.channels
            * bytes_per_sample
            * chunk_seconds
        )
        chunk_bytes = max(chunk_bytes, 1600)
        frames: list[bytes] = []
        pre_roll_chunks = max(1, int(pre_roll_seconds / chunk_seconds))
        pre_roll: deque[bytes] = deque(maxlen=pre_roll_chunks)
        speech_started = False
        speech_start_at = 0.0
        last_voice_at = 0.0
        start_at = time.time()
        max_rms = 0
        chunk_count = 0
        timed_out_without_speech = False
        recording_ready_printed = False

        command = [
            "arecord",
            "-D",
            self.config.device,
            "-f",
            self.config.sample_format,
            "-r",
            str(self.config.sample_rate),
            "-c",
            str(self.config.channels),
            "--buffer-time",
            str(self.config.buffer_time_us),
            "--period-time",
            str(self.config.period_time_us),
            "-t",
            "raw",
            "-q",
        ]

        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        print(
            f"[{_ts()}][AUDIO] arecord command start pid={process.pid} "
            f"device={self.config.device} sample_rate={self.config.sample_rate} "
            f"channels={self.config.channels} chunk_seconds={chunk_seconds} "
            f"max_seconds={max_seconds} command={' '.join(command)}",
            flush=True,
        )
        try:
            if process.stdout is None:
                raise RuntimeError("failed to open arecord stdout")

            while True:
                chunk = process.stdout.read(chunk_bytes)
                if not chunk:
                    stderr = (
                        process.stderr.read().decode("utf-8", errors="ignore")
                        if process.stderr
                        else ""
                    )
                    print(
                        f"[{_ts()}][AUDIO] arecord stopped before/while reading pid={process.pid} "
                        f"returncode={process.poll()} stderr={stderr.strip()}",
                        flush=True,
                    )
                    print(f"[{_ts()}][AUDIO] /dev/snd users:\n{_audio_device_users()}", flush=True)
                    raise RuntimeError(
                        "arecord stopped while recording command: " + stderr.strip()
                    )

                now = time.time()
                if not recording_ready_printed:
                    print("录音已开始，请说话。")
                    print(f"[{_ts()}][AUDIO] first chunk received")
                    print(f"[TIMING] arecord_first_chunk_ms={(now - start_at) * 1000:.0f}")
                    recording_ready_printed = True
                rms = audioop.rms(chunk, bytes_per_sample)
                elapsed = now - start_at
                max_rms = max(max_rms, rms)
                chunk_count += 1

                if stream_all_chunks:
                    on_audio_chunk(chunk, self.config.sample_rate, self.config.channels)

                if rms >= start_rms:
                    if not speech_started:
                        speech_started = True
                        speech_start_at = now
                        frames.extend(pre_roll)
                        print(
                            f"[AUDIO] speech_started elapsed_ms={elapsed * 1000:.0f} "
                            f"rms={rms} start_rms={start_rms}"
                        )
                        if on_audio_chunk is not None and not stream_all_chunks:
                            for pre_roll_chunk in pre_roll:
                                on_audio_chunk(
                                    pre_roll_chunk,
                                    self.config.sample_rate,
                                    self.config.channels,
                                )
                    last_voice_at = now
                elif speech_started and rms >= silence_rms:
                    last_voice_at = now

                if speech_started:
                    frames.append(chunk)
                    if on_audio_chunk is not None and not stream_all_chunks:
                        on_audio_chunk(chunk, self.config.sample_rate, self.config.channels)
                    spoke_for = now - speech_start_at
                    quiet_for = now - last_voice_at
                    if spoke_for >= min_seconds and quiet_for >= silence_seconds:
                        break
                elif elapsed >= max_seconds:
                    timed_out_without_speech = True
                    break
                else:
                    pre_roll.append(chunk)

                if elapsed >= max_seconds:
                    break
        finally:
            print(f"[{_ts()}][AUDIO] terminating command arecord pid={process.pid}", flush=True)
            process.terminate()
            try:
                process.wait(timeout=1)
                print(
                    f"[{_ts()}][AUDIO] command arecord exited pid={process.pid} "
                    f"returncode={process.returncode}",
                    flush=True,
                )
            except subprocess.TimeoutExpired:
                print(f"[{_ts()}][AUDIO] command arecord did not exit; killing pid={process.pid}", flush=True)
                process.kill()
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
                print(
                    f"[{_ts()}][AUDIO] command arecord killed pid={process.pid} "
                    f"returncode={process.returncode}",
                    flush=True,
                )

        print(
            f"[AUDIO] record_done speech_started={speech_started} "
            f"max_rms={max_rms} chunks={chunk_count} "
            f"start_rms={start_rms} silence_rms={silence_rms}"
        )

        if not frames:
            print(
                f"[AUDIO] no_valid_speech max_rms={max_rms} chunks={chunk_count} "
                f"start_rms={start_rms} silence_rms={silence_rms}"
            )
            return None

        self._write_wav(target, b"".join(frames))
        if not target.exists() or target.stat().st_size == 0:
            raise RuntimeError(f"recording was not created: {target}")
        return target

    def _write_wav(self, target: Path, raw_audio: bytes) -> None:
        with wave.open(str(target), "wb") as wav:
            wav.setnchannels(self.config.channels)
            wav.setsampwidth(2)
            wav.setframerate(self.config.sample_rate)
            wav.writeframes(raw_audio)
