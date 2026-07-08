#!/usr/bin/env bash
set -euo pipefail

cd /home/elf/home_ai_assistant

if [[ -f scripts/env_xfyun.sh ]]; then
  # shellcheck disable=SC1091
  source scripts/env_xfyun.sh
fi

export ASSISTANT_API_URL="${ASSISTANT_API_URL:-http://127.0.0.1:8765}"
export ASR_AUDIO_DEVICE="${ASR_AUDIO_DEVICE:-plughw:CARD=Audio,DEV=0}"
export KWS_AUDIO_DEVICE="${KWS_AUDIO_DEVICE:-${ASR_AUDIO_DEVICE}}"
export KWS_MODEL_DIR="${KWS_MODEL_DIR:-/home/elf/home_ai_assistant/models/sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01}"
export KWS_KEYWORDS_SCORE="${KWS_KEYWORDS_SCORE:-2.0}"
export KWS_KEYWORDS_THRESHOLD="${KWS_KEYWORDS_THRESHOLD:-0.2}"
export KWS_NUM_THREADS="${KWS_NUM_THREADS:-2}"
export KWS_AUTO_VARIANTS="${KWS_AUTO_VARIANTS:-1}"
export KWS_CHECK_SECONDS="${KWS_CHECK_SECONDS:-8.0}"
export KWS_PAUSE_FILE="${KWS_PAUSE_FILE:-logs/kws_pause_until}"
export WAKE_EVENT_COOLDOWN_SECONDS="${WAKE_EVENT_COOLDOWN_SECONDS:-1.5}"
export WAKE_EVENT_RELEASE_DELAY_SECONDS="${WAKE_EVENT_RELEASE_DELAY_SECONDS:-0.8}"
export WAKE_EVENT_PAUSE_SECONDS="${WAKE_EVENT_PAUSE_SECONDS:-12}"

source .venv/bin/activate
python wake_bridge.py
