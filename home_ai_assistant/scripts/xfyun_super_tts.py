from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import ssl
import shutil
import subprocess
import time
from email.utils import formatdate
from pathlib import Path
from urllib.parse import quote, urlencode, urlparse


DEFAULT_URL = "wss://cbm01.cn-huabei-1.xf-yun.com/v1/private/mcd9m97e6"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="iFlytek super smart TTS")
    parser.add_argument("--text", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--url", default=os.getenv("XF_SUPER_TTS_URL", DEFAULT_URL))
    parser.add_argument("--app-id", default=os.getenv("XF_APPID", ""))
    parser.add_argument("--api-key", default=os.getenv("XF_API_KEY", ""))
    parser.add_argument("--api-secret", default=os.getenv("XF_API_SECRET", ""))
    parser.add_argument("--voice", default=os.getenv("XF_SUPER_TTS_VOICE", "x5_lingxiaoxuan_flow"))
    parser.add_argument("--speed", type=int, default=int(os.getenv("XF_TTS_SPEED", "50")))
    parser.add_argument("--volume", type=int, default=int(os.getenv("XF_TTS_VOLUME", "70")))
    parser.add_argument("--pitch", type=int, default=int(os.getenv("XF_TTS_PITCH", "50")))
    parser.add_argument("--oral-level", default=os.getenv("XF_SUPER_TTS_ORAL_LEVEL", "mid"))
    parser.add_argument("--spark-assist", type=int, default=int(os.getenv("XF_SUPER_TTS_SPARK_ASSIST", "1")))
    parser.add_argument("--play-while-receiving", action="store_true")
    parser.add_argument("--player", default=os.getenv("TTS_PLAYER", "mpg123"))
    parser.add_argument("--audio-device", default=os.getenv("TTS_AUDIO_DEVICE", ""))
    return parser.parse_args()


def build_auth_request(
    request_url: str, api_key: str, api_secret: str
) -> tuple[str, list[str]]:
    parsed = urlparse(request_url)
    date = formatdate(timeval=time.time(), localtime=False, usegmt=True)
    signature_origin = f"host: {parsed.netloc}\ndate: {date}\nGET {parsed.path} HTTP/1.1"
    signature_sha = hmac.new(
        api_secret.encode("utf-8"),
        signature_origin.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).digest()
    signature = base64.b64encode(signature_sha).decode("utf-8")
    authorization_origin = (
        f'api_key="{api_key}", algorithm="hmac-sha256", '
        f'headers="host date request-line", signature="{signature}"'
    )
    authorization = base64.b64encode(authorization_origin.encode("utf-8")).decode("utf-8")
    auth_url = request_url + "?" + urlencode(
        {
            "host": parsed.netloc,
            "date": date,
            "authorization": authorization,
        },
        quote_via=quote,
    )
    return auth_url, [f"Date: {date}", f"X-Date: {date}"]


def audio_devices(primary: str) -> list[str]:
    devices: list[str] = []
    for item in [primary, *os.getenv("TTS_FALLBACK_AUDIO_DEVICES", "").split(",")]:
        item = item.strip()
        if item and item not in devices:
            devices.append(item)
    return devices or [""]


def build_player_command(player: str, audio_device: str, source: str = "-") -> list[str]:
    if shutil.which(player) is None:
        raise FileNotFoundError(f"TTS player not found: {player}")
    name = Path(player).name
    if name == "mpg123":
        command = [player, "-q", "-o", "alsa"]
        if audio_device:
            command.extend(["-a", audio_device])
        command.append(source)
        return command
    if name == "mpv":
        command = [player, "--no-video", "--really-quiet"]
        if audio_device:
            if audio_device.startswith("pulse/"):
                command.append(f"--audio-device={audio_device}")
            else:
                command.extend(["--ao=alsa", f"--audio-device=alsa/{audio_device}"])
        command.append(source)
        return command
    if name == "ffplay":
        source_arg = "pipe:0" if source == "-" else source
        return [player, "-nodisp", "-autoexit", "-loglevel", "error", "-i", source_arg]
    raise ValueError("Streaming TTS playback supports mpg123, mpv or ffplay")


def play_saved_audio(player: str, audio_path: Path, devices: list[str]) -> None:
    errors: list[str] = []
    for device in devices:
        command = build_player_command(player, device, str(audio_path))
        print(
            f"[TTS] replay saved audio player={Path(player).name} device={device or 'default'}",
            flush=True,
        )
        completed = subprocess.run(
            command,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
        )
        if completed.returncode == 0:
            return
        detail = completed.stderr.strip() or completed.stdout.strip() or "unknown error"
        errors.append(f"device={device or 'default'} error={detail}")
        print(f"[TTS] replay failed on {device or 'default'}: {detail}", flush=True)
    raise RuntimeError("TTS streaming player failed and replay fallback failed: " + " | ".join(errors))


def main() -> None:
    args = parse_args()
    if not args.app_id or not args.api_key or not args.api_secret:
        raise RuntimeError(
            "Missing iFlytek credentials. Set XF_APPID, XF_API_KEY and XF_API_SECRET."
        )

    try:
        import websocket
    except ImportError as exc:
        raise RuntimeError("Missing dependency. Run: pip install websocket-client") from exc

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "header": {
            "app_id": args.app_id,
            "status": 2,
        },
        "parameter": {
            "oral": {
                "oral_level": args.oral_level,
                "spark_assist": args.spark_assist,
            },
            "tts": {
                "vcn": args.voice,
                "speed": args.speed,
                "volume": args.volume,
                "pitch": args.pitch,
                "bgs": 0,
                "reg": 0,
                "rdn": 0,
                "rhy": 0,
                "audio": {
                    "encoding": "lame",
                    "sample_rate": 24000,
                    "channels": 1,
                    "bit_depth": 16,
                    "frame_size": 0,
                },
            },
        },
        "payload": {
            "text": {
                "encoding": "utf8",
                "compress": "raw",
                "format": "plain",
                "status": 2,
                "seq": 0,
                "text": base64.b64encode(args.text.encode("utf-8")).decode("utf-8"),
            },
        },
    }

    audio_chunks: list[bytes] = []
    player_process: subprocess.Popen | None = None
    player_device = ""
    fallback_devices = audio_devices(args.audio_device)
    first_audio_at: float | None = None
    started_at = time.perf_counter()
    if args.play_while_receiving:
        player_device = fallback_devices[0]
        print(
            f"[TTS] streaming play command player={Path(args.player).name} device={player_device or 'default'}",
            flush=True,
        )
        player_process = subprocess.Popen(
            build_player_command(args.player, player_device),
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    auth_url, auth_headers = build_auth_request(args.url, args.api_key, args.api_secret)
    ws = websocket.create_connection(
        auth_url,
        header=auth_headers,
        sslopt={"cert_reqs": ssl.CERT_NONE},
        timeout=20,
    )
    try:
        ws.send(json.dumps(payload, ensure_ascii=False))
        while True:
            raw = ws.recv()
            message = json.loads(raw)
            header = message.get("header") or {}
            code = header.get("code", 0)
            if code != 0:
                raise RuntimeError(f"iFlytek super TTS failed: {message}")

            audio = ((message.get("payload") or {}).get("audio") or {})
            chunk = audio.get("audio")
            if chunk:
                decoded = base64.b64decode(chunk)
                if first_audio_at is None:
                    first_audio_at = time.perf_counter()
                    print(f"[TIMING] tts_first_audio_ms={(first_audio_at - started_at) * 1000:.0f}", flush=True)
                audio_chunks.append(decoded)
                if player_process is not None and player_process.stdin is not None:
                    player_process.stdin.write(decoded)
                    player_process.stdin.flush()

            if header.get("status") == 2 or audio.get("status") == 2:
                break
    finally:
        ws.close()
        if player_process is not None and player_process.stdin is not None:
            player_process.stdin.close()

    if not audio_chunks:
        raise RuntimeError("iFlytek super TTS returned empty audio")
    output.write_bytes(b"".join(audio_chunks))
    if player_process is not None:
        try:
            player_process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            player_process.kill()
            raise
        if player_process.returncode != 0:
            stderr = (
                player_process.stderr.read().decode("utf-8", errors="ignore")
                if player_process.stderr
                else ""
            )
            print(
                f"[TTS] streaming player failed on {player_device or 'default'}: {stderr.strip()}",
                flush=True,
            )
            play_saved_audio(args.player, output, fallback_devices[1:] or fallback_devices)
    print(f"iFlytek super TTS saved: {output}")


if __name__ == "__main__":
    main()
