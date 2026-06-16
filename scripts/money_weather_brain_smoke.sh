#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

python_bin="${POLYMETEO_PYTHON_BIN:-/Users/mac/miniforge3/bin/python3}"
if [[ ! -x "$python_bin" ]]; then
  python_bin="${POLYMETEO_PYTHON_BIN:-python3}"
fi

"$python_bin" -m pytest \
  tests/test_board_io.py \
  tests/test_vps_health_board.py \
  tests/test_weather_brain_city_entry_timing_board.py \
  tests/test_weather_brain_strict_paper_signal_board_gate_diagnostics.py \
  tests/test_weather_brain_strict_paper_signal_board_timing_allowed_diagnostics.py \
  tests/test_weather_brain_strict_paper_signal_board_timing_masked_diagnostics.py \
  tests/test_weather_brain_strict_paper_signal_board_source_review_diagnostics.py \
  tests/test_weather_brain_paper_trade_simulator_outcomes.py \
  tests/test_weather_brain_paper_trade_simulator_lanes.py \
  tests/test_weather_brain_paper_trade_simulator_focus_diagnostics.py \
  tests/test_weather_brain_paper_trade_simulator_soft_lane_diagnostics.py \
  tests/test_weather_brain_paper_trade_simulator_bucket_context_diagnostics.py \
  tests/test_weather_brain_paper_trade_simulator_summary_diagnostics.py \
  tests/test_weather_brain_missed_opportunity_closeout_board.py \
  tests/test_weather_brain_supported_closeout_diagnostic_board.py \
  tests/test_weather_brain_go_no_go_control_board_watchlist.py \
  tests/test_weather_brain_go_no_go_control_board_post_timing.py \
  tests/test_weather_brain_go_no_go_control_board_strict_flow.py \
  tests/test_weather_brain_go_no_go_control_board_quality_repairs.py \
  tests/test_weather_brain_soft_support_control_board.py
