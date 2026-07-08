#!/usr/bin/env bash
set -euo pipefail

cd /home/elf/home_ai_assistant/third_party/llama.cpp

MODEL_PATH="${GEMMA_MODEL_PATH:-/home/elf/home_ai_assistant/models/gemma-3-1b-it-Q4_K_M.gguf}"
PORT="${LLAMA_PORT:-8080}"
CTX_SIZE="${LLAMA_CTX_SIZE:-2048}"
THREADS="${LLAMA_THREADS:-6}"

if [[ ! -f "$MODEL_PATH" ]]; then
  echo "Gemma model not found: $MODEL_PATH" >&2
  echo "Set GEMMA_MODEL_PATH to the GGUF file you uploaded." >&2
  exit 1
fi

./build/bin/llama-server \
  -m "$MODEL_PATH" \
  --host 0.0.0.0 \
  --port "$PORT" \
  -c "$CTX_SIZE" \
  -t "$THREADS"
