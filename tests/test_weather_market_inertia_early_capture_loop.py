from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "weather_market_inertia_early_capture_loop.sh"


def script_text() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def test_early_capture_loop_is_read_only_by_design() -> None:
    text = script_text()

    assert "weather_market_inertia_daytime_trigger.sh" in text
    assert "never enables live/TG/risk" in text
    assert "never places orders" in text
    assert 'CODE_ROOT="${POLYMETEO_MARKET_INERTIA_ROOT_DIR:-/opt/polymeteo_releases/current}"' in text
    assert 'PERSISTENT_ROOT="${POLYMETEO_PERSISTENT_ROOT:-${POLYMETEO_MARKET_INERTIA_ROOT_DIR:-/opt/polymeteo_executor}}"' in text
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
    assert "asian_preopen)" in text
    assert 'if [[ "${PREOPEN_PROFILE}" == "1" ]]; then' in text
    assert 'INTERVAL_DEFAULT="300"' in text
    assert 'MAX_RUNS_DEFAULT="72"' in text
    assert 'MAX_LOAD_DEFAULT="1.75"' in text
    assert 'RUNNER_MODE_DEFAULT="${POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE:-fast_quote}"' in text
    assert 'export POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE="${RUNNER_MODE_DEFAULT}"' in text
    assert "profile=${PROFILE}" in text


def test_early_capture_loop_has_dry_run_before_trigger_loop() -> None:
    text = script_text()

    assert 'DRY_RUN="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_DRY_RUN:-0}"' in text
    assert 'READINESS_JSON="${CODE_ROOT}/reports/analysis/weather_market_inertia_preopen_readiness_board.json"' in text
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
    assert "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_WAIT_UNTIL_READY" in text
    assert "wait_until_ready=1" in text
    assert "raise SystemExit(2)" in text
    assert text.index(dry_run) < text.index(guard_call)
    assert text.index(guard_call) < text.index(mkdir)


def test_early_capture_loop_runtime_block_happens_before_log_creation(tmp_path: Path) -> None:
    scripts_dir = tmp_path / "scripts"
    reports_dir = tmp_path / "reports" / "analysis"
    scripts_dir.mkdir(parents=True)
    reports_dir.mkdir(parents=True)
    readiness_json = reports_dir / "weather_market_inertia_preopen_readiness_board.json"
    readiness_script = scripts_dir / "weather_market_inertia_preopen_readiness_board.py"
    readiness_script.write_text(
        "\n".join(
            [
                "import json",
                "from pathlib import Path",
                f"path = Path({str(readiness_json)!r})",
                "path.write_text(json.dumps({'summary': {'launch_guard_status': 'too_early_wait', 'real_run_allowed_now': False}}), encoding='utf-8')",
            ]
        ),
        encoding="utf-8",
    )

    env = {
        **os.environ,
        "POLYMETEO_MARKET_INERTIA_ROOT_DIR": str(tmp_path),
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_PROFILE": "asian_preopen",
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_DRY_RUN": "0",
    }
    result = subprocess.run(["bash", str(SCRIPT)], env=env, text=True, capture_output=True, check=False)

    assert result.returncode == 2
    assert "launch_guard_blocked status=too_early_wait" in result.stdout
    assert not (tmp_path / "logs").exists()
    assert json.loads(readiness_json.read_text(encoding="utf-8"))["summary"]["real_run_allowed_now"] is False


def test_early_capture_loop_runtime_allowed_path_runs_bounded_trigger(tmp_path: Path) -> None:
    scripts_dir = tmp_path / "scripts"
    reports_dir = tmp_path / "reports" / "analysis"
    scripts_dir.mkdir(parents=True)
    reports_dir.mkdir(parents=True)
    readiness_json = reports_dir / "weather_market_inertia_preopen_readiness_board.json"
    (scripts_dir / "weather_market_inertia_preopen_readiness_board.py").write_text(
        "\n".join(
            [
                "import json",
                "from pathlib import Path",
                f"path = Path({str(readiness_json)!r})",
                "path.write_text(json.dumps({'summary': {'launch_guard_status': 'ready_for_real_read_only_run', 'real_run_allowed_now': True}}), encoding='utf-8')",
            ]
        ),
        encoding="utf-8",
    )
    trigger_log = tmp_path / "trigger_called.txt"
    trigger = scripts_dir / "weather_market_inertia_daytime_trigger.sh"
    trigger.write_text(f"#!/usr/bin/env bash\necho trigger_called >> {str(trigger_log)!r}\n", encoding="utf-8")
    trigger.chmod(0o755)

    env = {
        **os.environ,
        "POLYMETEO_MARKET_INERTIA_ROOT_DIR": str(tmp_path),
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_PROFILE": "asian_preopen",
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_DRY_RUN": "0",
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_MAX_RUNS": "1",
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_INTERVAL_SEC": "0",
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_MAX_LOAD_1M": "9999",
    }
    result = subprocess.run(["bash", str(SCRIPT)], env=env, text=True, capture_output=True, check=False)

    assert result.returncode == 0
    assert "launch_guard_ok status=ready_for_real_read_only_run" in result.stdout
    assert trigger_log.read_text(encoding="utf-8").strip() == "trigger_called"
    loop_log = tmp_path / "logs" / "weather_market_inertia_early_capture_loop.log"
    text = loop_log.read_text(encoding="utf-8")
    assert "market_inertia_early_capture_loop start profile=asian_preopen" in text
    assert "run=1 trigger_done" in text
    assert "market_inertia_early_capture_loop done runs=1" in text


def test_early_capture_loop_refreshes_timing_board_after_trigger_done(tmp_path: Path) -> None:
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir(parents=True)
    trigger_log = tmp_path / "trigger_called.txt"
    timing_log = tmp_path / "timing_called.txt"
    trigger = scripts_dir / "weather_market_inertia_daytime_trigger.sh"
    trigger.write_text(f"#!/usr/bin/env bash\necho trigger_called >> {str(trigger_log)!r}\n", encoding="utf-8")
    trigger.chmod(0o755)
    timing = scripts_dir / "weather_market_inertia_capture_timing_board.py"
    timing.write_text(
        "\n".join(
            [
                "from pathlib import Path",
                f"Path({str(timing_log)!r}).write_text('timing_called\\n', encoding='utf-8')",
            ]
        ),
        encoding="utf-8",
    )

    env = {
        **os.environ,
        "POLYMETEO_MARKET_INERTIA_ROOT_DIR": str(tmp_path),
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_DRY_RUN": "0",
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_MAX_RUNS": "1",
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_INTERVAL_SEC": "0",
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_MAX_LOAD_1M": "9999",
    }
    result = subprocess.run(["bash", str(SCRIPT)], env=env, text=True, capture_output=True, check=False)

    assert result.returncode == 0
    assert trigger_log.read_text(encoding="utf-8").strip() == "trigger_called"
    assert timing_log.read_text(encoding="utf-8").strip() == "timing_called"
    text = (tmp_path / "logs" / "weather_market_inertia_early_capture_loop.log").read_text(encoding="utf-8")
    assert text.index("run=1 trigger_done") < text.index("run=1 timing_refresh_done")


def test_early_capture_loop_waits_until_guard_allows_run(tmp_path: Path) -> None:
    scripts_dir = tmp_path / "scripts"
    reports_dir = tmp_path / "reports" / "analysis"
    scripts_dir.mkdir(parents=True)
    reports_dir.mkdir(parents=True)
    readiness_json = reports_dir / "weather_market_inertia_preopen_readiness_board.json"
    guard_count = tmp_path / "guard_count.txt"
    (scripts_dir / "weather_market_inertia_preopen_readiness_board.py").write_text(
        "\n".join(
            [
                "import json",
                "from pathlib import Path",
                f"path = Path({str(readiness_json)!r})",
                f"count_path = Path({str(guard_count)!r})",
                "count = int(count_path.read_text() or '0') if count_path.exists() else 0",
                "count_path.write_text(str(count + 1))",
                "allowed = count >= 1",
                "status = 'ready_for_real_read_only_run' if allowed else 'too_early_wait'",
                "path.write_text(json.dumps({'summary': {'launch_guard_status': status, 'real_run_allowed_now': allowed, 'seconds_until_recommended_start': 0}}), encoding='utf-8')",
            ]
        ),
        encoding="utf-8",
    )
    trigger_log = tmp_path / "trigger_called.txt"
    trigger = scripts_dir / "weather_market_inertia_daytime_trigger.sh"
    trigger.write_text(f"#!/usr/bin/env bash\necho trigger_called >> {str(trigger_log)!r}\n", encoding="utf-8")
    trigger.chmod(0o755)

    env = {
        **os.environ,
        "POLYMETEO_MARKET_INERTIA_ROOT_DIR": str(tmp_path),
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_PROFILE": "asian_preopen",
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_DRY_RUN": "0",
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_WAIT_UNTIL_READY": "1",
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_GUARD_CHECK_SEC": "0",
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_MAX_RUNS": "1",
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_INTERVAL_SEC": "0",
        "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_MAX_LOAD_1M": "9999",
    }
    result = subprocess.run(["bash", str(SCRIPT)], env=env, text=True, capture_output=True, check=False)

    assert result.returncode == 0
    assert "launch_guard_blocked status=too_early_wait" in result.stdout
    assert "wait_until_ready=1 sleep=0s" in result.stdout
    assert "launch_guard_ok status=ready_for_real_read_only_run" in result.stdout
    assert trigger_log.read_text(encoding="utf-8").strip() == "trigger_called"
