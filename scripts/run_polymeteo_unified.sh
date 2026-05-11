#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
exec python3 -u polymeteo_unified.py >> logs/bot_manual.log 2>&1
