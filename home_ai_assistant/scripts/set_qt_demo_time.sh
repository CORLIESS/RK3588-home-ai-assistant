#!/usr/bin/env bash
set -euo pipefail

DEMO_TIME_FILE="${QT_DEMO_TIME_FILE:-/tmp/rk3588_demo_time}"

if [[ "${1:-}" == "--clear" || "${1:-}" == "clear" || "${1:-}" == "real" ]]; then
  : > "$DEMO_TIME_FILE"
  echo "Qt demo time cleared. Standby clock will use system time."
  exit 0
fi

if [[ $# -lt 1 ]]; then
  cat <<'USAGE'
Usage:
  bash scripts/set_qt_demo_time.sh 06:30
  bash scripts/set_qt_demo_time.sh 21:15
  bash scripts/set_qt_demo_time.sh "2026-07-08 21:15"
  bash scripts/set_qt_demo_time.sh --clear

Qt reads /tmp/rk3588_demo_time every second. This does not change system time.
USAGE
  exit 1
fi

printf '%s\n' "$*" > "$DEMO_TIME_FILE"
echo "Qt demo time set to: $*"
