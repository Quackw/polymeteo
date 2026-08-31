from __future__ import annotations

import json

from core.strategy_row_normalization import (
    normalize_bucket_c,
    normalize_local_date,
    normalize_timestamp_utc,
    normalized_contract_key,
)
from forecast.today_strategy_desk import desk_context_for
from trading.project_micro_live_entries import parse_micro_entry_text
from scripts.polymeteo_2_0_anti_bad_yes_performance import confidence
from scripts.polymeteo_2_0_daily_shortlist import build_rows as build_daily_shortlist_rows
from scripts.polymeteo_2_0_daily_shortlist import run_daily_shortlist
from scripts.polymeteo_2_0_herbie_bias_matrix import classify_bias
from scripts.polymeteo_2_0_micro_live_replay import (
    close_entry_rows as close_micro_live_rows,
    summarize as summarize_micro_live_rows,
    trade_pnl,
)
from scripts.polymeteo_2_0_no_avoid_closeout import (
    build_quality_summary as build_no_avoid_closeout_quality_summary,
    build_closeout_rows,
    closeout_index,
    summarize,
)
from scripts.polymeteo_2_0_no_avoid_replay import enrich_rows
from scripts.polymeteo_2_0_no_case_studies import build_case_studies
from scripts.polymeteo_2_0_no_avoid_regime_repetition import (
    build_rows as build_no_avoid_regime_rows,
    summarize as summarize_no_avoid_regime_rows,
)
from scripts.polymeteo_2_0_historical_no_avoid_miner import (
    attach_t_window_context as attach_historical_no_avoid_t_window,
    mine_snapshot_candidates,
    select_best_candidates,
)
from scripts.polymeteo_2_0_historical_no_avoid_validation import (
    apply_context_rules,
    build_rulebook as build_historical_no_avoid_rulebook,
    split_rows_by_date as split_historical_no_avoid_rows_by_date,
    summarize_validation as summarize_historical_no_avoid_validation,
)
from scripts.polymeteo_2_0_no_avoid_candidate_history import merge_history
from scripts.polymeteo_2_0_no_strategy_replay import no_profit, replay_rows, t_window_index
from scripts.polymeteo_2_0_strategy_risk_consistency import build_checks
from scripts.polymeteo_2_0_strategy_risk_nightly import Step, run_strategy_risk_nightly
from scripts.polymeteo_2_0_today_desk_replay import close_replay_rows, merge_history as merge_today_desk_history, normalize_today_rows
from scripts.polymeteo_2_0_today_strategy_desk import build_rows as build_today_desk_rows


def test_daily_shortlist_promotes_clean_high_edge_no_review() -> None:
    rows = build_daily_shortlist_rows(
        desk_rows=[
            {
                "icao": "ZSPD",
                "city": "Shanghai",
                "bucket_c": 27,
                "priority": "high",
                "priority_score": 35,
                "edge_pct": -25,
                "yes_probability": 0.35,
                "no_price": 0.65,
                "model_context": {"model_disagreement_status": "soft_disagreement"},
            }
        ],
        radar_rows=[{"icao": "ZSPD", "city_status": "search_no", "trust_level": "medium"}],
        validation_payload={"rulebook": {"context_rules": []}},
    )

    assert rows[0]["side"] == "NO"
    assert rows[0]["operator_action"] == "NO review"
    assert rows[0]["confidence"] == "medium"
    assert rows[0]["entry_command"] == "/entry ZSPD 27 NO 0.650 1"


def test_daily_shortlist_demotes_major_disagreement_without_rule() -> None:
    rows = build_daily_shortlist_rows(
        desk_rows=[
            {
                "icao": "RJTT",
                "city": "Tokyo",
                "bucket_c": 24,
                "priority": "high",
                "priority_score": 35,
                "edge_pct": -25,
                "yes_probability": 0.35,
                "no_price": 0.65,
                "model_context": {"model_disagreement_status": "major_disagreement"},
            }
        ],
        radar_rows=[{"icao": "RJTT", "city_status": "search_no", "trust_level": "medium"}],
        validation_payload={"rulebook": {"context_rules": []}},
    )

    assert rows[0]["side"] == "WAIT"
    assert rows[0]["operator_action"] == "WAIT: конфликт моделей"


def test_daily_shortlist_uses_historical_no_rule_when_window_regime_matches() -> None:
    rows = build_daily_shortlist_rows(
        desk_rows=[
            {
                "icao": "LEMD",
                "city": "Madrid",
                "bucket_c": 20,
                "local_date": "2026-05-09",
                "priority": "medium",
                "edge_pct": -10,
                "no_price": 0.7,
                "window_type": "T_minus_6h",
                "regime": "past_peak",
            }
        ],
        radar_rows=[{"icao": "LEMD", "city_status": "search_no", "trust_level": "medium"}],
        validation_payload={
            "rulebook": {
                "context_rules": [
                    {
                        "action": "NO_candidate_shadow",
                        "window_type": "T_minus_6h",
                        "regime": "past_peak",
                        "beneficial_rate": 0.875,
                    }
                ]
            }
        },
    )

    assert rows[0]["side"] == "NO"
    assert rows[0]["rule_match"] == "NO"
    assert rows[0]["confidence"] == "high"
    assert rows[0]["entry_command"] == "/entry LEMD 20 NO 0.700 1 2026-05-09"


def test_daily_shortlist_promotes_city_memory_no_mode() -> None:
    rows = build_daily_shortlist_rows(
        desk_rows=[
            {
                "icao": "RKSI",
                "city": "Seoul",
                "bucket_c": 21,
                "local_date": "2026-05-13",
                "priority": "high",
                "priority_score": 34.1,
                "edge_pct": -17.1,
                "yes_probability": 0.315,
                "no_price": 0.685,
            }
        ],
        radar_rows=[{"icao": "RKSI", "city_status": "search_no", "trust_level": "low"}],
        validation_payload={"rulebook": {"context_rules": []}},
        anti_bad_yes_payload={
            "summary": {
                "by_city": [
                    {
                        "icao": "RKSI",
                        "avoid_yes_confidence": "high",
                        "saved": 8,
                        "wrong": 1,
                        "total": 16,
                        "saved_rate": 0.5,
                    }
                ]
            }
        },
    )

    assert rows[0]["side"] == "NO"
    assert rows[0]["operator_action"] == "NO review: city memory"
    assert rows[0]["confidence"] == "high"
    assert rows[0]["rule_match"] == "city_avoid_memory"
    assert rows[0]["memory_mode"] == "anti_bad_yes_city_memory"
    assert rows[0]["entry_command"] == "/entry RKSI 21 NO 0.685 1 2026-05-13"


def test_daily_shortlist_does_not_promote_weak_city_memory_to_no() -> None:
    rows = build_daily_shortlist_rows(
        desk_rows=[
            {
                "icao": "EDDM",
                "city": "Munich",
                "bucket_c": 24,
                "priority": "high",
                "edge_pct": -18.0,
                "no_price": 0.7,
            }
        ],
        radar_rows=[{"icao": "EDDM", "city_status": "search_no", "trust_level": "low"}],
        validation_payload={"rulebook": {"context_rules": []}},
        anti_bad_yes_payload={
            "summary": {
                "by_city": [
                    {
                        "icao": "EDDM",
                        "avoid_yes_confidence": "low",
                        "saved": 1,
                        "wrong": 2,
                        "total": 10,
                        "saved_rate": 0.1,
                    }
                ]
            }
        },
    )

    assert rows[0]["side"] == "WAIT"
    assert rows[0]["rule_match"] == "none"


def test_daily_shortlist_adds_yes_lr_hot_only_as_yes() -> None:
    rows = build_daily_shortlist_rows(
        desk_rows=[],
        radar_rows=[],
        validation_payload={"rulebook": {"context_rules": []}},
        yes_lr_rows=[
            {
                "icao": "RKPK",
                "city": "Busan",
                "local_date": "2026-05-13",
                "bucket_c": 22,
                "yes_lr_state": "YES_HOT",
                "yes_lr_micro_allowed": True,
                "market_probability": 0.22,
                "model_probability": 0.48,
                "edge_pp": 26.0,
                "day_state": "day_growing",
            },
            {
                "icao": "RKPK",
                "city": "Busan",
                "local_date": "2026-05-13",
                "bucket_c": 23,
                "yes_lr_state": "YES_NEXT",
                "market_probability": 0.12,
                "model_probability": 0.31,
                "edge_pp": 19.0,
            },
        ],
    )

    assert rows[0]["side"] == "YES"
    assert rows[0]["operator_action"] == "YES LR HOT"
    assert rows[0]["rule_match"] == "YES_LR_HOT"
    assert rows[0]["entry_command"] == "/entry RKPK 22 YES 0.220 1 2026-05-13"
    assert rows[1]["side"] == "WAIT"
    assert rows[1]["operator_action"] == "YES LR NEXT: сбор фактов"


def test_daily_shortlist_preserves_dry_run_no_micro_probe() -> None:
    rows = build_daily_shortlist_rows(
        desk_rows=[
            {
                "icao": "ZSPD",
                "city": "Shanghai",
                "local_date": "2026-05-14",
                "bucket_c": 25,
                "desk_action": "NO micro-probe",
                "priority": "medium",
                "priority_score": 25.5,
                "edge_pct": -25.5,
                "yes_probability": 0.365,
                "no_price": 0.635,
                "trust_level": "medium",
            }
        ],
        radar_rows=[{"icao": "ZSPD", "city_status": "wait", "trust_level": "low"}],
        validation_payload={"rulebook": {"context_rules": []}},
    )

    assert rows[0]["side"] == "NO"
    assert rows[0]["operator_action"] == "NO micro-probe"
    assert rows[0]["confidence"] == "medium"
    assert rows[0]["rule_match"] == "dry_run_micro_probe"
    assert rows[0]["entry_command"] == "/entry ZSPD 25 NO 0.635 1 2026-05-14"


def test_daily_shortlist_adds_all_city_no_probe_candidate() -> None:
    rows = build_daily_shortlist_rows(
        desk_rows=[],
        radar_rows=[{"icao": "ZSPD", "city": "Shanghai", "city_status": "wait", "trust_level": "medium"}],
        validation_payload={"rulebook": {"context_rules": []}},
        all_city_no_probe_rows=[
            {
                "icao": "ZSPD",
                "city": "Shanghai",
                "local_date": "2026-05-20",
                "bucket_c": 26.0,
                "side": "NO",
                "operator_action": "NO all-city probe",
                "confidence": "medium",
                "priority": "medium",
                "priority_score": 45.0,
                "rule_match": "dry_run_micro_probe",
                "yes_probability": 0.555,
                "no_price": 0.445,
                "edge_pct": -45.0,
                "trust_level": "medium",
                "scanner_live_eligible": True,
            }
        ],
    )

    assert rows[0]["side"] == "NO"
    assert rows[0]["operator_action"] == "NO all-city probe"
    assert rows[0]["source"] == "all_city_no_probe_scanner"
    assert rows[0]["entry_command"] == "/entry ZSPD 26.0 NO 0.445 1 2026-05-20"


def test_daily_shortlist_adds_all_city_no_probe_even_when_desk_row_is_wait() -> None:
    rows = build_daily_shortlist_rows(
        desk_rows=[
            {
                "icao": "LLBG",
                "city": "Tel Aviv",
                "local_date": "2026-05-20",
                "bucket_c": 26.0,
                "priority": "low",
                "priority_score": 5.0,
                "edge_pct": -5.0,
                "yes_probability": 0.95,
                "no_price": 0.05,
            }
        ],
        radar_rows=[{"icao": "LLBG", "city": "Tel Aviv", "city_status": "wait", "trust_level": "medium"}],
        validation_payload={"rulebook": {"context_rules": []}},
        all_city_no_probe_rows=[
            {
                "icao": "LLBG",
                "city": "Tel Aviv",
                "local_date": "2026-05-20",
                "bucket_c": 26.0,
                "side": "NO",
                "operator_action": "NO all-city probe",
                "confidence": "medium",
                "priority": "medium",
                "priority_score": 69.0,
                "rule_match": "dry_run_micro_probe",
                "yes_probability": 0.963,
                "no_price": 0.037,
                "edge_pct": -69.0,
                "trust_level": "medium",
                "scanner_live_eligible": True,
            }
        ],
    )

    assert sorted(row["side"] for row in rows) == ["DO_NOT_TOUCH", "NO"]
    probe = next(row for row in rows if row.get("source") == "all_city_no_probe_scanner")
    assert probe["entry_command"] == "/entry LLBG 26.0 NO 0.037 1 2026-05-20"


def test_daily_shortlist_marks_edge_radar_watchlist_without_changing_side() -> None:
    rows = build_daily_shortlist_rows(
        desk_rows=[
            {
                "icao": "LFPG",
                "city": "Paris",
                "local_date": "2026-05-20",
                "bucket_c": 24,
                "desk_action": "NO micro-probe",
                "priority": "medium",
                "priority_score": 61.0,
                "edge_pct": -61.0,
                "yes_probability": 0.96,
                "no_price": 0.04,
                "trust_level": "medium",
            }
        ],
        radar_rows=[{"icao": "LFPG", "city": "Paris", "city_status": "wait", "trust_level": "medium"}],
        validation_payload={"rulebook": {"context_rules": []}},
        edge_radar_regime_payload={
            "regime_rows": [
                {
                    "recommendation": "shadow_watchlist",
                    "strategy": "cheap_tail_NO",
                    "scope": "city_edge_market",
                    "icao": "LFPG",
                    "city": "Paris",
                    "edge_band": "edge_-80_to_-60pp",
                    "market_prob_band": "market_95_100",
                    "boundary_band": "all_boundaries",
                    "confidence_band": "all_confidence",
                    "closed": 5,
                    "win_rate": 0.8,
                }
            ]
        },
    )

    assert rows[0]["side"] == "NO"
    assert rows[0]["operator_action"] == "NO micro-probe"
    assert rows[0]["edge_radar_watchlist"] is True
    assert rows[0]["edge_radar_recommendation"] == "shadow_watchlist"
    assert rows[0]["edge_radar_labels"] == [
        "cheap_tail_NO|city_edge_market|edge_-80_to_-60pp|market_95_100|all_boundaries|all_confidence"
    ]


def test_daily_shortlist_adds_edge_radar_bucket_watch_as_wait_only() -> None:
    rows = build_daily_shortlist_rows(
        desk_rows=[],
        radar_rows=[{"icao": "LFPG", "city": "Paris", "city_status": "wait", "trust_level": "medium"}],
        validation_payload={"rulebook": {"context_rules": []}},
        edge_radar_watchlist_rows=[
            {
                "icao": "LFPG",
                "city": "Paris",
                "local_date": "2026-05-20",
                "bucket_c": 20,
                "side": "WAIT",
                "shadow_closeout_side": "NO",
                "operator_action": "EDGE RADAR bucket watch",
                "confidence": "medium",
                "priority": "edge_radar_watchlist",
                "edge_pct": -22.1,
                "yes_probability": 0.455,
                "no_price": 0.545,
                "edge_radar_watchlist": True,
                "edge_radar_recommendation": "shadow_watchlist",
                "edge_radar_labels": ["boundary_rounding_trap|city"],
            }
        ],
    )

    assert rows[0]["side"] == "WAIT"
    assert rows[0]["bucket_c"] == 20
    assert rows[0]["entry_command"] is None
    assert rows[0]["shadow_closeout_side"] == "NO"
    assert rows[0]["edge_radar_watchlist"] is True


def test_daily_shortlist_adds_thermal_core_candidate() -> None:
    rows = build_daily_shortlist_rows(
        desk_rows=[],
        radar_rows=[{"icao": "LLBG", "city": "Tel Aviv", "city_status": "wait", "trust_level": "medium"}],
        validation_payload={"rulebook": {"context_rules": []}},
        thermal_core_candidate_rows=[
            {
                "icao": "LLBG",
                "city": "Tel Aviv",
                "local_date": "2026-05-21",
                "bucket_c": 27,
                "side": "NO",
                "operator_action": "THERMAL CORE post_peak_upper_NO",
                "confidence": "medium",
                "priority": "high",
                "priority_score": 72,
                "rule_match": "thermal_core_post_peak_upper_NO",
                "yes_probability": 0.72,
                "no_price": 0.28,
                "edge_pct": -31,
                "thermal_core_label": "post_peak_upper_NO",
                "scanner_live_eligible": False,
                "no_auto_execution": True,
            }
        ],
    )

    assert rows[0]["side"] == "NO"
    assert rows[0]["source"] == "thermal_core_candidate_generator"
    assert rows[0]["entry_command"] == "/entry LLBG 27 NO 0.280 1 2026-05-21"
    assert rows[0]["thermal_core_label"] == "post_peak_upper_NO"


def test_daily_shortlist_promotes_thermal_core_operator_review_over_shadow_candidate() -> None:
    rows = build_daily_shortlist_rows(
        desk_rows=[],
        radar_rows=[{"icao": "LEMD", "city": "Madrid", "city_status": "wait", "trust_level": "medium"}],
        validation_payload={"rulebook": {"context_rules": []}},
        thermal_core_candidate_rows=[
            {
                "icao": "LEMD",
                "city": "Madrid",
                "local_date": "2026-05-21",
                "bucket_c": 32,
                "side": "NO",
                "operator_action": "THERMAL CORE post_peak_upper_NO",
                "confidence": "medium",
                "priority": "medium",
                "priority_score": 48,
                "rule_match": "thermal_core_post_peak_upper_NO",
                "yes_probability": 0.49,
                "no_price": 0.51,
                "thermal_core_label": "post_peak_upper_NO",
            }
        ],
        thermal_core_live_review_rows=[
            {
                "icao": "LEMD",
                "city": "Madrid",
                "local_date": "2026-05-21",
                "bucket_c": 32,
                "side": "NO",
                "operator_action": "old",
                "confidence": "medium",
                "priority": "medium",
                "priority_score": 93,
                "rule_match": "thermal_core_post_peak_upper_NO",
                "yes_probability": 0.51,
                "no_price": 0.54,
                "thermal_core_label": "post_peak_upper_NO",
                "thermal_core_live_review_verdict": "operator_review",
                "thermal_core_live_review_reason": "candidate can be manually reviewed",
            }
        ],
    )

    assert len([row for row in rows if row.get("icao") == "LEMD" and row.get("bucket_c") == 32]) == 1
    row = rows[0]
    assert row["source"] == "thermal_core_live_review"
    assert row["operator_action"] == "THERMAL CORE OPERATOR REVIEW"
    assert row["confidence"] == "high"
    assert row["priority"] == "high"


def test_daily_shortlist_promotes_thermal_core_live_corridor_over_review() -> None:
    rows = build_daily_shortlist_rows(
        desk_rows=[],
        radar_rows=[{"icao": "LEMD", "city": "Madrid", "city_status": "wait", "trust_level": "medium"}],
        validation_payload={"rulebook": {"context_rules": []}},
        thermal_core_candidate_rows=[
            {
                "icao": "LEMD",
                "city": "Madrid",
                "local_date": "2026-05-21",
                "bucket_c": 32,
                "side": "NO",
                "operator_action": "THERMAL CORE post_peak_upper_NO",
                "confidence": "medium",
                "priority": "medium",
                "priority_score": 48,
                "rule_match": "thermal_core_post_peak_upper_NO",
                "yes_probability": 0.82,
                "no_price": 0.18,
                "thermal_core_label": "post_peak_upper_NO",
            }
        ],
        thermal_core_live_review_rows=[
            {
                "icao": "LEMD",
                "city": "Madrid",
                "local_date": "2026-05-21",
                "bucket_c": 32,
                "side": "NO",
                "priority_score": 72,
                "rule_match": "thermal_core_post_peak_upper_NO",
                "yes_probability": 0.82,
                "no_price": 0.18,
                "thermal_core_label": "post_peak_upper_NO",
                "thermal_core_live_review_verdict": "operator_review",
            }
        ],
        thermal_core_live_corridor_rows=[
            {
                "icao": "LEMD",
                "city": "Madrid",
                "local_date": "2026-05-21",
                "bucket_c": 32,
                "side": "NO",
                "priority_score": 82,
                "thermal_core_corridor_score": 82,
                "thermal_core_corridor_decision": "pass_live_corridor",
                "thermal_core_corridor_permission": "live_micro_candidate",
                "thermal_core_corridor_price": 0.18,
                "thermal_core_corridor_reason": "post-peak upper NO",
                "scanner_live_eligible": True,
                "rule_match": "thermal_core_live_corridor_post_peak_upper_NO",
                "yes_probability": 0.82,
                "no_price": 0.18,
                "thermal_core_label": "post_peak_upper_NO",
            }
        ],
    )

    assert len([row for row in rows if row.get("icao") == "LEMD" and row.get("bucket_c") == 32]) == 1
    row = rows[0]
    assert row["source"] == "thermal_core_live_corridor"
    assert row["operator_action"] == "THERMAL CORE live corridor: post-peak upper NO"
    assert row["scanner_live_eligible"] is True
    assert row["entry_command"] == "/entry LEMD 32 NO 0.180 1 2026-05-21"


def test_daily_shortlist_preserves_dry_run_yes_lr_micro_probe() -> None:
    rows = build_daily_shortlist_rows(
        desk_rows=[
            {
                "icao": "EPWA",
                "city": "Warsaw",
                "local_date": "2026-05-14",
                "bucket_c": 20,
                "desk_action": "YES LR micro-probe",
                "strategy": "YES LR",
                "strategy_code": "YES_LR",
                "yes_lr_state": "YES_HOT",
                "yes_lr_micro_allowed": True,
                "priority": "high",
                "priority_score": 29.1,
                "edge_pct": 29.1,
                "yes_probability": 0.021,
                "trust_level": "medium",
            }
        ],
        radar_rows=[{"icao": "EPWA", "city_status": "wait", "trust_level": "low"}],
        validation_payload={"rulebook": {"context_rules": []}},
    )

    assert rows[0]["side"] == "YES"
    assert rows[0]["operator_action"] == "YES LR micro-probe"
    assert rows[0]["confidence"] == "high"
    assert rows[0]["strategy_code"] == "YES_LR"
    assert rows[0]["yes_lr_state"] == "YES_HOT"
    assert rows[0]["entry_command"] == "/entry EPWA 20 YES 0.021 1 2026-05-14"
