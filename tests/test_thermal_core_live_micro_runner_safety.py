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
    assert 'herbie_refresh_interval_sec="${POLYMETEO_THERMAL_CORE_HERBIE_REFRESH_INTERVAL_SEC:-3600}"' in text
    assert "run_py()" in text
    assert "run_herbie_py()" in text
    assert 'timeout "$step_timeout_sec" "$python_bin" "$script_path" "$@" 9>&-' in text
    assert 'sleep "$interval" 9>&-' in text
    assert "run_py scripts/thermal_core_candidate_generator.py" in text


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
    source_reliability = text.index("run_py scripts/weather_brain_source_reliability_drilldown_board.py")
    soft_support = text.index("run_py scripts/weather_brain_soft_support_control_board.py")
    telegram_gate_audit = text.index("run_py scripts/weather_brain_telegram_gate_audit.py")
    telegram_blocker = text.index("run_py scripts/weather_brain_telegram_blocker_board.py")
    strict_signal = text.index("run_py scripts/weather_brain_strict_paper_signal_board.py")
    strict_watcher = text.index("run_py scripts/weather_brain_strict_paper_telegram_watcher.py")
    go_no_go = text.index("run_py scripts/weather_brain_go_no_go_control_board.py")

    assert herbie_tmax < herbie_probs < probability < ladder
    assert core_vs_market < ladder < brain < gap
    assert core_vs_market_refresh < preflip < source_reliability < soft_support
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

    assert "run_py scripts/weather_core_pre_signal_evidence_journal.py --fast" in text


def test_live_micro_runner_attempts_herbie_shadow_refresh_by_default() -> None:
    text = runner_text()

    assert 'POLYMETEO_THERMAL_CORE_RUN_HERBIE_SHADOW="${POLYMETEO_THERMAL_CORE_ALLOW_HERBIE_SHADOW:-1}"' in text
    assert 'if [[ "$POLYMETEO_THERMAL_CORE_RUN_HERBIE_SHADOW" == "1" ]]; then' in text
    assert "herbie_shadow_refresh_due()" in text
    assert "if herbie_shadow_refresh_due; then" in text
    assert "herbie_shadow_runtime_unavailable" in text
    assert "herbie_shadow_refresh_throttled" in text
    assert "herbie_shadow_refresh_skipped" in text
