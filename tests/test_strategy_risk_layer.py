from __future__ import annotations

import json

from core.strategy_row_normalization import (
    normalize_bucket_c,
    normalize_local_date,
    normalize_timestamp_utc,
    normalized_contract_key,
)
from forecast.today_strategy_desk import desk_context_for
from project_micro_live_entries import parse_micro_entry_text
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


def test_strategy_row_normalization_accepts_old_and_new_fields() -> None:
    old_row = {
        "icao": "zspd",
        "target_local_date": "2026-05-08",
        "market_strike": "19.0",
        "timestamp": "2026-05-08T08:00:00+00:00",
    }
    label_row = {
        "city_id": "eglc",
        "date_local": "2026-05-06",
        "contract_label": "Will the highest temperature in London be 13°C?",
        "generated_at_utc": "2026-05-06T10:00:00+00:00",
        "action": "NO_candidate_shadow",
    }

    assert normalize_local_date(old_row) == "2026-05-08"
    assert normalize_bucket_c(old_row) == 19
    assert normalize_timestamp_utc(old_row) == "2026-05-08T08:00:00+00:00"
    assert normalized_contract_key(old_row) == ("ZSPD", "2026-05-08", "19")
    assert normalize_bucket_c(label_row) == 13
    assert normalized_contract_key(label_row, include_action=True) == (
        "EGLC",
        "2026-05-06",
        "13",
        "NO_candidate_shadow",
    )


def test_no_avoid_closeout_uses_weather_fact_bucket() -> None:
    rows = build_closeout_rows(
        [
            {
                "icao": "LEMD",
                "local_date": "2026-05-09",
                "bucket_c": 16,
                "action": "NO_candidate_shadow",
                "edge_pct": -20,
            },
            {
                "icao": "LEMD",
                "local_date": "2026-05-09",
                "bucket_c": 15,
                "action": "avoid_yes",
                "edge_pct": -10,
            },
        ],
        closeouts=closeout_index(
            [
                {
                    "icao": "LEMD",
                    "date_local": "2026-05-09",
                    "day_max": 15.2,
                    "has_day_max": True,
                    "audit_status": "finalized",
                    "timestamp_utc": "2026-05-09T20:00:00+00:00",
                }
            ]
        ),
    )

    assert rows[0]["settlement_yes"] is False
    assert rows[0]["no_outcome"] == "NO_win_real"
    assert rows[1]["settlement_yes"] is True
    assert rows[1]["avoid_effect"] == "wrong"


def test_no_avoid_closeout_quality_counts_skipped_and_pending_inputs() -> None:
    input_rows = [
        {
            "icao": "LEMD",
            "local_date": "2026-05-10",
            "bucket_c": 20,
            "action": "NO_candidate_shadow",
            "edge_pct": -15,
        },
        {
            "icao": "LEMD",
            "local_date": "2026-05-10",
            "bucket_c": 19,
            "action": "watch_only",
        },
    ]
    closeout_rows = [
        {
            "icao": "LEMD",
            "date_local": "2026-05-09",
            "day_max": 19.1,
            "has_day_max": True,
            "audit_status": "finalized",
        }
    ]
    rows = build_closeout_rows(
        input_rows,
        closeouts=closeout_index(closeout_rows),
        reference_date="2026-05-11",
    )
    quality = build_no_avoid_closeout_quality_summary(
        input_rows=input_rows,
        closeout_rows=closeout_rows,
        output_rows=rows,
        reference_date="2026-05-11",
    )

    assert quality["input_candidate_rows_read"] == 2
    assert quality["output_rows"] == 1
    assert quality["skipped_non_no_avoid_actions"] == 1
    assert quality["source_closeout_final_rows"] == 1
    assert quality["pending_rows"] == 1
    assert quality["missing_eligible_rows"] == 1


def test_current_day_without_closeout_stays_pending_even_if_snapshot_confirmed() -> None:
    rows = build_closeout_rows(
        [
            {
                "icao": "LLBG",
                "local_date": "2026-05-11",
                "bucket_c": 29,
                "action": "avoid_yes",
                "edge_pct": -15,
                "truth_finality": "confirmed",
                "yes_resolved": False,
            }
        ],
        closeouts={},
        reference_date="2026-05-11",
    )

    assert rows[0]["settlement_yes"] is None
    assert rows[0]["avoid_effect"] == "pending"


def test_no_profit_risk_unit_math() -> None:
    assert no_profit(0.25, "NO_win_real") == 300.0
    assert no_profit(0.25, "NO_lose") == -100.0


def test_no_strategy_replay_attaches_pending_t_window_context_with_closeout_fact() -> None:
    closeout_rows = [
        {
            "action": "NO_candidate_shadow",
            "icao": "LEMD",
            "city": "Madrid",
            "local_date": "2026-05-09",
            "bucket_c": 16,
            "no_price": 0.625,
            "no_outcome": "NO_win_real",
            "closeout_available": True,
            "settlement_yes": False,
            "weather_fact_max_c": 17.0,
            "weather_fact_bucket_c": 17,
        }
    ]
    t_windows = t_window_index(
        [
            {
                "icao": "LEMD",
                "local_date": "2026-05-09",
                "window_type": "T_minus_30h",
                "regime": "boundary_or_source_trap",
                "model_group": "ensemble:test",
                "cycle_utc": "2026-05-08T00:00:00+00:00",
                "forecast_tmax_c": 14.83,
                "raw_top_bucket_c": 15,
                "truth_finality": "pending",
            },
            {
                "icao": "LEMD",
                "local_date": "2026-05-09",
                "window_type": "T_minus_6h",
                "regime": "boundary_or_source_trap",
                "model_group": "gfs_pgrb2_0p25",
                "cycle_utc": "2026-05-09T12:00:00+00:00",
                "forecast_tmax_c": 15.53,
                "raw_top_bucket_c": 16,
                "truth_finality": "pending",
            },
        ]
    )

    rows = replay_rows(closeout_rows, t_windows=t_windows)

    assert rows[0]["window_type"] == "T_minus_6h"
    assert rows[0]["regime"] == "boundary_or_source_trap"
    assert rows[0]["herbie_context_status"] == "context_attached_with_closeout_fact"
    assert rows[0]["herbie_tmax_error_c"] == -1.47
    assert rows[0]["herbie_bucket_error"] == -1


def test_no_avoid_regime_repetition_groups_no_and_avoid_by_window_regime() -> None:
    closeout_rows = [
        {
            "action": "NO_candidate_shadow",
            "icao": "LEMD",
            "city": "Madrid",
            "local_date": "2026-05-09",
            "bucket_c": 16,
            "no_price": 0.625,
            "no_outcome": "NO_win_real",
            "closeout_available": True,
            "settlement_yes": False,
            "weather_fact_max_c": 17.0,
            "weather_fact_bucket_c": 17,
        },
        {
            "action": "avoid_yes",
            "icao": "ZSPD",
            "city": "Shanghai",
            "local_date": "2026-05-09",
            "bucket_c": 28,
            "avoid_effect": "saved",
            "closeout_available": True,
            "settlement_yes": False,
            "weather_fact_max_c": 26.0,
            "weather_fact_bucket_c": 26,
        },
    ]
    t_windows = t_window_index(
        [
            {
                "icao": "LEMD",
                "local_date": "2026-05-09",
                "window_type": "T_minus_6h",
                "regime": "boundary_or_source_trap",
                "forecast_tmax_c": 15.53,
                "raw_top_bucket_c": 16,
                "truth_finality": "pending",
            },
            {
                "icao": "ZSPD",
                "local_date": "2026-05-09",
                "window_type": "T_minus_6h",
                "regime": "boundary_or_source_trap",
                "forecast_tmax_c": 25.8,
                "raw_top_bucket_c": 26,
                "truth_finality": "pending",
            },
        ]
    )

    rows = build_no_avoid_regime_rows(closeout_rows, t_windows=t_windows)
    summary = summarize_no_avoid_regime_rows(rows)

    assert len(rows) == 2
    assert summary["rows_without_t_window"] == 0
    assert summary["by_outcome_class"] == {"beneficial": 2}
    regime = summary["by_window_regime"][0]
    assert regime["window_type"] == "T_minus_6h"
    assert regime["regime"] == "boundary_or_source_trap"
    assert regime["cities_count"] == 2
    assert regime["beneficial"] == 2


def test_historical_no_avoid_miner_reconstructs_upper_bucket_no_candidate() -> None:
    snapshot = {
        "timestamp_utc": "2026-05-09T10:00:00+00:00",
        "local_date": "2026-05-09",
        "local_time": "13:00",
        "icao": "LEMD",
        "city": "Madrid",
        "market": {"odds": {"18": 0.72, "19": 0.24}, "polymarket_url": "https://example.test"},
        "observed": {"day_max": 17.0},
        "signals": {"day_state": "PEAK_LOCKED", "boundary_risk_status": "high"},
        "weather_core": {"corrected_forecast_bucket": 17, "corrected_forecast_max_c": 17.2},
    }
    closeout = {
        "icao": "LEMD",
        "date_local": "2026-05-09",
        "day_max": 17.1,
        "has_day_max": True,
        "audit_status": "finalized",
    }

    rows = mine_snapshot_candidates(snapshot, closeout=closeout)
    rows = [row for row in rows if row["bucket_c"] == 18]

    assert rows
    assert rows[0]["action"] == "NO_candidate_shadow"
    assert rows[0]["settlement_yes"] is False
    assert rows[0]["no_outcome"] == "NO_win_real"
    assert rows[0]["synthetic_backfill"] is True
    assert rows[0]["effective_no_price"] == 0.28


def test_historical_no_avoid_miner_dedupes_to_best_contract_signal() -> None:
    rows = [
        {
            "icao": "LEMD",
            "local_date": "2026-05-09",
            "operator": "exact",
            "bucket_c": 18,
            "action": "avoid_yes",
            "market_probability": 0.12,
            "synthetic_opportunity_score": 4.0,
            "timestamp_utc": "2026-05-09T09:00:00+00:00",
        },
        {
            "icao": "LEMD",
            "local_date": "2026-05-09",
            "operator": "exact",
            "bucket_c": 18,
            "action": "NO_candidate_shadow",
            "market_probability": 0.31,
            "synthetic_opportunity_score": 3.0,
            "timestamp_utc": "2026-05-09T10:00:00+00:00",
        },
    ]

    selected = select_best_candidates(rows)

    assert len(selected) == 1
    assert selected[0]["action"] == "NO_candidate_shadow"
    assert selected[0]["seen_count"] == 2
    assert selected[0]["candidate_key"] == "LEMD|2026-05-09|exact|18"


def test_historical_no_avoid_miner_attaches_t_window_context() -> None:
    rows = [
        {
            "icao": "ZSPD",
            "local_date": "2026-05-09",
            "weather_fact_max_c": 26.0,
            "weather_fact_bucket_c": 26,
        }
    ]
    enriched = attach_historical_no_avoid_t_window(
        rows,
        t_windows={
            ("ZSPD", "2026-05-09"): {
                "window_type": "T_minus_6h",
                "regime": "boundary_or_source_trap",
                "forecast_tmax_c": 25.8,
                "raw_top_bucket_c": 26,
                "truth_finality": "pending",
            }
        },
    )

    assert enriched[0]["window_type"] == "T_minus_6h"
    assert enriched[0]["regime"] == "boundary_or_source_trap"
    assert enriched[0]["herbie_context_status"] == "context_attached_with_closeout_fact"
    assert enriched[0]["herbie_bucket_error"] == 0


def test_historical_no_avoid_validation_builds_strong_rulebook() -> None:
    train_rows = [
        {
            "action": "avoid_yes",
            "window_type": "T_minus_6h",
            "regime": "boundary_or_source_trap",
            "avoid_effect": "saved",
            "local_date": "2026-05-01",
        },
        {
            "action": "avoid_yes",
            "window_type": "T_minus_6h",
            "regime": "boundary_or_source_trap",
            "avoid_effect": "saved",
            "local_date": "2026-05-02",
        },
        {
            "action": "avoid_yes",
            "window_type": "T_minus_6h",
            "regime": "boundary_or_source_trap",
            "avoid_effect": "wrong",
            "local_date": "2026-05-03",
        },
        {
            "action": "NO_candidate_shadow",
            "window_type": "T_minus_12h",
            "regime": "boundary_or_source_trap",
            "no_outcome": "NO_lose",
            "local_date": "2026-05-03",
        },
        {
            "action": "NO_candidate_shadow",
            "window_type": "T_minus_12h",
            "regime": "boundary_or_source_trap",
            "no_outcome": "NO_win_real",
            "local_date": "2026-05-03",
        },
        {
            "action": "NO_candidate_shadow",
            "window_type": "T_minus_12h",
            "regime": "boundary_or_source_trap",
            "no_outcome": "NO_lose",
            "local_date": "2026-05-03",
        },
    ]

    rulebook = build_historical_no_avoid_rulebook(
        train_rows,
        min_context_signals=3,
        min_city_context_signals=2,
        min_beneficial_rate=0.66,
    )

    assert len(rulebook["context_rules"]) == 1
    assert rulebook["context_rules"][0]["action"] == "avoid_yes"
    assert rulebook["context_rules"][0]["beneficial_rate"] == 0.667
    assert len(rulebook["noisy_contexts"]) == 1


def test_historical_no_avoid_validation_walk_forward_applies_train_contexts() -> None:
    rows = [
        {
            "action": "avoid_yes",
            "window_type": "T_minus_6h",
            "regime": "boundary_or_source_trap",
            "avoid_effect": "saved",
            "local_date": "2026-05-01",
        },
        {
            "action": "avoid_yes",
            "window_type": "T_minus_6h",
            "regime": "boundary_or_source_trap",
            "avoid_effect": "saved",
            "local_date": "2026-05-02",
        },
        {
            "action": "avoid_yes",
            "window_type": "T_minus_6h",
            "regime": "boundary_or_source_trap",
            "avoid_effect": "wrong",
            "local_date": "2026-05-03",
        },
        {
            "action": "avoid_yes",
            "window_type": "T_minus_6h",
            "regime": "boundary_or_source_trap",
            "avoid_effect": "saved",
            "local_date": "2026-05-04",
        },
    ]

    train_rows, test_rows, split = split_historical_no_avoid_rows_by_date(rows, test_fraction=0.25)
    rulebook = build_historical_no_avoid_rulebook(
        train_rows,
        min_context_signals=3,
        min_city_context_signals=2,
        min_beneficial_rate=0.66,
    )
    matches = apply_context_rules(test_rows, rulebook["context_rules"])
    summary = summarize_historical_no_avoid_validation(
        rows=rows,
        train_rows=train_rows,
        test_rows=test_rows,
        rulebook=rulebook,
    )

    assert split["test_dates"] == ["2026-05-04"]
    assert len(matches) == 1
    assert summary["context_rules_count"] == 1
    assert summary["test_context_rule_matches"]["beneficial_rate"] == 1.0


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


def test_anti_bad_yes_confidence() -> None:
    assert confidence(saved=4, wrong=0, total=4) == "high"
    assert confidence(saved=2, wrong=1, total=3) == "medium"
    assert confidence(saved=0, wrong=2, total=2) == "low"
    assert confidence(saved=1, wrong=0, total=6) == "medium"


def test_herbie_bias_classification() -> None:
    assert classify_bias(6, -1.5, 2.0) == ("under", "use_with_bias_correction")
    assert classify_bias(2, -1.5, 2.0) == ("unstable", "reference_only")
    assert classify_bias(8, 0.2, 1.0) == ("ok", "full")


def test_no_case_study_explains_closed_no_win() -> None:
    rows = build_case_studies(
        closeout_rows=[
            {
                "action": "NO_candidate_shadow",
                "icao": "LEMD",
                "city": "Madrid",
                "local_date": "2026-05-09",
                "bucket_c": 16,
                "closeout_available": True,
                "no_outcome": "NO_win_real",
                "short_reason": "рынок переоценил YES",
                "market_probability": 0.37,
                "no_price": 0.63,
                "edge_pct": -20,
                "weather_fact_max_c": 15.2,
                "weather_fact_bucket_c": 15,
                "settlement_yes": False,
            }
        ],
        replay_rows=[
            {
                "icao": "LEMD",
                "local_date": "2026-05-09",
                "bucket_c": 16,
                "entry_no_price": 0.63,
                "pnl_per_100": 58.73,
                "window_type": "T_minus_6h",
                "regime": "boundary_or_source_trap",
            }
        ],
        bias_rows=[
            {
                "icao": "LEMD",
                "trust_use": "use_with_bias_correction",
                "bias_label": "under",
            }
        ],
    )

    assert rows[0]["final_outcome"] == "NO_win_real"
    assert "правильной стороной" in rows[0]["lesson"]
    assert rows[0]["replay"]["pnl_per_100"] == 58.73


def test_candidate_history_is_append_only_and_updates_seen_count() -> None:
    rows, stats = merge_history(
        [],
        [
            {
                "icao": "LEMD",
                "local_date": "2026-05-09",
                "bucket_c": 16,
                "action": "NO_candidate_shadow",
                "market_probability": 0.37,
            }
        ],
        seen_at_utc="2026-05-10T00:00:00+00:00",
    )
    assert stats["inserted"] == 1
    assert rows[0]["seen_count"] == 1

    rows, stats = merge_history(
        rows,
        [
            {
                "icao": "LEMD",
                "local_date": "2026-05-09",
                "bucket_c": 16,
                "action": "NO_candidate_shadow",
                "market_probability": 0.41,
            },
            {
                "icao": "LEMD",
                "local_date": "2026-05-09",
                "bucket_c": 15,
                "action": "NO_candidate_shadow",
                "market_probability": 0.19,
            },
        ],
        seen_at_utc="2026-05-10T01:00:00+00:00",
    )
    assert stats["updated"] == 1
    assert stats["inserted"] == 1
    assert len(rows) == 2
    updated = [row for row in rows if row["bucket_c"] == 16][0]
    assert updated["seen_count"] == 2
    assert updated["market_probability"] == 0.41


def test_no_avoid_replay_uses_closeout_settlement() -> None:
    rows = enrich_rows(
        [
            {
                "action": "NO_candidate_shadow",
                "icao": "LEMD",
                "local_date": "2026-05-10",
                "bucket_c": 19,
                "no_price": 0.58,
                "closeout_available": True,
                "settlement_yes": False,
                "truth_finality": "pending",
            }
        ]
    )

    assert rows[0]["confirmed_final"] is True
    assert rows[0]["yes_resolved"] is False
    assert rows[0]["no_won"] is True
    assert rows[0]["no_pnl_usd_per_100"] == 72.41


def test_no_avoid_replay_respects_closeout_pending_over_snapshot_confirmed() -> None:
    rows = enrich_rows(
        [
            {
                "action": "avoid_yes",
                "icao": "LLBG",
                "local_date": "2026-05-11",
                "bucket_c": 29,
                "closeout_available": False,
                "settlement_yes": None,
                "truth_finality": "confirmed",
                "yes_resolved": False,
                "avoid_effect": "pending",
            }
        ]
    )

    assert rows[0]["confirmed_final"] is False
    assert rows[0]["yes_resolved"] is None
    assert rows[0]["no_won"] is None


def test_closeout_coverage_excludes_not_due_contracts() -> None:
    summary = summarize(
        [
            {
                "icao": "LEMD",
                "local_date": "2026-05-10",
                "bucket_c": 19,
                "action": "NO_candidate_shadow",
                "closeout_available": True,
            },
            {
                "icao": "RJTT",
                "local_date": "2026-05-11",
                "bucket_c": 24,
                "action": "NO_candidate_shadow",
                "closeout_available": False,
            },
        ],
        reference_date="2026-05-11",
    )

    assert summary["closeout_coverage"] == 0.5
    assert summary["eligible_closeout_coverage"] == 1.0
    assert summary["eligible_unique_contracts"] == 1
    assert summary["not_due_unique_contracts"] == 1
    assert summary["missing_eligible_unique_contracts"] == 0


def test_strategy_risk_nightly_continues_after_step_failure(tmp_path) -> None:
    def ok_step() -> dict:
        return {"summary": {"rows": 2}}

    def bad_step() -> dict:
        raise RuntimeError("temporary blocker")

    payload = run_strategy_risk_nightly(
        steps=[
            Step("ok_first", ok_step),
            Step("blocked_middle", bad_step),
            Step("ok_last", ok_step),
        ],
        output_json=tmp_path / "nightly.json",
        output_md=tmp_path / "nightly.md",
        continue_on_error=True,
    )

    assert payload["summary"]["status"] == "partial"
    assert payload["summary"]["ok"] == 2
    assert payload["summary"]["errors"] == 1
    assert payload["summary"]["failed_steps"] == ["blocked_middle"]
    assert [row["step"] for row in payload["steps"]] == ["ok_first", "blocked_middle", "ok_last"]
    assert (tmp_path / "nightly.json").exists()
    assert "temporary blocker" in (tmp_path / "nightly.md").read_text(encoding="utf-8")


def test_strategy_risk_consistency_detects_cross_report_mismatch() -> None:
    ok = build_checks(
        closeout={
            "summary": {
                "by_avoid_effect": {"saved": 3, "wrong": 1, "neutral": 2},
                "by_no_outcome": {"NO_win_real": 4, "NO_lose": 0},
            }
        },
        replay={"summary": {"avoid_branch": {"saved_yes_losses": 3, "missed_yes_winners": 1, "neutral": 2}}},
        anti_bad_yes={"summary": {"saved": 3, "wrong": 1, "neutral": 2}},
        no_replay={"summary": {"by_outcome": {"NO_win_real": 4, "NO_lose": 0}}},
    )
    assert ok["status"] == "ok"

    mismatch = build_checks(
        closeout={
            "summary": {
                "by_avoid_effect": {"saved": 4, "wrong": 1, "neutral": 2},
                "by_no_outcome": {"NO_win_real": 4, "NO_lose": 0},
            }
        },
        replay={"summary": {"avoid_branch": {"saved_yes_losses": 3, "missed_yes_winners": 1, "neutral": 2}}},
        anti_bad_yes={"summary": {"saved": 3, "wrong": 1, "neutral": 2}},
        no_replay={"summary": {"by_outcome": {"NO_win_real": 4, "NO_lose": 0}}},
    )
    assert mismatch["status"] == "mismatch"
    assert mismatch["failed_count"] == 1
    assert mismatch["failed_checks"][0]["check"] == "avoid_saved_closeout_vs_anti_bad_yes"


def test_today_strategy_desk_prioritizes_pending_no_candidates() -> None:
    rows = build_today_desk_rows(
        cases=[
            {
                "status": "closed",
                "final_outcome": "NO_win_real",
                "icao": "LEMD",
                "city": "Madrid",
                "local_date": "2026-05-10",
                "bucket_c": 20,
            },
            {
                "status": "pending",
                "final_outcome": "pending",
                "icao": "ZSPD",
                "city": "Shanghai",
                "local_date": "2026-05-11",
                "bucket_c": 27,
                "what_market_said": {
                    "yes_probability": 0.33,
                    "no_price": 0.67,
                    "edge_pct": -29.7,
                },
                "model_context": {"model_disagreement_status": "soft_disagreement"},
                "why_model_no": "рынок держит верхний бакет без подтверждения",
            },
        ],
        radar_rows=[
            {
                "icao": "ZSPD",
                "city_status": "search_no",
                "trust_level": "medium",
                "no_wins": 1,
                "no_losses": 0,
            }
        ],
    )

    assert len(rows) == 1
    assert rows[0]["icao"] == "ZSPD"
    assert rows[0]["priority"] == "high"
    assert rows[0]["desk_action"] == "NO review first"
    assert rows[0]["battle_side"] == "NO"


def test_today_strategy_desk_builds_no_micro_probe_from_dry_run() -> None:
    rows = build_today_desk_rows(
        cases=[],
        radar_rows=[
            {
                "icao": "EHAM",
                "city": "Amsterdam",
                "city_status": "wait",
                "trust_level": "medium",
            }
        ],
        dry_run_rows=[
            {
                "city": "Amsterdam",
                "confidence": 70,
                "contract_label": "13",
                "edge_pct": -0.32,
                "icao": "EHAM",
                "market_prob": 0.59,
                "odds_status": "live_quotes",
                "our_prob": 0.27,
                "preview_blocking_gates": "policy_missing",
                "resolution_guard_blocked": False,
                "source_quality_grade": "B",
                "target_local_date": "2026-05-14",
                "temperature_truth_status": "proxy_only_open_day",
                "timestamp_utc": "2026-05-14T12:00:00Z",
            }
        ],
    )

    assert len(rows) == 1
    assert rows[0]["icao"] == "EHAM"
    assert rows[0]["battle_side"] == "NO"
    assert rows[0]["desk_action"] == "NO micro-probe"
    assert rows[0]["no_price"] == 0.41
    assert rows[0]["priority"] == "high"


def test_today_strategy_desk_blocks_probe_on_stale_source_gate() -> None:
    rows = build_today_desk_rows(
        cases=[],
        radar_rows=[],
        dry_run_rows=[
            {
                "city": "Amsterdam",
                "confidence": 80,
                "contract_label": "13",
                "edge_pct": -0.32,
                "icao": "EHAM",
                "market_prob": 0.59,
                "odds_status": "live_quotes",
                "our_prob": 0.27,
                "preview_blocking_gates": "freshness_gate",
                "resolution_guard_blocked": False,
                "source_quality_grade": "B",
                "target_local_date": "2026-05-14",
                "temperature_truth_status": "proxy_only_open_day",
                "timestamp_utc": "2026-05-14T12:00:00Z",
            }
        ],
    )

    assert rows == []


def test_today_strategy_desk_builds_yes_lr_micro_probe_from_dry_run() -> None:
    rows = build_today_desk_rows(
        cases=[],
        radar_rows=[],
        dry_run_rows=[
            {
                "city": "Warsaw",
                "confidence": 60,
                "contract_label": "20",
                "edge_pct": 0.2914,
                "icao": "EPWA",
                "market_prob": 0.0215,
                "odds_status": "live_quotes",
                "our_prob": 0.313,
                "preview_blocking_gates": "policy_missing",
                "resolution_guard_blocked": False,
                "source_quality_grade": "B",
                "target_local_date": "2026-05-14",
                "temperature_truth_status": "proxy_only_open_day",
                "timestamp_utc": "2026-05-14T12:00:00Z",
            }
        ],
    )

    assert len(rows) == 1
    assert rows[0]["battle_side"] == "YES"
    assert rows[0]["desk_action"] == "YES LR micro-probe"
    assert rows[0]["strategy_code"] == "YES_LR"
    assert rows[0]["yes_lr_state"] == "YES_HOT"
    assert rows[0]["priority"] == "high"


def test_daily_shortlist_run_writes_outputs(tmp_path) -> None:
    empty_payload = {"rows": []}
    input_paths = {
        "today_desk_json": tmp_path / "desk.json",
        "city_radar_json": tmp_path / "radar.json",
        "validation_json": tmp_path / "validation.json",
        "anti_bad_yes_json": tmp_path / "anti_bad_yes.json",
        "yes_lr_json": tmp_path / "yes_lr.json",
        "all_city_no_probe_json": tmp_path / "all_city_no_probe.json",
        "edge_radar_regime_json": tmp_path / "edge_regime.json",
        "edge_radar_watchlist_json": tmp_path / "edge_watchlist.json",
        "thermal_core_candidates_json": tmp_path / "thermal_candidates.json",
        "thermal_core_live_review_json": tmp_path / "thermal_review.json",
        "thermal_core_live_corridor_json": tmp_path / "thermal_corridor.json",
    }
    for path in input_paths.values():
        path.write_text(json.dumps(empty_payload), encoding="utf-8")
    output_json = tmp_path / "out" / "daily_shortlist.json"
    output_md = tmp_path / "out" / "daily_shortlist.md"

    payload = run_daily_shortlist(
        **input_paths,
        feature_log_jsonl=tmp_path / "feature_log.jsonl",
        day_state_json=tmp_path / "day_state.json",
        output_json=output_json,
        output_md=output_md,
    )

    assert payload["summary"]["rows"] == 0
    assert json.loads(output_json.read_text(encoding="utf-8"))["mode"] == "shadow_only"
    assert "# Polymeteo 2.0 Daily Shortlist" in output_md.read_text(encoding="utf-8")


def test_today_strategy_desk_context_reads_best_bucket(tmp_path) -> None:
    desk_json = tmp_path / "desk.json"
    desk_json.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "ZSPD",
                        "local_date": "2026-05-11",
                        "bucket_c": 27,
                        "battle_side": "NO",
                        "battle_label": "NO",
                        "priority": "high",
                        "desk_action": "NO review first",
                        "priority_score": 36.7,
                        "yes_probability": 0.33,
                        "no_price": 0.67,
                        "edge_pct": -29.7,
                        "watch_instruction": "edge -29.7pp против YES",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    context = desk_context_for("ZSPD", "2026-05-11", target_bucket=27, desk_json=desk_json)

    assert context is not None
    assert context["available"] is True
    assert context["battle_side"] == "NO"
    assert context["bucket_c"] == 27
    assert context["priority"] == "high"


def test_today_desk_replay_closes_no_and_calculates_pnl() -> None:
    today_rows = normalize_today_rows(
        [
            {
                "icao": "LEMD",
                "city": "Madrid",
                "local_date": "2026-05-09",
                "bucket_c": 20,
                "battle_side": "NO",
                "battle_label": "NO",
                "priority": "high",
                "yes_probability": 0.35,
                "no_price": 0.65,
                "edge_pct": -20.0,
            }
        ],
        seen_at_utc="2026-05-09T12:00:00+00:00",
    )
    history, stats = merge_today_desk_history([], today_rows)

    rows = close_replay_rows(
        history,
        closeouts=closeout_index(
            [
                {
                    "icao": "LEMD",
                    "date_local": "2026-05-09",
                    "day_max": 19.1,
                    "has_day_max": True,
                    "audit_status": "finalized",
                    "timestamp_utc": "2026-05-09T22:00:00+00:00",
                }
            ]
        ),
        reference_date="2026-05-11",
    )

    assert stats["inserted"] == 1
    assert rows[0]["settlement_yes"] is False
    assert rows[0]["desk_no_outcome"] == "NO_win_real"
    assert rows[0]["pnl_per_100"] == 53.85


def test_today_desk_replay_keeps_current_day_pending() -> None:
    today_rows = normalize_today_rows(
        [
            {
                "icao": "ZSPD",
                "city": "Shanghai",
                "local_date": "2026-05-11",
                "bucket_c": 27,
                "battle_side": "NO",
                "priority": "high",
                "no_price": 0.67,
                "edge_pct": -30.0,
            }
        ],
        seen_at_utc="2026-05-11T08:00:00+00:00",
    )

    rows = close_replay_rows(today_rows, closeouts={}, reference_date="2026-05-11")

    assert rows[0]["settlement_yes"] is None
    assert rows[0]["desk_no_outcome"] == "pending"
    assert rows[0]["pnl_per_100"] is None


def test_micro_entry_command_parser_accepts_price_styles() -> None:
    parsed, error = parse_micro_entry_text("/entry ZSPD 19 NO 94c 2 2026-05-08")

    assert error is None
    assert parsed["city_token"] == "ZSPD"
    assert parsed["bucket_c"] == 19.0
    assert parsed["side"] == "NO"
    assert parsed["price"] == 0.94
    assert parsed["stake_usd"] == 2.0
    assert parsed["local_date"] == "2026-05-08"


def test_micro_live_replay_scores_yes_and_no_entries() -> None:
    closeouts = closeout_index(
        [
            {
                "icao": "ZSPD",
                "date_local": "2026-05-08",
                "day_max": 19.2,
                "has_day_max": True,
                "audit_status": "finalized",
                "timestamp_utc": "2026-05-08T22:00:00+00:00",
            }
        ]
    )
    rows = close_micro_live_rows(
        [
            {
                "timestamp_utc": "2026-05-08T08:00:00+00:00",
                "icao": "ZSPD",
                "local_date": "2026-05-08",
                "bucket_c": 19,
                "side": "YES",
                "price": 0.5,
                "stake_usd": 2,
            },
            {
                "timestamp_utc": "2026-05-08T08:10:00+00:00",
                "icao": "ZSPD",
                "local_date": "2026-05-08",
                "bucket_c": 20,
                "side": "NO",
                "price": 0.65,
                "stake_usd": 2,
            },
        ],
        closeouts=closeouts,
        reference_date="2026-05-11",
    )
    summary = summarize_micro_live_rows(rows, reference_date="2026-05-11")

    assert rows[0]["micro_outcome"] == "YES_win"
    assert rows[0]["pnl_usd"] == 2.0
    assert rows[1]["micro_outcome"] == "NO_win"
    assert rows[1]["pnl_usd"] == 1.08
    assert summary["closed"] == 2
    assert summary["total_pnl_usd"] == 3.08
    assert summary["open_entries"] == []
    assert len(summary["recent_closed_entries"]) == 2
    assert summary["recent_closed_entries"][0]["micro_outcome"] == "YES_win"


def test_micro_live_replay_keeps_current_day_pending() -> None:
    rows = close_micro_live_rows(
        [
            {
                "timestamp_utc": "2026-05-11T08:00:00+00:00",
                "icao": "ZSPD",
                "local_date": "2026-05-11",
                "bucket_c": 20,
                "side": "NO",
                "price": 0.65,
                "stake_usd": 2,
            }
        ],
        closeouts={},
        reference_date="2026-05-11",
    )

    assert rows[0]["micro_outcome"] == "pending"
    assert rows[0]["pnl_usd"] is None
    summary = summarize_micro_live_rows(rows, reference_date="2026-05-11")
    assert summary["pending"] == 1
    assert summary["open_entries"][0]["status"] == "pending"
    assert trade_pnl("NO", 0.65, 2, False) == 1.08


def test_micro_live_replay_splits_real_live_pnl() -> None:
    closeouts = closeout_index(
        [
            {
                "icao": "ZSPD",
                "date_local": "2026-05-08",
                "day_max": 19.2,
                "has_day_max": True,
                "audit_status": "finalized",
            }
        ]
    )
    rows = close_micro_live_rows(
        [
            {
                "timestamp_utc": "2026-05-08T08:00:00+00:00",
                "icao": "ZSPD",
                "local_date": "2026-05-08",
                "bucket_c": 19,
                "side": "NO",
                "price": 0.5,
                "stake_usd": 2,
                "real_polymarket_order_sent": True,
                "polymarket_order_status": "filled",
                "execution_status": "live_submitted",
            },
            {
                "timestamp_utc": "2026-05-08T08:10:00+00:00",
                "icao": "ZSPD",
                "local_date": "2026-05-08",
                "bucket_c": 20,
                "side": "NO",
                "price": 0.65,
                "stake_usd": 2,
                "paper_execution": True,
                "real_polymarket_order_sent": False,
            },
        ],
        closeouts=closeouts,
        reference_date="2026-05-11",
    )

    summary = summarize_micro_live_rows(rows, reference_date="2026-05-11")

    assert summary["closed"] == 2
    assert summary["real_live"]["entries"] == 1
    assert summary["real_live"]["closed"] == 1
    assert summary["real_live"]["filled"] == 1
    assert summary["real_live"]["total_pnl_usd"] == -2
