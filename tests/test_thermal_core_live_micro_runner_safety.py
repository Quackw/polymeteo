from __future__ import annotations

from pathlib import Path


RUNNER = Path(__file__).resolve().parents[1] / "scripts" / "thermal_core_live_micro_runner.sh"


def runner_text() -> str:
    return RUNNER.read_text(encoding="utf-8")


def test_live_micro_runner_is_order_safe_by_default() -> None:
    text = runner_text()

    assert "export POLYMETEO_AUTO_BOT_ENABLED=false" in text
    assert "export POLYMETEO_AUTO_BOT_MODE=shadow" in text
    assert "export POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM=false" in text
    assert "export POLYMETEO_LIVE_TRADING_ENABLED=false" in text
    assert "export POLYMETEO_LIVE_TRADING_CONFIRM=" in text


def test_live_micro_runner_skips_legacy_early_alerts_by_default() -> None:
    text = runner_text()

    assert 'POLYMETEO_PRINTED_BUCKET_EARLY_ALERTS_ENABLED=false' in text
    assert 'POLYMETEO_UPPER_NO_EARLY_ALERTS_ENABLED=false' in text
    assert 'POLYMETEO_THERMAL_CORE_RUN_LEGACY_EARLY="${POLYMETEO_THERMAL_CORE_ALLOW_LEGACY_EARLY:-0}"' in text
    assert 'if [[ "$POLYMETEO_THERMAL_CORE_RUN_LEGACY_EARLY" == "1" ]]; then' in text
    assert "legacy_early_executors_skipped" in text


def test_live_micro_runner_keeps_strict_combined_alert_but_gates_auto_bot() -> None:
    text = runner_text()

    assert "scripts/thermal_core_upper_no_combined_live_candidate_audit.py" in text
    assert "scripts/thermal_core_upper_no_combined_candidate_alert.py" in text
    assert 'POLYMETEO_THERMAL_CORE_RUN_AUTO_BOT="${POLYMETEO_THERMAL_CORE_ALLOW_AUTO_BOT:-0}"' in text
    assert 'if [[ "$POLYMETEO_THERMAL_CORE_RUN_AUTO_BOT" == "1" ]]; then' in text
    assert "auto_trading_bot_skipped" in text


def test_live_micro_runner_wraps_steps_with_timeout() -> None:
    text = runner_text()

    assert 'step_timeout_sec="${POLYMETEO_THERMAL_CORE_STEP_TIMEOUT_SEC:-180}"' in text
    assert 'herbie_step_timeout_sec="${POLYMETEO_THERMAL_CORE_HERBIE_STEP_TIMEOUT_SEC:-900}"' in text
    assert 'herbie_refresh_interval_sec="${POLYMETEO_THERMAL_CORE_HERBIE_REFRESH_INTERVAL_SEC:-7200}"' in text
    assert 'herbie_load_wait_attempts="${POLYMETEO_THERMAL_CORE_HERBIE_LOAD_WAIT_ATTEMPTS:-3}"' in text
    assert 'herbie_load_wait_sleep_sec="${POLYMETEO_THERMAL_CORE_HERBIE_LOAD_WAIT_SLEEP_SEC:-60}"' in text
    assert 'printed_exit_monitor_refresh_interval_sec="${POLYMETEO_THERMAL_CORE_PRINTED_EXIT_MONITOR_REFRESH_INTERVAL_SEC:-300}"' in text
    assert 'upper_no_exit_monitor_refresh_interval_sec="${POLYMETEO_THERMAL_CORE_UPPER_NO_EXIT_MONITOR_REFRESH_INTERVAL_SEC:-300}"' in text
    assert 'bucket_flip_quote_capture_repair_refresh_interval_sec="${POLYMETEO_THERMAL_CORE_BUCKET_FLIP_QUOTE_CAPTURE_REPAIR_REFRESH_INTERVAL_SEC:-3600}"' in text
    assert 'forward_core_evidence_refresh_interval_sec="${POLYMETEO_THERMAL_CORE_FORWARD_CORE_EVIDENCE_REFRESH_INTERVAL_SEC:-21600}"' in text
    assert 'pre_signal_evidence_refresh_interval_sec="${POLYMETEO_THERMAL_CORE_PRE_SIGNAL_EVIDENCE_REFRESH_INTERVAL_SEC:-3600}"' in text
    assert 'weather_brain_intraday_replay_refresh_interval_sec="${POLYMETEO_WEATHER_BRAIN_INTRADAY_REPLAY_REFRESH_INTERVAL_SEC:-3600}"' in text
    assert 'weather_brain_consensus_shadow_refresh_interval_sec="${POLYMETEO_WEATHER_BRAIN_CONSENSUS_SHADOW_REFRESH_INTERVAL_SEC:-3600}"' in text
    assert 'runtime_artifact_rotation_refresh_interval_sec="${POLYMETEO_RUNTIME_ARTIFACT_ROTATION_REFRESH_INTERVAL_SEC:-3600}"' in text
    assert 'runtime_artifact_rotation_apply="${POLYMETEO_RUNTIME_ARTIFACT_ROTATION_APPLY:-1}"' in text
    assert 'herbie_max_load_per_cpu="${POLYMETEO_THERMAL_CORE_HERBIE_MAX_LOAD_PER_CPU:-1.75}"' in text
    assert 'herbie_active_window_only="${POLYMETEO_THERMAL_CORE_HERBIE_ACTIVE_WINDOW_ONLY:-1}"' in text
    assert (
        'herbie_quality_focus_max_cities="${POLYMETEO_THERMAL_CORE_HERBIE_QUALITY_FOCUS_MAX_CITIES:-3}"'
        in text
    )
    assert 'herbie_max_active_cities="${POLYMETEO_THERMAL_CORE_HERBIE_MAX_ACTIVE_CITIES:-8}"' in text
    assert "run_py()" in text
    assert "step_refresh_due()" in text
    assert "run_py_if_due()" in text
    assert "run_runtime_artifact_rotation_if_due()" in text
    assert "run_herbie_py()" in text
    assert "herbie_shadow_load_ok()" in text
    assert "herbie_shadow_wait_for_load_ok()" in text
    assert "herbie_shadow_load_wait attempt=${attempt}/${herbie_load_wait_attempts}" in text
    assert "herbie_shadow_active_cities()" in text
    assert 'timeout "$step_timeout_sec" "$python_bin" "$script_path" "$@" 9>&-' in text
    assert 'sleep "$interval" 9>&-' in text
    assert "run_py scripts/thermal_core_candidate_generator.py" in text


def test_live_micro_runner_gates_truth_audit_on_changed_inputs() -> None:
    text = runner_text()

    assert (
        "run_py scripts/run_weather_brain_truth_audit_if_inputs_changed.py "
        "--audit scripts/weather_brain_truth_audit.py"
    ) in text
    assert "run_py scripts/weather_brain_truth_audit.py" not in text


def test_live_micro_runner_refreshes_active_herbie_cities_first() -> None:
    text = runner_text()

    assert 'POLYMETEO_THERMAL_CORE_HERBIE_SHADOW_CITIES' in text
    assert 'reports/analysis/weather_brain_strict_window_blocker_board.json' in text
    assert 'reports/analysis/weather_brain_strict_paper_signal_board.json' in text
    assert 'reports/analysis/weather_brain_quality_repair_action_board.json' in text
    assert "from scripts.polymeteo_2_0_herbie_probe import PILOT_CITIES" in text
    assert 'allowed_timing = {"entry_window", "sniper_window_watch"}' in text
    assert 'allowed_blockers = {"probability_surface_quality", "bucket_alignment", "strategy_not_selected"}' in text
    assert "known_cities = set(PILOT_CITIES)" in text
    assert "def add_city(icao: str) -> None:" in text
    assert "if icao and icao in known_cities and icao not in cities:" in text
    assert 'probability_method != "fallback_forecast_bucket_normal"' in text
    assert '"fallback_probability_surface" not in blocker_text' in text
    assert 'domain != "current_probability_context" or priority not in {"P0", "P1", "P2"}' in text
    assert 'if "herbie" not in next_action and surface_status != "not_requested_in_active_subset":' in text
    assert 'if added >= quality_focus_limit:' in text
    assert "max_active_cities = int(sys.argv[2])" in text
    assert "selected = cities if max_active_cities <= 0 else cities[:max_active_cities]" in text
    assert 'herbie_shadow_active_cities ${herbie_shadow_cities}' in text
    assert 'herbie_city_args=(--cities "$herbie_shadow_cities")' in text
    assert 'run_herbie_py scripts/polymeteo_2_0_herbie_tmax_shadow.py "${herbie_city_args[@]}"' in text
    assert "run_herbie_py scripts/polymeteo_2_0_herbie_bucket_probabilities.py" in text


def test_live_micro_runner_builds_market_bridge_before_brain_ladder() -> None:
    text = runner_text()

    herbie_tmax = text.index("run_herbie_py scripts/polymeteo_2_0_herbie_tmax_shadow.py")
    herbie_probs = text.index("run_herbie_py scripts/polymeteo_2_0_herbie_bucket_probabilities.py")
    core_vs_market = text.index("run_py scripts/core_vs_market_board.py")
    core_vs_market_refresh = text.rindex("run_py scripts/core_vs_market_board.py")
    probability = text.index("run_py scripts/bucket_probability_core_board.py")
    ladder = text.index("run_py scripts/bucket_ladder_health_board.py")
    brain = text.index("run_py scripts/weather_brain_decision_board.py")
    gap = text.index("run_py scripts/weather_brain_gap_repair_board.py")
    preflip = text.index("run_py scripts/weather_brain_pre_flip_alert_board.py")
    city_timing = text.index("run_py scripts/weather_brain_city_entry_timing_board.py")
    source_reliability = text.index("run_py scripts/weather_brain_source_reliability_drilldown_board.py")
    paper_simulator = text.index("run_py scripts/weather_brain_paper_trade_simulator.py")
    soft_support = text.index("run_py scripts/weather_brain_soft_support_control_board.py")
    telegram_gate_audit = text.index("run_py scripts/weather_brain_telegram_gate_audit.py")
    telegram_blocker = text.index("run_py scripts/weather_brain_telegram_blocker_board.py")
    strict_signal = text.index("run_py scripts/weather_brain_strict_paper_signal_board.py")
    strict_watcher = text.index("run_py scripts/weather_brain_strict_paper_telegram_watcher.py")
    go_no_go = text.index("run_py scripts/weather_brain_go_no_go_control_board.py")

    assert herbie_tmax < herbie_probs < probability < ladder
    assert core_vs_market < ladder < brain < gap
    assert core_vs_market_refresh < preflip < city_timing < source_reliability < paper_simulator < soft_support
    assert source_reliability < telegram_gate_audit < telegram_blocker < strict_signal
    assert strict_signal < strict_watcher < go_no_go


def test_live_micro_runner_skips_heavy_candidate_generator_by_default() -> None:
    text = runner_text()

    assert (
        'POLYMETEO_THERMAL_CORE_RUN_CANDIDATE_GENERATOR="${POLYMETEO_THERMAL_CORE_ALLOW_CANDIDATE_GENERATOR:-0}"'
        in text
    )
    assert 'if [[ "$POLYMETEO_THERMAL_CORE_RUN_CANDIDATE_GENERATOR" == "1" ]]; then' in text
    assert "candidate_generator_skipped" in text


def test_live_micro_runner_skips_near_deal_telegram_digest_by_default() -> None:
    text = runner_text()

    assert (
        'POLYMETEO_THERMAL_CORE_RUN_NEAR_DEAL_ALERTS="${POLYMETEO_THERMAL_CORE_ALLOW_NEAR_DEAL_ALERTS:-0}"'
        in text
    )
    assert 'if [[ "$POLYMETEO_THERMAL_CORE_RUN_NEAR_DEAL_ALERTS" == "1" ]]; then' in text
    assert "near_deal_alert_watcher_skipped" in text


def test_live_micro_runner_uses_fast_pre_signal_evidence_journal() -> None:
    text = runner_text()

    assert "scripts/weather_core_pre_signal_evidence_journal.py --fast" in text


def test_live_micro_runner_throttles_heavy_exit_monitors() -> None:
    text = runner_text()

    assert (
        'run_py_if_due reports/analysis/thermal_core_printed_bucket_early_exit_monitor.json "$printed_exit_monitor_refresh_interval_sec" printed_exit_monitor scripts/thermal_core_printed_bucket_early_exit_monitor.py'
        in text
    )
    assert (
        'run_py_if_due reports/analysis/thermal_core_upper_no_early_exit_monitor.json "$upper_no_exit_monitor_refresh_interval_sec" upper_no_exit_monitor scripts/thermal_core_upper_no_early_exit_monitor.py'
        in text
    )
    assert '${throttle_label}_throttled interval_sec=${interval_sec}' in text


def test_live_micro_runner_throttles_heavy_repair_and_evidence_boards() -> None:
    text = runner_text()

    assert (
        'run_py_if_due reports/analysis/bucket_flip_quote_capture_repair_board.json "$bucket_flip_quote_capture_repair_refresh_interval_sec" bucket_flip_quote_capture_repair scripts/bucket_flip_quote_capture_repair_board.py'
        in text
    )
    assert (
        'run_py_if_due reports/analysis/forward_core_evidence_board.json "$forward_core_evidence_refresh_interval_sec" forward_core_evidence scripts/forward_core_evidence_board.py'
        in text
    )
    assert (
        'run_py_if_due reports/analysis/weather_core_pre_signal_evidence_journal.json "$pre_signal_evidence_refresh_interval_sec" pre_signal_evidence scripts/weather_core_pre_signal_evidence_journal.py --fast'
        in text
    )
    assert (
        'run_py_if_due reports/analysis/weather_brain_intraday_replay.json "$weather_brain_intraday_replay_refresh_interval_sec" weather_brain_intraday_replay scripts/weather_brain_intraday_replay.py'
        in text
    )
    assert (
        'run_py_if_due reports/analysis/weather_brain_consensus_vs_primary_shadow_board.json "$weather_brain_consensus_shadow_refresh_interval_sec" weather_brain_consensus_shadow scripts/weather_brain_consensus_vs_primary_shadow_board.py'
        in text
    )


def test_live_micro_runner_rotates_runtime_artifacts_after_cycle_boards() -> None:
    text = runner_text()

    release_readiness = text.index("run_py scripts/release_31_readiness_audit.py")
    rotation = text.rindex("run_runtime_artifact_rotation_if_due")
    cycle_done = text.index("thermal_core_live_micro_cycle_done")

    assert release_readiness < rotation < cycle_done
    assert 'output_path="reports/analysis/runtime_artifact_rotation.json"' in text
    assert 'runtime_artifact_rotation_throttled interval_sec=${runtime_artifact_rotation_refresh_interval_sec}' in text
    assert 'run_py scripts/rotate_polymeteo_runtime_artifacts.py --apply' in text
    assert 'run_py scripts/rotate_polymeteo_runtime_artifacts.py' in text


def test_live_micro_runner_attempts_herbie_shadow_refresh_by_default() -> None:
    text = runner_text()

    assert 'POLYMETEO_THERMAL_CORE_RUN_HERBIE_SHADOW="${POLYMETEO_THERMAL_CORE_ALLOW_HERBIE_SHADOW:-1}"' in text
    assert 'if [[ "$POLYMETEO_THERMAL_CORE_RUN_HERBIE_SHADOW" == "1" ]]; then' in text
    assert "herbie_shadow_refresh_due()" in text
    assert "if herbie_shadow_refresh_due; then" in text
    assert "if herbie_shadow_wait_for_load_ok; then" in text
    assert "herbie_shadow_load_deferred" in text
    assert "herbie_shadow_runtime_unavailable" in text
    assert "herbie_shadow_refresh_throttled" in text
    assert "herbie_shadow_refresh_skipped" in text
