#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

bash "$SCRIPT_DIR/stop_bot.sh" || true
sleep 2
bash "$SCRIPT_DIR/run_bot.sh"
