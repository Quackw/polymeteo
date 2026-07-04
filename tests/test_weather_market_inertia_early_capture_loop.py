from __future__ import annotations

from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "weather_market_inertia_early_capture_loop.sh"


def script_text() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def test_early_capture_loop_is_read_only_by_design() -> None:
    text = script_text()

    assert "weather_market_inertia_daytime_trigger.sh" in text
    assert "never enables live/TG/risk" in text
    assert "never places orders" in text
    assert "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_INTERVAL_SEC" in text
    assert "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_MAX_RUNS" in text


def test_early_capture_loop_has_load_guard_and_finite_default() -> None:
    text = script_text()

    assert 'INTERVAL_DEFAULT="600"' in text
    assert 'MAX_RUNS_DEFAULT="36"' in text
    assert 'MAX_LOAD_DEFAULT="2.00"' in text
    assert 'MAX_RUNS="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_MAX_RUNS:-${MAX_RUNS_DEFAULT}}"' in text
    assert 'MAX_LOAD_1M="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_MAX_LOAD_1M:-${MAX_LOAD_DEFAULT}}"' in text
    assert "os.getloadavg()" in text
    assert "skipped_high_load" in text


def test_early_capture_loop_keeps_operator_control() -> None:
    text = script_text()

    assert "systemctl" not in text
    assert "crontab" not in text
    assert "telegram" not in text.lower()
    assert "POLYMETEO_LIVE_TRADING_ENABLED" not in text


def test_early_capture_loop_has_operator_asian_preopen_profile() -> None:
    text = script_text()

    assert 'PROFILE="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_PROFILE:-default}"' in text
    assert 'if [[ "${PROFILE}" == "asian_preopen" ]]; then' in text
    assert 'INTERVAL_DEFAULT="180"' in text
    assert 'MAX_RUNS_DEFAULT="130"' in text
    assert 'MAX_LOAD_DEFAULT="2.75"' in text
    assert 'RUNNER_MODE_DEFAULT="${POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE:-fast_quote}"' in text
    assert 'export POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE="${RUNNER_MODE_DEFAULT}"' in text
    assert "profile=${PROFILE}" in text


def test_early_capture_loop_has_dry_run_before_trigger_loop() -> None:
    text = script_text()

    assert 'DRY_RUN="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_DRY_RUN:-0}"' in text
    assert 'READINESS_JSON="${ROOT_DIR}/reports/analysis/weather_market_inertia_preopen_readiness_board.json"' in text
    assert 'if [[ "${DRY_RUN}" == "1" ]]; then' in text
    assert "dry_run=1 profile=${PROFILE}" in text
    assert "exit 0" in text
    assert text.index('if [[ "${DRY_RUN}" == "1" ]]; then') < text.index('mkdir -p "${LOG_DIR}"')
    assert text.index('if [[ "${DRY_RUN}" == "1" ]]; then') < text.index("while [[")


def test_early_capture_loop_blocks_asian_preopen_real_run_without_readiness() -> None:
    text = script_text()

    dry_run = 'if [[ "${DRY_RUN}" == "1" ]]; then'
    guard_call = "weather_market_inertia_preopen_readiness_board.py"
    mkdir = 'mkdir -p "${LOG_DIR}"'

    assert guard_call in text
    assert "real_run_allowed_now" in text
    assert "launch_guard_blocked" in text
    assert "raise SystemExit(2)" in text
    assert text.index(dry_run) < text.index(guard_call)
    assert text.index(guard_call) < text.index(mkdir)
