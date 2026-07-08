from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from services.memory_service import MemoryService
from services.wake_word_service import WakeWordService


def _ts() -> str:
    now = time.time()
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)) + f".{int(now * 1000) % 1000:03d}"


def post_wake_event(keyword: str) -> bool:
    base_url = os.getenv("ASSISTANT_API_URL", "http://127.0.0.1:8765").rstrip("/")
    url = f"{base_url}/api/ui/wake_event"
    payload = json.dumps(
        {
            "keyword": keyword,
            "source": "wake_bridge",
        },
        ensure_ascii=False,
    ).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        print(f"[{_ts()}][wake_bridge] post wake event begin url={url} keyword={keyword}", flush=True)
        with urllib.request.urlopen(request, timeout=3) as response:
            body = response.read().decode("utf-8", errors="ignore")
    except (urllib.error.URLError, TimeoutError) as exc:
        print(f"[{_ts()}][wake_bridge] post wake event failed: {exc}", flush=True)
        return False
    print(f"[{_ts()}][wake_bridge] posted wake event keyword={keyword} response={body}", flush=True)
    return True


def kws_pause_remaining() -> float:
    pause_file = Path(os.getenv("KWS_PAUSE_FILE", "logs/kws_pause_until"))
    if not pause_file.exists():
        return 0.0
    try:
        pause_until = float(pause_file.read_text(encoding="utf-8").strip() or "0")
    except Exception:
        return 0.0
    return max(0.0, pause_until - time.time())


def sleep_while_paused() -> None:
    remaining = kws_pause_remaining()
    if remaining <= 0:
        return
    print(f"[{_ts()}][wake_bridge] paused by external request remaining_s={remaining:.1f}", flush=True)
    time.sleep(min(remaining, 30.0))


def main() -> None:
    memory = MemoryService()
    wake_service = WakeWordService(memory.wake_words)
    check_seconds = float(os.getenv("KWS_CHECK_SECONDS", "2.0"))
    cooldown_seconds = float(os.getenv("WAKE_EVENT_COOLDOWN_SECONDS", "1.5"))
    pause_seconds = float(os.getenv("WAKE_EVENT_PAUSE_SECONDS", "12"))
    release_delay_seconds = float(os.getenv("WAKE_EVENT_RELEASE_DELAY_SECONDS", "0.8"))
    last_event_at = 0.0

    print(
        f"[{_ts()}][wake_bridge] listening wake words={', '.join(wake_service.wake_words)} "
        f"check_seconds={check_seconds} release_delay_seconds={release_delay_seconds} "
        f"pause_seconds={pause_seconds}",
        flush=True,
    )
    while True:
        sleep_while_paused()
        try:
            print(f"[{_ts()}][wake_bridge] wait_for_wake begin", flush=True)
            keyword = wake_service.wait_for_wake(timeout_seconds=check_seconds)
            print(f"[{_ts()}][wake_bridge] wait_for_wake returned keyword={keyword or ''}", flush=True)
        except Exception as exc:
            print(f"[{_ts()}][wake_bridge] wake listen failed: {exc}", flush=True)
            time.sleep(1.0)
            continue

        if not keyword:
            continue

        now = time.time()
        if now - last_event_at < cooldown_seconds:
            print(f"[{_ts()}][wake_bridge] ignored wake event in cooldown keyword={keyword}", flush=True)
            continue
        last_event_at = now
        print(f"[{_ts()}][wake_bridge] wake detected keyword={keyword}", flush=True)
        if release_delay_seconds > 0:
            print(
                f"[{_ts()}][wake_bridge] wait {release_delay_seconds:.1f}s for microphone release before notifying Qt",
                flush=True,
            )
            time.sleep(release_delay_seconds)
        posted = post_wake_event(keyword)
        if posted and pause_seconds > 0:
            print(
                f"[{_ts()}][wake_bridge] pause KWS for {pause_seconds:.1f}s to let Qt record",
                flush=True,
            )
            time.sleep(pause_seconds)
            print(f"[{_ts()}][wake_bridge] pause done; KWS can resume", flush=True)


if __name__ == "__main__":
    main()
