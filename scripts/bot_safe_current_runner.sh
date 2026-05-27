#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

mkdir -p logs runtime
echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') safe_current_disabled_hard_stop" >> logs/bot_safe_current_supervisor.log
exit 0
