#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

python_bin="${POLYMETEO_PYTHON_BIN:-/Users/mac/miniforge3/bin/python3}"
if [[ ! -x "$python_bin" ]]; then
  python_bin="${POLYMETEO_PYTHON_BIN:-python3}"
fi

"$python_bin" -m pytest \
  tests/test_thermal_core_live_micro_runner_safety.py \
  tests/test_weather_brain_telegram_gate_audit.py \
  tests/test_weather_brain_pre_flip_telegram_watcher.py \
  tests/test_weather_brain_strict_paper_telegram_watcher.py
