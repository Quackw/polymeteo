#!/bin/zsh
# ARCH_TAG: live
# ARCH_ROLE: canonical live launcher for the weather bot runtime.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON_BIN="${POLYMETEO_PYTHON_BIN:-python3}"
DATA_DIR="${POLYMETEO_DATA_DIR:-$ROOT_DIR/data}"
LOG_DIR="${POLYMETEO_LOG_DIR:-$ROOT_DIR/logs}"
RUNTIME_DIR="${POLYMETEO_RUNTIME_DIR:-$ROOT_DIR/runtime}"

mkdir -p "$DATA_DIR" "$LOG_DIR" "$RUNTIME_DIR"
cd "$ROOT_DIR"

exec env PYTHONUNBUFFERED=1 "$PYTHON_BIN" -u "$ROOT_DIR/polymeteo_unified.py"
