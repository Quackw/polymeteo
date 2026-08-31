from __future__ import annotations

import json
from pathlib import Path

from trading.project_auto_paper_executor import run_auto_paper_executor
from scripts.polymeteo_2_0_intraday_auto_live import live_auto_bot_config, live_loop_steps, run_intraday_auto_live
from scripts.polymeteo_2_0_intraday_auto_paper import paper_auto_bot_config, run_intraday_auto_paper
from scripts.polymeteo_2_0_strategy_risk_nightly import Step


def write_shortlist(path: Path) -> None:
    payload = {
        "generated_at_utc": "2026-05-11T09:32:47+00:00",
        "mode": "shadow_only",
        "rows": [
            {
                "bucket_c": 27,
                "city": "Shanghai",
                "city_status": "search_no",
                "confidence": "medium",
                "edge_pct": -29.67,
                "icao": "ZSPD",
                "local_date": "2026-05-11",
                "no_price": 0.665,
                "operator_action": "NO review",
                "priority": "high",
                "priority_score": 36.67,
                "reason": "edge -29.7pp против YES",
                "side": "NO",
                "yes_probability": 0.335,
            },
            {
                "bucket_c": 19,
                "city": "Seoul",
                "city_status": "search_no",
                "confidence": "medium",
                "edge_pct": -15.15,
                "icao": "RKSI",
                "local_date": "2026-05-11",
                "no_price": 0.635,
                "operator_action": "WAIT / avoid bad YES",
                "priority": "medium",
                "side": "WAIT",
            },
            {
                "bucket_c": 21,
                "city": "Istanbul",
                "city_status": "search_yes",
                "confidence": "high",
                "edge_pct": 18.0,
                "icao": "LTFM",
                "local_date": "2026-05-11",
                "operator_action": "YES watch",
                "priority": "high",
                "side": "YES",
                "yes_probability": 0.55,
            },
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_auto_paper_executor_selects_only_safe_no_rows(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    report = tmp_path / "report.json"
    write_shortlist(shortlist)

    payload = run_auto_paper_executor(
        shortlist_json=shortlist,
        state_json=state,
        report_json=report,
        append=False,
    )

    assert payload["summary"]["selected"] == 1
    assert payload["summary"]["by_side"] == {"YES": 0, "NO": 1}
    assert payload["entries"][0]["mode"] == "auto_paper"
    assert payload["entries"][0]["side"] == "NO"
    assert payload["entries"][0]["bucket_c"] == 27.0
    assert payload["entries"][0]["price"] == 0.665
    assert payload["entries"][0]["no_auto_execution"] is True
    assert payload["entries"][0]["real_polymarket_order_sent"] is False
    assert payload["summary"]["skipped_reasons"]["not_yes_no"] == 1
    assert payload["summary"]["skipped_reasons"]["yes_auto_paper_disabled"] == 1


def test_auto_paper_executor_selects_all_city_no_probe_rows(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    report = tmp_path / "report.json"
    payload = {
        "generated_at_utc": "2026-05-20T09:32:47+00:00",
        "mode": "shadow_only",
        "rows": [
            {
                "bucket_c": 27,
                "city": "Shanghai",
                "city_status": "all_city_no_probe",
                "confidence": "medium",
                "edge_pct": -81.7,
                "icao": "ZSPD",
                "local_date": "2026-05-20",
                "no_price": 0.04,
                "operator_action": "NO all-city probe",
                "priority": "medium",
                "priority_score": 81.7,
                "quote_status": "fresh",
                "rule_match": "dry_run_micro_probe",
                "scanner_live_eligible": True,
                "side": "NO",
                "source": "all_city_no_probe_scanner",
                "strategy_code": "NO_ALL_CITY_PROBE",
                "trust_level": "medium",
            },
            {
                "bucket_c": 21,
                "city": "Seoul",
                "city_status": "all_city_no_probe",
                "confidence": "medium",
                "edge_pct": -80.9,
                "icao": "RKSI",
                "local_date": "2026-05-20",
                "no_price": 0.003,
                "operator_action": "NO all-city probe",
                "priority": "medium",
                "priority_score": 80.9,
                "rule_match": "dry_run_micro_probe",
                "side": "NO",
                "source": "all_city_no_probe_scanner",
                "trust_level": "medium",
            },
        ],
    }
    shortlist.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    result = run_auto_paper_executor(
        shortlist_json=shortlist,
        state_json=state,
        report_json=report,
        append=False,
    )

    assert result["summary"]["selected"] == 1
    assert result["entries"][0]["auto_paper_reason"] == "all_city_no_probe"
    assert result["entries"][0]["side"] == "NO"
    assert result["entries"][0]["price"] == 0.04
    assert result["entries"][0]["source"] == "all_city_no_probe_scanner"
    assert result["entries"][0]["entry_source"] == "auto_paper_executor"
    assert result["entries"][0]["strategy_code"] == "NO_ALL_CITY_PROBE"
    assert result["entries"][0]["scanner_live_eligible"] is True


def test_auto_paper_executor_selects_thermal_core_live_corridor_rows(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    report = tmp_path / "report.json"
    payload = {
        "generated_at_utc": "2026-05-21T09:32:47+00:00",
        "mode": "shadow_only",
        "rows": [
            {
                "bucket_c": 32,
                "city": "Madrid",
                "confidence": "high",
                "edge_pct": -82.0,
                "icao": "LEMD",
                "local_date": "2026-05-21",
                "model_spread_c": 0.6,
                "model_spread_gate_status": "pass",
                "model_spread_context_icao": "LEMD",
                "no_price": 0.18,
                "operator_action": "THERMAL CORE live corridor: post-peak upper NO",
                "priority": "high",
                "priority_score": 82.0,
                "rule_match": "thermal_core_live_corridor_post_peak_upper_NO",
                "scanner_live_eligible": True,
                "side": "NO",
                "source": "thermal_core_live_corridor",
                "strategy_code": "THERMAL_CORE_LIVE_CORRIDOR",
                "thermal_core_corridor_decision": "pass_live_corridor",
                "thermal_core_corridor_permission": "live_micro_candidate",
                "thermal_core_label": "post_peak_upper_NO",
                "trust_level": "medium",
            }
        ],
    }
    shortlist.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    result = run_auto_paper_executor(
        shortlist_json=shortlist,
        state_json=state,
        report_json=report,
        append=False,
    )

    assert result["summary"]["selected"] == 1
    assert result["entries"][0]["auto_paper_reason"] == "thermal_core_live_corridor_post_peak_upper_no"
    assert result["entries"][0]["source"] == "thermal_core_live_corridor"
    assert result["entries"][0]["thermal_core_corridor_decision"] == "pass_live_corridor"
    assert result["entries"][0]["model_spread_c"] == 0.6
    assert result["entries"][0]["model_spread_gate_status"] == "pass"
    assert result["entries"][0]["model_spread_context_icao"] == "LEMD"


def test_auto_paper_executor_does_not_select_confirmed_bucket_lag_repricing_rows(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    report = tmp_path / "report.json"
    payload = {
        "generated_at_utc": "2026-05-21T09:32:47+00:00",
        "mode": "shadow_only",
        "rows": [
            {
                "bucket_c": 20,
                "city": "Seoul",
                "confidence": "high",
                "edge_pct": 31.0,
                "icao": "RKSI",
                "local_date": "2026-05-21",
                "model_spread_c": 0.7,
                "model_spread_gate_status": "pass",
                "operator_action": "THERMAL CORE shadow repricing: printed bucket lag YES",
                "priority": "high",
                "priority_score": 38.0,
                "scanner_live_eligible": False,
                "side": "YES",
                "source": "thermal_core_live_corridor",
                "strategy_code": "THERMAL_CORE_LIVE_CORRIDOR",
                "thermal_core_corridor_decision": "pass_shadow_corridor",
                "thermal_core_corridor_permission": "shadow_repricing_exit_candidate",
                "thermal_core_label": "confirmed_bucket_lag",
                "trust_level": "medium",
                "yes_price": 0.24,
                "yes_probability": 0.24,
                "yes_lp_exit_required": True,
                "hold_to_settlement_allowed": False,
                "no_auto_execution": True,
            }
        ],
    }
    shortlist.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    result = run_auto_paper_executor(
        shortlist_json=shortlist,
        state_json=state,
        report_json=report,
        append=False,
    )

    assert result["summary"]["selected"] == 0
    assert result["summary"]["skipped"] == 1
    assert result["skipped"][0]["reason"] == "no_auto_execution"


def test_auto_paper_executor_skips_raw_thermal_core_no_auto_execution_rows(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    report = tmp_path / "report.json"
    payload = {
        "generated_at_utc": "2026-05-21T09:32:47+00:00",
        "mode": "shadow_only",
        "rows": [
            {
                "bucket_c": 24,
                "city": "Warsaw",
                "confidence": "high",
                "edge_pct": -75.0,
                "icao": "EPWA",
                "local_date": "2026-05-21",
                "no_auto_execution": True,
                "no_price": 0.18,
                "operator_action": "THERMAL CORE candidate",
                "priority": "high",
                "scanner_live_eligible": True,
                "side": "NO",
                "source": "thermal_core_candidate_generator",
                "thermal_core_label": "post_peak_upper_NO",
                "trust_level": "medium",
            }
        ],
    }
    shortlist.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    result = run_auto_paper_executor(
        shortlist_json=shortlist,
        state_json=state,
        report_json=report,
        append=False,
    )

    assert result["summary"]["selected"] == 0
    assert result["summary"]["skipped_reasons"]["no_auto_execution"] == 1


def test_auto_paper_executor_deduplicates_seen_signals(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    report = tmp_path / "report.json"
    entries = tmp_path / "entries.jsonl"
    write_shortlist(shortlist)

    first = run_auto_paper_executor(
        shortlist_json=shortlist,
        entries_jsonl=entries,
        state_json=state,
        report_json=report,
        append=True,
    )
    second = run_auto_paper_executor(
        shortlist_json=shortlist,
        entries_jsonl=entries,
        state_json=state,
        report_json=report,
        append=True,
    )

    assert first["summary"]["selected"] == 1
    assert second["summary"]["selected"] == 0
    assert second["summary"]["skipped_reasons"]["duplicate_signal"] == 1
    assert state.exists()
    assert entries.exists()
    assert len(entries.read_text(encoding="utf-8").splitlines()) == 1


def test_auto_paper_executor_allows_only_yes_lr_hot(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    report = tmp_path / "report.json"
    payload = {
        "generated_at_utc": "2026-05-13T09:32:47+00:00",
        "mode": "shadow_only",
        "rows": [
            {
                "bucket_c": 22,
                "city": "Busan",
                "confidence": "high",
                "edge_pct": 18.0,
                "icao": "RKPK",
                "local_date": "2026-05-13",
                "operator_action": "YES LR HOT",
                "priority": "high",
                "side": "YES",
                "strategy_code": "YES_LR",
                "yes_lr_state": "YES_HOT",
                "yes_probability": 0.24,
            },
            {
                "bucket_c": 23,
                "city": "Busan",
                "confidence": "medium",
                "edge_pct": 22.0,
                "icao": "RKPK",
                "local_date": "2026-05-13",
                "operator_action": "YES LR NEXT: сбор фактов",
                "priority": "medium",
                "side": "YES",
                "strategy_code": "YES_LR",
                "yes_lr_state": "YES_NEXT",
                "yes_probability": 0.12,
            },
        ],
    }
    shortlist.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    result = run_auto_paper_executor(
        shortlist_json=shortlist,
        state_json=state,
        report_json=report,
        append=False,
    )

    assert result["summary"]["selected"] == 1
    assert result["summary"]["by_side"] == {"YES": 1, "NO": 0}
    assert result["entries"][0]["side"] == "YES"
    assert result["entries"][0]["price"] == 0.24
    assert result["entries"][0]["auto_paper_reason"] == "yes_lr_hot"
    assert result["summary"]["skipped_reasons"]["yes_auto_paper_disabled"] == 1


def test_auto_paper_executor_blocks_yes_lr_hot_when_actual_is_stale(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    report = tmp_path / "report.json"
    payload = {
        "generated_at_utc": "2026-05-13T09:32:47+00:00",
        "mode": "shadow_only",
        "rows": [
            {
                "bucket_c": 22,
                "city": "Busan",
                "confidence": "high",
                "edge_pct": 18.0,
                "icao": "RKPK",
                "local_date": "2026-05-13",
                "operator_action": "YES LR HOT",
                "priority": "high",
                "side": "YES",
                "strategy_code": "YES_LR",
                "thermal_core_label": "actual_temp_stale_for_live",
                "yes_lr_state": "YES_HOT",
                "yes_probability": 0.24,
            }
        ],
    }
    shortlist.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    result = run_auto_paper_executor(
        shortlist_json=shortlist,
        state_json=state,
        report_json=report,
        append=False,
    )

    assert result["summary"]["selected"] == 0
    assert result["summary"]["skipped_reasons"]["actual_temp_stale_for_live"] == 1


def test_intraday_auto_paper_runner_accepts_injected_steps(tmp_path: Path) -> None:
    def ok_step() -> dict:
        return {"summary": {"selected": 1}}

    payload = run_intraday_auto_paper(
        steps=[Step("auto_paper_executor", ok_step)],
        output_json=tmp_path / "run.json",
        output_md=tmp_path / "run.md",
    )

    assert payload["mode"] == "shadow_only_auto_paper_intraday"
    assert payload["summary"]["status"] == "ok"
    assert payload["summary"]["ok"] == 1
    assert "auto_paper_executor" in (tmp_path / "run.md").read_text(encoding="utf-8")


def test_intraday_auto_live_runner_accepts_injected_steps(tmp_path: Path) -> None:
    def ok_step() -> dict:
        return {"summary": {"live_orders": 0}}

    payload = run_intraday_auto_live(
        steps=[Step("auto_trading_bot_live", ok_step)],
        output_json=tmp_path / "live_run.json",
        output_md=tmp_path / "live_run.md",
    )

    assert payload["mode"] == "explicit_auto_live_intraday"
    assert payload["summary"]["status"] == "ok"
    assert payload["summary"]["ok"] == 1
    assert "auto_trading_bot_live" in (tmp_path / "live_run.md").read_text(encoding="utf-8")


def test_intraday_auto_live_loop_uses_minimal_steps() -> None:
    assert [step.name for step in live_loop_steps()] == [
        "city_trust_radar",
        "city_promotion_review",
        "promotion_decision_review",
        "today_strategy_desk",
        "source_thermal_movement_audit_pre_core",
        "thermal_core_candidate_generator",
        "thermal_core_quote_enricher",
        "thermal_core_live_review",
        "thermal_core_active_window_audit",
        "thermal_core_live_corridor",
        "thermal_core_city_profile_audit",
        "thermal_core_market_lag_detector",
        "thermal_core_bucket_flip_watch",
        "thermal_core_bucket_flip_strategy_simulator",
        "thermal_core_missed_repricing_journal",
        "thermal_core_bucket_flip_exit_monitor",
        "thermal_core_yes_lp_repricing_simulator",
        "thermal_core_yes_lp_exit_monitor",
        "thermal_core_yes_lp_subtype_audit",
        "thermal_core_yes_lp_v2_shadow_lab",
        "thermal_core_yes_lp_v2_exit_monitor",
        "thermal_core_paper_order_simulator",
        "thermal_core_paper_order_closeout",
        "thermal_core_closeout_monitor",
        "thermal_core_feed_freshness_watchdog",
        "thermal_core_post_peak_upper_no_live_readiness_audit",
        "thermal_core_blocker_audit",
        "thermal_core_near_deal_watch",
        "thermal_core_near_deal_alert_watcher",
        "thermal_core_upper_no_micro_live_review_package",
        "post_peak_temporal_safety_audit",
        "all_city_no_probe_scanner",
        "edge_radar_regime_miner",
        "edge_radar_watchlist_candidates",
        "daily_shortlist",
        "promotion_matrix_live_gate_audit",
        "polymarket_weather_topology_watchdog",
        "polymarket_connection_hub",
        "source_thermal_movement_audit",
        "source_response_integrity_audit",
        "no_candidate_feed_watchdog",
        "live_readiness",
        "auto_trading_bot_live",
        "live_order_fill_alert_watcher",
        "polymarket_account_position_import",
        "shadow_learning_firehose",
        "edge_radar_closeout_monitor",
        "decision_coverage_audit",
        "micro_live_replay",
        "live_trade_autopsy",
        "position_signal_join",
        "safety_recovery_audit",
    ]


def test_intraday_auto_configs_have_explicit_modes(monkeypatch) -> None:
    monkeypatch.setenv("POLYMETEO_AUTO_BOT_MODE", "live")
    monkeypatch.setenv("POLYMETEO_LIVE_TRADING_ENABLED", "true")
    monkeypatch.setenv("POLYMETEO_LIVE_TRADING_CONFIRM", "I_ACCEPT_REAL_MONEY_RISK")

    paper_cfg = paper_auto_bot_config()
    live_cfg = live_auto_bot_config()

    assert paper_cfg.mode == "paper"
    assert paper_cfg.live_trading_enabled is False
    assert paper_cfg.live_confirm == ""
    assert live_cfg.mode == "live"
    assert live_cfg.live_trading_enabled is True
