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
