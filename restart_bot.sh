#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

"$SCRIPT_DIR/stop_bot.sh" || true
sleep 2
"$SCRIPT_DIR/run_bot.sh"
