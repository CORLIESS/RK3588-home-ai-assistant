from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import ssl
from datetime import datetime
from email.utils import formatdate
from pathlib import Path
from time import mktime
from urllib.parse import urlencode, urlparse


HOST_URL = "wss://tts-api.xfyun.cn/v2/tts"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="iFlytek online TTS")
    parser.add_argument("--text", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--app-id", default=os.getenv("XF_APPID", ""))
    parser.add_argument("--api-key", default=os.getenv("XF_API_KEY", ""))
    parser.add_argument("--api-secret", default=os.getenv("XF_API_SECRET", ""))
    parser.add_argument("--voice", default=os.getenv("XF_TTS_VOICE", "xiaoyan"))
    parser.add_argument("--speed", type=int, default=int(os.getenv("XF_TTS_SPEED", "50")))
    parser.add_argument("--volume", type=int, default=int(os.getenv("XF_TTS_VOLUME", "70")))
    parser.add_argument("--pitch", type=int, default=int(os.getenv("XF_TTS_PITCH", "50")))
    return parser.parse_args()


def build_auth_url(api_key: str, api_secret: str) -> str:
    parsed = urlparse(HOST_URL)
    date = formatdate(timeval=mktime(datetime.utcnow().timetuple()), localtime=False, usegmt=True)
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
    return HOST_URL + "?" + urlencode(
        {
            "authorization": authorization,
            "date": date,
            "host": parsed.netloc,
        }
    )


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
    auth_url = build_auth_url(args.api_key, args.api_secret)

    request_payload = {
        "common": {
            "app_id": args.app_id,
        },
        "business": {
            "aue": "lame",
            "sfl": 1,
            "auf": "audio/L16;rate=16000",
            "vcn": args.voice,
            "speed": args.speed,
            "volume": args.volume,
            "pitch": args.pitch,
            "tte": "UTF8",
        },
        "data": {
            "status": 2,
            "text": base64.b64encode(args.text.encode("utf-8")).decode("utf-8"),
        },
    }

    audio_chunks: list[bytes] = []
    ws = websocket.create_connection(auth_url, sslopt={"cert_reqs": ssl.CERT_NONE}, timeout=20)
    try:
        ws.send(json.dumps(request_payload, ensure_ascii=False))
        while True:
            raw = ws.recv()
            message = json.loads(raw)
            code = message.get("code", 0)
            if code != 0:
                raise RuntimeError(f"iFlytek TTS failed: {message}")
            data = message.get("data") or {}
            audio = data.get("audio")
            if audio:
                audio_chunks.append(base64.b64decode(audio))
            if data.get("status") == 2:
                break
    finally:
        ws.close()

    if not audio_chunks:
        raise RuntimeError("iFlytek TTS returned empty audio")
    output.write_bytes(b"".join(audio_chunks))
    print(f"iFlytek TTS saved: {output}")


if __name__ == "__main__":
    main()
