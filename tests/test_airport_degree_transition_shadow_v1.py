from __future__ import annotations

import importlib.util
import gzip
import json
import subprocess
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

import pytest

from core.airport_degree_transition_shadow_v1 import (
    STRATEGIES,
    _settlement_source_candidate_confirmation,
    build_airport_transition_event,
    source_integrity_observation,
)


ROOT = Path(__file__).resolve().parents[1]
BUILDER_PATH = ROOT / "work/build_airport_degree_transition_shadow_v1.py"
REPLAY_PATH = ROOT / "work/replay_airport_degree_transition_shadow_v1.py"
SPEC = importlib.util.spec_from_file_location("airport_transition_builder", BUILDER_PATH)
assert SPEC and SPEC.loader
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)
PROVEN_TRANSITION_EXIT_POLICY = {
    "status": "PROVEN",
    "version": "test_transition_exit_policy_v1",
    "replay_report_sha256": "a" * 64,
}


def quote(label: str, side: str, ask: float, bid: float | None, *, role: str, stale: bool = False) -> dict:
    token = f"{side.lower()}-{label}"
    return {
        "status": "two_sided" if bid is not None else "ask_only",
        "present": True,
        "token_id": token,
        "condition_id": f"condition-{label}",
        "bucket_label": label,
        "bucket_market_unit": float(label),
        "side": side,
        "best_ask": ask,
        "best_bid": bid,
        "ask_depth_usd": 100.0,
        "bid_depth_usd": 100.0 if bid is not None else 0.0,
        "spread": ask - bid if bid is not None else None,
        "fetch_status": "ok",
        "fill_1usd": {"fully_filled": True, "avg_price": ask},
        "asks_top": [{"price": ask, "size": 1000.0}],
        "bids_top": ([{"price": bid, "size": 1000.0}] if bid is not None else []),
        "book_timestamp": "2026-08-03T13:50:00+00:00" if stale else "2026-08-03T13:59:00+00:00",
        "captured_at_utc": "2026-08-03T14:00:00+00:00",
        "capture_generation_id": "g-airport-v1",
        "role": role,
    }


def event(*, stale_next: bool = False, missing_next_bid: bool = False) -> dict:
    current_yes = quote("31", "YES", .45, .42, role="current_yes")
    current_no = quote("31", "NO", .58, .53, role="current_no")
    next_yes = quote("32", "YES", .10, None if missing_next_bid else .08, role="higher_step_1_yes", stale=stale_next)
    next2_yes = quote("33", "YES", .05, .03, role="higher_step_2_yes")
    next_no = quote("32", "NO", .12, .10, role="higher_step_1_no")
    return {
        "icao": "WMKK",
        "city": "Kuala Lumpur",
        "local_date": "2026-08-03",
        "market_unit": "C",
        "bucket_rule": "nearest_integer",
        "event_slug": "kuala-lumpur-aug-3",
        "source_status": "complete",
        "weather": {
            "source": "wu_fast_station_day_high_water",
            "market_station": "WMKK", "settlement_station": "WMKK",
            "date_aligned": True,
            "current_temp_c": 31.0, "running_daily_max_c": 31.0,
            "official_final_c": None,
        },
        "model": {
            "calibration_sample_size": 20,
            "calibration_compatibility": {
                "status": "PROVEN",
                "reason": "test_calibration_matches_forecast_ensemble",
            },
        },
        "probability_surface": {
            "status": "available", "total_probability_mass": 1.0,
            "rows": [
                {"bucket_label": "31", "probability": .20},
                {"bucket_label": "32", "probability": .70},
                {"bucket_label": "33", "probability": .10},
            ],
        },
        "ladder_roles": {
            "current_yes": current_yes, "current_no": current_no,
            "higher_step_1_yes": next_yes, "higher_step_2_yes": next2_yes,
        },
        "strategy_roles": {"higher_step_1_no": next_no},
        "market_ladder": [current_yes, current_no, next_yes, next2_yes, next_no],
    }


def timing(*, phase: str = "EXPECTED_PEAK_WINDOW", verdict: str = "HEATING_CONTINUES", uncertainty=None) -> dict:
    return {
        "station": "WMKK", "local_date": "2026-08-03",
        "source_cutoff_utc": "2026-08-03T13:58:00+00:00",
        "phase": phase, "watch_status": "INTENSIVE_WINDOW",
        "minutes_to_peak": {"p50": 45}, "fifth_layer_verdict": verdict,
        "uncertainty_reasons": list(uncertainty or []),
        "confidence": "medium", "sample_count": 6,
    }


def intraday_settlement_proof(
    *,
    station: str = "WMKK",
    local_date: str = "2026-08-03",
    native_unit: str = "C",
    maximum: float = 31.0,
) -> dict:
    return {
        "schema_version": "wu_intraday_settlement_station_observation_v1",
        "status": "PROVEN",
        "station": station,
        "local_date": local_date,
        "native_unit": native_unit,
        "query_role": "settlement",
        "settlement_source_identity_status": "PROVEN",
        "settlement_query_matches_registry": True,
        "collector_code_identity_status": "PROVEN",
        "collector_sha256": "c" * 64,
        "expected_observation_id": station,
        "expected_observation_name": None,
        "observation_ids": [station],
        "observation_names": ["Test station"],
        "observation_count": 12,
        "station_day_max_native": maximum,
        "station_day_max_observed_at_utc": "2026-08-03T13:30:00+00:00",
        "station_day_max_first_seen_at_utc": "2026-08-03T13:45:00+00:00",
        "latest_observation_at_utc": "2026-08-03T13:45:00+00:00",
        "fetched_at_utc": "2026-08-03T13:59:00+00:00",
        "source_payload_sha256": "a" * 64,
        "station_day_max_source_payload_sha256": "a" * 64,
        "provisional_not_final": True,
        "captured_with_book": True,
        "capture_generation_id": "g-airport-v1",
        "all_observations_retained": True,
        "paper_only": True,
        "new_money_authorized": False,
        "decision_influence": False,
        "collector_coverage": {
            "schema_version": "wu_intraday_priority_coverage_v1",
            "priority_source_status": "PROVEN",
            "priority_target_count": 3,
            "priority_selected_count": 3,
            "priority_overflow_count": 0,
            "decision_relevant_coverage_status": "PROVEN",
            "decision_influence": False,
        },
    }


def test_joint_surface_keeps_transition_observation_without_unproven_money() -> None:
    result = build_airport_transition_event(event(), peak_timing=timing())

    assert set(result["strategy_observations"]) == set(STRATEGIES)
    assert abs(result["joint_probability_surface"]["total_probability_mass"] - 1.0) < 1e-9
    assert result["joint_probability_surface"]["mutually_exclusive"] is True
    assert result["strategy_observations"]["PRE_HIT_NEXT_YES"]["status"] == "OBSERVED"
    assert result["single_monetary_shadow_selection"] is None
    candidate = result["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]
    assert candidate["strategy_horizon"] == "TRANSITION_MARK_TO_MARKET"
    assert candidate["probability_semantics"] == "terminal_exact_bucket_probability"
    assert "transition_exit_policy_not_causally_proven" in candidate[
        "monetary_shadow_contract"
    ]["reasons"]
    assert result["paper_only"] is True
    assert result["safety"]["orders_sent"] is False


def test_incompatible_calibration_is_retained_but_cannot_move_shadow_money() -> None:
    source = event()
    source["model"]["calibration_compatibility"] = {
        "status": "BROKEN",
        "reason": "calibration_anchor_model_incompatible_with_forecast_ensemble",
        "forecast_models": ["ifs", "aifs", "herbie"],
        "calibration_anchor_models": ["gfs_seamless"],
    }
    result = build_airport_transition_event(
        source,
        peak_timing=timing(phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"),
    )

    assert result["model"]["calibration_compatibility"]["status"] == "BROKEN"
    assert result["single_monetary_shadow_selection"] is None
    contracts = [
        row["monetary_shadow_contract"]
        for row in result["strategy_candidates"]
    ]
    assert contracts
    assert all(
        "calibration_model_horizon_compatibility_not_proven" in row["reasons"]
        for row in contracts
    )
    health = BUILDER.build_health({
        "capture_generation_id": "g-calibration-broken",
        "events": [result],
    }, {})
    invariant = {
        row["invariant"]: row for row in health["invariants"]
    }["station_specific_calibration_compatibility"]
    assert invariant["status"] == "BROKEN"
    assert "WMKK|2026-08-03" in invariant["reason"]


def test_run_aligned_v2_safe_fallback_does_not_break_health_or_authorize_money() -> None:
    source = event()
    source["model"].update({
        "forecast_mean_c": 31.4055,
        "mean_true_tmax_c": 31.405,
        "calibration_method": "fallback",
        "calibration_sample_size": 0,
        "calibration_compatibility": {
            "status": "BROKEN",
            "reason": "calibration_anchor_run_incompatible_with_forecast_horizon",
            "forecast_models": ["ifs", "aifs"],
            "calibration_anchor_models": ["ifs", "aifs"],
            "models_after_station_day_start": ["ifs", "aifs"],
        },
    })
    result = build_airport_transition_event(
        source,
        peak_timing=timing(phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"),
    )

    assert result["single_monetary_shadow_selection"] is None
    assert all(
        "calibration_model_horizon_compatibility_not_proven"
        in row["monetary_shadow_contract"]["reasons"]
        for row in result["strategy_candidates"]
    )
    health = BUILDER.build_health({
        "capture_generation_id": "g-run-aligned-fallback",
        "source_probability_formula_version": "market_interval_run_aligned_normal_v2",
        "events": [result],
    }, {})
    invariant = {
        row["invariant"]: row for row in health["invariants"]
    }["station_specific_calibration_compatibility"]
    assert invariant["status"] == "PROVEN"
    assert "safely unapplied via v2 fallback" in invariant["reason"]


def test_run_aligned_v2_rejects_broken_compatibility_if_bias_was_applied() -> None:
    source = event()
    source["model"].update({
        "forecast_mean_c": 31.0,
        "mean_true_tmax_c": 32.0,
        "calibration_method": "all_time",
        "calibration_sample_size": 25,
        "calibration_compatibility": {
            "status": "BROKEN",
            "reason": "calibration_anchor_run_incompatible_with_forecast_horizon",
        },
    })
    result = build_airport_transition_event(source, peak_timing=timing())
    health = BUILDER.build_health({
        "capture_generation_id": "g-run-aligned-bad-bias",
        "source_probability_formula_version": "market_interval_run_aligned_normal_v2",
        "events": [result],
    }, {})
    invariant = {
        row["invariant"]: row for row in health["invariants"]
    }["station_specific_calibration_compatibility"]
    assert invariant["status"] == "BROKEN"


def test_hko_reaching_next_degree_is_not_terminal_exact_bucket_proof() -> None:
    source = event()
    source["icao"] = "HKO"
    source["city"] = "Hong Kong"
    source["bucket_rule"] = "one_decimal_floor"
    source["weather"].update({
        "market_station": "HKO",
        "settlement_station": "HKO",
        "nearby_aviation_reference": "VHHH",
        "current_temp_c": 30.7,
        "running_daily_max_c": 30.7,
    })
    source["probability_surface"]["rows"] = [
        {"bucket_label": "30", "probability": .0851},
        {"bucket_label": "31", "probability": .3601},
        {"bucket_label": "32", "probability": .3285},
        {"bucket_label": "33", "probability": .1775},
        {"bucket_label": "34", "probability": .0488},
    ]
    role_labels = {
        "current_yes": "30",
        "current_no": "30",
        "higher_step_1_yes": "31",
        "higher_step_2_yes": "32",
        "higher_step_1_no": "31",
    }
    for quote_row in source["market_ladder"]:
        label = role_labels[str(quote_row["role"])]
        quote_row["bucket_label"] = label
        quote_row["bucket_market_unit"] = float(label)
        quote_row["token_id"] = f"{str(quote_row['side']).lower()}-{label}"
    hko_timing = {
        **timing(),
        "station": "HKO",
        "minutes_to_peak": {"p10": -5, "p50": 107, "p90": 258},
    }

    result = build_airport_transition_event(source, peak_timing=hko_timing)

    candidate = result["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]
    assert candidate["bucket_label"] == "31"
    assert candidate["strategy_horizon"] == "TRANSITION_MARK_TO_MARKET"
    assert candidate["weather_probability"] == .3601
    assert candidate["monetary_shadow_contract"]["status"] == "OBSERVATION_ONLY"
    assert result["single_monetary_shadow_selection"] is None

def test_transition_exit_policy_status_without_replay_identity_is_not_proven() -> None:
    result = build_airport_transition_event(
        event(), peak_timing=timing(),
        transition_exit_policy={"status": "PROVEN"},
    )

    contract = result["strategy_observations"]["PRE_HIT_NEXT_YES"][
        "candidate"
    ]["monetary_shadow_contract"]
    assert contract["status"] == "OBSERVATION_ONLY"
    assert "transition_exit_policy_not_causally_proven" in contract["reasons"]


def test_health_breaks_on_transition_position_without_replay_identity() -> None:
    health = BUILDER.build_health({
        "capture_generation_id": "g-horizon-violation",
        "events": [],
        "portfolio_actions": [],
    }, {
        "active_positions": {
            "HKO|2026-08-06": {
                "strategy": "PRE_HIT_NEXT_YES",
                "entry_monetary_shadow_contract": {
                    "status": "ELIGIBLE",
                    "contract_version": BUILDER.MONEY_CONTRACT_VERSION,
                    "transition_exit_policy": {"status": "PROVEN"},
                },
            }
        }
    })

    invariant = next(
        row for row in health["invariants"]
        if row["invariant"]
        == "transition_signal_not_used_as_terminal_settlement_edge"
    )
    assert invariant["status"] == "BROKEN"
    assert health["overall_status"] == "BROKEN"


def test_stale_over_five_minutes_is_retained_but_not_executable() -> None:
    result = build_airport_transition_event(event(stale_next=True), peak_timing=timing())
    candidate = result["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]

    assert candidate["quote"]["best_ask"] == .10
    assert candidate["economics"]["freshness"]["status"] == "stale_quote"
    assert candidate["economics"]["entry_status"] == "not_executable"


def test_missing_bid_is_never_fabricated() -> None:
    result = build_airport_transition_event(event(missing_next_bid=True), peak_timing=timing())
    candidate = result["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]

    assert candidate["quote"]["best_bid"] is None
    assert candidate["economics"]["exit_status"] == "missing_bid"
    assert candidate["economics"]["immediate_exit_pnl_usd"] is None


def test_guangzhou_source_gap_keeps_same_station_aviation_max_visible() -> None:
    source = event()
    source.update({"icao": "ZGGG", "city": "Guangzhou", "source_status": "source_missing"})
    source["weather"] = {
        "current_temp_c": None,
        "running_daily_max_c": None,
        "official_history_running_daily_max_c": None,
        "operational_running_daily_max_c": None,
        "aviation_context": {"running_daily_max_c": 32.0, "current_temp_c": 32.0},
    }
    source["ladder_roles"] = {}
    source["strategy_roles"] = {}

    result = build_airport_transition_event(source, peak_timing=None)

    assert result["source_integrity"]["code"] == "SOURCE_MISSING_WITH_AVIATION_CONTEXT"
    assert result["source_integrity"]["aviation_running_daily_max_c"] == 32.0
    assert result["source_integrity"]["all_observations_retained"] is True
    assert result["single_monetary_shadow_selection"] is None
    assert result["selection_status"] == "NO_EVIDENCE"


def test_same_station_daily_max_conflict_is_not_silent_green() -> None:
    source = event()
    source.update({"icao": "WSSS", "city": "Singapore", "source_status": "complete"})
    source["weather"].update({
        "official_history_running_daily_max_c": 33.0,
        "operational_running_daily_max_c": 32.0,
        "running_daily_max_c": 33.0,
        "official_history_finalized": True,
        "aviation_context": {"running_daily_max_c": 32.0},
    })

    integrity = source_integrity_observation(source)
    result = build_airport_transition_event(
        source, peak_timing=timing(),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )

    assert integrity["code"] == "SETTLEMENT_SOURCE_CONFLICT"
    assert integrity["status"] == "NO_EVIDENCE"
    assert result["strategy_observations"]["CONFIRMED_FACT_LAG_YES"]["status"] == "NO_EVIDENCE"
    assert result["single_monetary_shadow_selection"] is None


def test_preliminary_daily_summary_divergence_is_visible_but_not_decisive() -> None:
    source = event()
    source["weather"].update({
        "official_history_running_daily_max_c": 38.0,
        "official_history_finalized": False,
        "operational_running_daily_max_c": 37.0,
        "running_daily_max_c": 37.0,
        "aviation_context": {"running_daily_max_c": 38.0},
    })

    integrity = source_integrity_observation(source)

    assert integrity["status"] == "PROVEN"
    assert integrity["code"] == "SOURCE_ALIGNED_WITH_PROVISIONAL_DIVERGENCE"
    assert integrity["conflicts"] == []
    assert "official_history_vs_operational_running_max" in integrity[
        "provisional_conflicts"
    ]


def test_hourly_metar_cadence_age_is_visible_without_silent_green() -> None:
    source = event()
    source["weather"].update({
        "source": "accumulated_metar",
        "observation_age_minutes": 38.0,
        "max_observation_age_minutes": 90.0,
    })

    integrity = source_integrity_observation(source)

    assert integrity["status"] == "PROVEN"
    assert integrity["code"] == "SOURCE_ALIGNED_CADENCE_AGED"
    assert integrity["source_age_minutes"] == 38.0
    assert "older than 30 minutes" in integrity["reason"]


def test_health_exposes_source_gap_with_aviation_context() -> None:
    source = event()
    source["source_status"] = "source_missing"
    source["weather"].update({
        "running_daily_max_c": None,
        "aviation_context": {"running_daily_max_c": 32.0},
    })
    payload, state = BUILDER.build_payload(
        {"capture_generation_id": "g-source-gap", "events": [source]},
        {"rows": [timing()]}, {}, stake_usd=1.0, fee_rate=.05,
    )
    health = BUILDER.build_health(payload, state)

    invariant = next(
        row for row in health["invariants"]
        if row["invariant"] == "source_integrity_no_silent_green"
    )
    assert invariant["status"] == "NO_EVIDENCE"
    assert "SOURCE_MISSING_WITH_AVIATION_CONTEXT" in invariant["reason"]
    assert health["overall_status"] == "NO_EVIDENCE"


def test_past_event_waiting_closeout_does_not_poison_active_source_health() -> None:
    current = {
        "icao": "LTAC",
        "local_date": "2026-08-07",
        "source_status": "complete",
        "source_integrity": {"status": "PROVEN", "code": "SOURCE_ALIGNED"},
        "joint_probability_surface": {
            "status": "available",
            "total_probability_mass": 1.0,
        },
        "model": {"calibration_compatibility": {"status": "PROVEN"}},
        "strategy_observations": {name: {} for name in STRATEGIES},
    }
    past = {
        "icao": "LTAC",
        "local_date": "2026-08-06",
        "source_status": "past_event_pending_closeout",
        "source_integrity": {
            "status": "NO_EVIDENCE",
            "code": "SOURCE_EVIDENCE_INCOMPLETE",
        },
        "joint_probability_surface": {
            "status": "available",
            "total_probability_mass": 1.0,
        },
        "model": {"calibration_compatibility": {"status": "PROVEN"}},
        "strategy_observations": {name: {} for name in STRATEGIES},
    }

    health = BUILDER.build_health(
        {"capture_generation_id": "g-closeout", "events": [current, past]},
        {},
    )
    invariants = {
        row["invariant"]: row for row in health["invariants"]
    }
    assert invariants["source_aligned_weather"]["status"] == "PROVEN"
    assert "past_event_pending_closeout=1" in invariants[
        "source_aligned_weather"
    ]["reason"]
    assert invariants["source_integrity_no_silent_green"]["status"] == (
        "PROVEN"
    )


def test_cheap_ask_does_not_turn_one_dollar_into_one_thousand_shares() -> None:
    source = event()
    cheap = source["ladder_roles"]["higher_step_1_yes"]
    cheap.update({
        "best_ask": .001, "best_bid": None, "spread": None,
        "asks_top": [{"price": .001, "size": 5000.0}], "bids_top": [],
    })
    result = build_airport_transition_event(source, peak_timing=timing())
    candidate = result["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]

    assert candidate["economics"]["shares"] == 20.0
    assert candidate["economics"]["allocated_stake_usd"] == .02
    assert candidate["economics"]["size_status"] == "share_capped"


def test_cheap_tail_cannot_choose_degree_over_stronger_weather_probability() -> None:
    source = event()
    source["probability_surface"]["rows"] = [
        {"bucket_label": "31", "probability": .05},
        {"bucket_label": "32", "probability": .75},
        {"bucket_label": "33", "probability": .20},
    ]
    tail = source["ladder_roles"]["higher_step_2_yes"]
    tail.update({
        "best_ask": .001,
        "best_bid": None,
        "spread": None,
        "asks_top": [{"price": .001, "size": 5000.0}],
        "bids_top": [],
    })

    result = build_airport_transition_event(source, peak_timing=timing())
    candidate = result["strategy_observations"]["EARLY_FORECAST_VALUE"]["candidate"]

    assert candidate["bucket_label"] == "32"
    assert candidate["degree_selection_basis"] == "highest_weather_probability"
    assert candidate["price_used_for_degree_selection"] is False
    assert len(result["strategy_candidates"]) >= 1
    assert result["all_observations_retained"] is True


def test_post_peak_upper_no_uses_real_plus_one_no_book() -> None:
    timing_row = timing(
        phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
    )
    timing_row["minutes_to_peak"]["p90"] = -20
    result = build_airport_transition_event(
        event(), peak_timing=timing_row
    )
    observer = result["strategy_observations"]["POST_PEAK_UPPER_NO"]

    assert observer["status"] == "OBSERVED"
    assert observer["candidate"]["role"] == "higher_step_1_no"
    assert observer["candidate"]["token_id"] == "no-32"
    risk = observer["candidate"]["monetary_shadow_contract"][
        "strategy_risk_diagnostics"
    ]
    assert risk["status"] == "NO_EVIDENCE"
    assert risk["risk_class"] == "POST_PEAK_LATE_CROSS"
    assert risk["risk_present"] is True
    assert risk["candidate_gap_market_units"] == 1.0
    assert risk["minutes_after_p90"] == 20.0
    assert risk["late_cross_probability_status"] == "NO_EVIDENCE"
    assert risk["decision_influence"] is False


def test_same_station_physical_max_keeps_upper_no_as_observation_only() -> None:
    source = event()
    source.update({"icao": "ZGGG", "city": "Guangzhou"})
    source["weather"].update({
        "market_station": "ZGGG",
        "settlement_station": "ZGGG",
        "running_daily_max_c": 31.0,
        "operational_running_daily_max_c": 31.0,
        "aviation_context": {
            "station": "ZGGG",
            "running_daily_max_c": 32.0,
            "observation_utc": "2026-08-03T13:59:00+00:00",
            "decision_influence": False,
        },
    })

    zggg_timing = timing(
        phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
    )
    zggg_timing["station"] = "ZGGG"
    result = build_airport_transition_event(
        source,
        peak_timing=zggg_timing,
    )
    candidate = result["strategy_observations"]["POST_PEAK_UPPER_NO"][
        "candidate"
    ]

    assert candidate["observer_status"] == "OBSERVED"
    assert candidate["monetary_shadow_contract"]["status"] == "OBSERVATION_ONLY"
    assert "same_station_physical_max_reached_candidate_bucket" in candidate[
        "monetary_shadow_contract"
    ]["reasons"]
    assert candidate["monetary_shadow_contract"][
        "same_station_physical_bucket"
    ]["candidate_bucket_physically_reached"] is True
    assert result["single_monetary_shadow_selection"] is None


def test_settlement_source_exact_bucket_keeps_upper_no_observation_only() -> None:
    """A missed fast high-water cannot reopen NO on an already printed bucket."""

    source = event()
    source.update({"icao": "WSSS", "city": "Singapore"})
    source["weather"].update({
        "market_station": "WSSS",
        "settlement_station": "WSSS",
        "running_daily_max_c": 31.0,
        "operational_running_daily_max_c": 31.0,
        "official_history_running_daily_max_c": 32.0,
        "official_history_finalized": False,
        "official_history_confirm_status": "current_day_summary_open",
        "aviation_context": {
            "station": "WSSS",
            "running_daily_max_c": 31.0,
            "observation_utc": "2026-08-03T13:59:00+00:00",
            "decision_influence": False,
        },
    })

    timing_row = timing(
        phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
    )
    timing_row["station"] = "WSSS"
    result = build_airport_transition_event(source, peak_timing=timing_row)
    candidate = result["strategy_observations"]["POST_PEAK_UPPER_NO"][
        "candidate"
    ]
    contract = candidate["monetary_shadow_contract"]

    assert candidate["bucket_label"] == "32"
    assert contract["settlement_source_candidate_confirmation"][
        "candidate_bucket_confirmed"
    ] is True
    assert contract["same_station_physical_bucket"][
        "candidate_bucket_physically_reached"
    ] is False
    assert contract["status"] == "OBSERVATION_ONLY"
    assert "settlement_source_candidate_bucket_reached" in contract[
        "reasons"
    ]
    assert result["single_monetary_shadow_selection"] is None


def test_settlement_source_higher_bucket_does_not_block_lower_bucket_no() -> None:
    """A maximum above the candidate supports, rather than contradicts, NO."""

    source = event()
    source["weather"].update({
        "running_daily_max_c": 31.0,
        "operational_running_daily_max_c": 31.0,
        "official_history_running_daily_max_c": 33.0,
        "official_history_finalized": False,
        "official_history_confirm_status": "current_day_summary_open",
    })
    timing_row = timing(
        phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
    )

    result = build_airport_transition_event(source, peak_timing=timing_row)
    candidate = result["strategy_observations"]["POST_PEAK_UPPER_NO"][
        "candidate"
    ]
    contract = candidate["monetary_shadow_contract"]

    assert candidate["bucket_label"] == "32"
    assert contract["settlement_source_candidate_confirmation"][
        "candidate_bucket_confirmed"
    ] is False
    assert "settlement_source_candidate_bucket_reached" not in contract[
        "reasons"
    ]
    assert contract["status"] == "ELIGIBLE"


def test_wrong_day_settlement_source_cannot_block_upper_no() -> None:
    source = event()
    source["weather"].update({
        "date_aligned": False,
        "running_daily_max_c": 31.0,
        "operational_running_daily_max_c": None,
        "official_history_running_daily_max_c": 32.0,
        "official_history_confirm_status": "current_day_summary_open",
    })
    timing_row = timing(
        phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
    )

    result = build_airport_transition_event(source, peak_timing=timing_row)
    candidate = result["strategy_observations"]["POST_PEAK_UPPER_NO"][
        "candidate"
    ]
    confirmation = candidate["monetary_shadow_contract"][
        "settlement_source_candidate_confirmation"
    ]

    assert confirmation["status"] == "NO_EVIDENCE"
    assert confirmation["date_aligned"] is False
    assert confirmation["reason"] == "settlement_source_date_mismatch"
    assert "settlement_source_candidate_bucket_reached" not in candidate[
        "monetary_shadow_contract"
    ]["reasons"]


def test_wrong_day_hko_max_cannot_confirm_candidate_bucket() -> None:
    source = event()
    source.update({"icao": "HKO", "bucket_rule": "one_decimal_floor"})
    source["weather"].update({
        "market_station": "HKO",
        "settlement_station": "HKO",
        "date_aligned": False,
        "hko_running_daily_max_c": 32.2,
        "operational_running_daily_max_c": None,
        "official_history_running_daily_max_c": None,
        "aviation_context": {
            "station": "VHHH",
            "running_daily_max_c": 32.2,
            "decision_influence": False,
        },
    })
    candidate = {
        "quote": {"bucket_market_unit": 32.0},
    }

    confirmation = _settlement_source_candidate_confirmation(
        source, candidate
    )

    assert confirmation["status"] == "NO_EVIDENCE"
    assert confirmation["date_aligned"] is False
    assert confirmation["running_daily_max_c"] is None
    assert confirmation["source_role"] == "hko_regional_weather_running_max"


def test_same_station_aviation_high_water_survives_later_source_regression() -> None:
    state: dict = {}
    timing_row = {
        **timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
        ),
        "timezone": "Asia/Kuala_Lumpur",
    }
    first = event()
    first["weather"]["operational_running_daily_max_c"] = 31.0
    first["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 32.0,
        "observation_utc": "2026-08-03T06:00:00+00:00",
        "decision_influence": False,
    }
    BUILDER.update_capture_coverage(
        state,
        [first],
        {("WMKK", "2026-08-03"): timing_row},
        capture_at=datetime(2026, 8, 3, 6, 1, tzinfo=timezone.utc),
        capture_generation_id="generation-1",
    )
    assert first["weather"]["same_station_aviation_high_water"][
        "running_daily_max_c"
    ] == 32.0

    regressed = event()
    regressed["weather"]["operational_running_daily_max_c"] = 31.0
    regressed["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 31.0,
        "observation_utc": "2026-08-03T06:05:00+00:00",
        "decision_influence": False,
    }
    BUILDER.update_capture_coverage(
        state,
        [regressed],
        {("WMKK", "2026-08-03"): timing_row},
        capture_at=datetime(2026, 8, 3, 6, 6, tzinfo=timezone.utc),
        capture_generation_id="generation-2",
    )
    retained = regressed["weather"]["same_station_aviation_high_water"]
    assert retained["running_daily_max_c"] == 32.0
    assert retained["latest_reported_running_daily_max_c"] == 31.0
    assert retained["source_regression_detected"] is True
    assert retained["latest_snapshot_consistency_status"] == "NO_EVIDENCE"

    result = build_airport_transition_event(
        regressed,
        peak_timing=timing_row,
    )
    candidate = result["strategy_observations"]["POST_PEAK_UPPER_NO"][
        "candidate"
    ]
    physical = candidate["monetary_shadow_contract"][
        "same_station_physical_bucket"
    ]
    assert physical["current_snapshot_running_daily_max_c"] == 31.0
    assert physical["retained_station_day_high_water_c"] == 32.0
    assert physical["candidate_bucket_physically_reached"] is True
    assert physical["source_regression_detected"] is True
    assert candidate["monetary_shadow_contract"]["status"] == "OBSERVATION_ONLY"
    assert result["single_monetary_shadow_selection"] is None

    repeated = event()
    repeated["weather"]["operational_running_daily_max_c"] = 31.0
    repeated["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 31.0,
        "observation_utc": "2026-08-03T06:05:00+00:00",
        "decision_influence": False,
    }
    BUILDER.update_capture_coverage(
        state,
        [repeated],
        {("WMKK", "2026-08-03"): timing_row},
        capture_at=datetime(2026, 8, 3, 6, 7, tzinfo=timezone.utc),
        capture_generation_id="generation-2-repeat",
    )
    repeated_evidence = repeated["weather"][
        "same_station_aviation_high_water"
    ]
    assert repeated_evidence["latest_source_regression_detected"] is True
    assert repeated_evidence["source_regression_count"] == 1

    alignment = BUILDER._active_position_weather_alignment(
        result,
        {
            "icao": "WMKK",
            "settlement_station": "WMKK",
            "market_date": "2026-08-03",
            "market_temperature_unit": "C",
            "bucket_rule": "nearest_integer",
            "bucket_label": "32",
            "side": "NO",
        },
    )
    assert alignment["status"] == "NO_EVIDENCE"
    assert alignment["reason"] == (
        "same_station_aviation_high_water_adverse_to_active_position"
    )
    assert alignment["same_station_aviation_high_water_c"] == 32.0

    recovered = event()
    recovered["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 32.0,
        "observation_utc": "2026-08-03T06:10:00+00:00",
        "decision_influence": False,
    }
    BUILDER.update_capture_coverage(
        state,
        [recovered],
        {("WMKK", "2026-08-03"): timing_row},
        capture_at=datetime(2026, 8, 3, 6, 11, tzinfo=timezone.utc),
        capture_generation_id="generation-3",
    )
    recovered_evidence = recovered["weather"][
        "same_station_aviation_high_water"
    ]
    assert recovered_evidence["source_regression_detected"] is True
    assert recovered_evidence["latest_source_regression_detected"] is False
    assert recovered_evidence["source_regression_count"] == 1
    assert recovered_evidence["maximum_source_regression_delta_c"] == 1.0
    recovered_result = build_airport_transition_event(
        recovered,
        peak_timing=timing_row,
    )
    assert recovered_result["source_integrity"]["status"] == "PROVEN"
    assert recovered_result["source_integrity"][
        "aviation_source_regression_detected"
    ] is False
    assert recovered_result["source_integrity"][
        "aviation_historical_source_regression_detected"
    ] is True
    assert recovered_result["source_integrity"]["monetary_status"] == (
        "NO_EVIDENCE"
    )
    assert recovered_result["source_integrity"]["monetary_code"] == (
        "AVIATION_HISTORICAL_RUNNING_MAX_REGRESSION_RETAINED"
    )

    second_recovery = event()
    second_recovery["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 32.0,
        "observation_utc": "2026-08-03T06:15:00+00:00",
        "decision_influence": False,
    }
    BUILDER.update_capture_coverage(
        state,
        [second_recovery],
        {("WMKK", "2026-08-03"): timing_row},
        capture_at=datetime(2026, 8, 3, 6, 16, tzinfo=timezone.utc),
        capture_generation_id="generation-4",
    )
    recovery_contract = second_recovery["weather"][
        "same_station_aviation_high_water"
    ]["source_regression_recovery_contract"]
    assert recovery_contract["status"] == "PROVEN"
    assert recovery_contract["version"] == "two_distinct_causal_observations_v2"
    assert recovery_contract["observed_streak"] == 2
    second_recovery_result = build_airport_transition_event(
        second_recovery,
        peak_timing=timing_row,
    )
    assert second_recovery_result["source_integrity"]["monetary_status"] == (
        "PROVEN"
    )
    assert second_recovery_result["source_integrity"]["monetary_code"] == (
        "AVIATION_SOURCE_REGRESSION_CAUSALLY_RECOVERED"
    )

    malformed = deepcopy(second_recovery)
    malformed_contract = malformed["weather"][
        "same_station_aviation_high_water"
    ]["source_regression_recovery_contract"]
    malformed_contract["observations"][1]["observation_utc"] = (
        malformed_contract["observations"][0]["observation_utc"]
    )
    malformed_result = build_airport_transition_event(
        malformed,
        peak_timing=timing_row,
    )
    assert malformed_result["source_integrity"]["monetary_status"] == (
        "NO_EVIDENCE"
    )
    assert malformed_result["source_integrity"][
        "aviation_source_regression_recovery"
    ]["consumer_validation_status"] == "NO_EVIDENCE"

    future = deepcopy(second_recovery)
    future_contract = future["weather"][
        "same_station_aviation_high_water"
    ]["source_regression_recovery_contract"]
    future_contract["observations"][0]["observation_utc"] = (
        "2099-08-03T06:10:00+00:00"
    )
    future_contract["observations"][1]["observation_utc"] = (
        "2099-08-03T06:15:00+00:00"
    )
    future_result = build_airport_transition_event(
        future,
        peak_timing=timing_row,
    )
    assert future_result["source_integrity"]["monetary_status"] == (
        "NO_EVIDENCE"
    )
    assert future_result["source_integrity"][
        "aviation_source_regression_recovery"
    ]["consumer_validation_status"] == "NO_EVIDENCE"


def test_repeated_same_recovery_observation_does_not_escape_quarantine() -> None:
    state: dict = {}
    timing_row = {**timing(), "timezone": "Asia/Kuala_Lumpur"}
    high = event()
    high["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 32.0,
        "observation_utc": "2026-08-03T06:00:00+00:00",
        "decision_influence": False,
    }
    low = event()
    low["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 31.0,
        "observation_utc": "2026-08-03T06:05:00+00:00",
        "decision_influence": False,
    }
    recovered = event()
    recovered["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 32.0,
        "observation_utc": "2026-08-03T06:10:00+00:00",
        "decision_influence": False,
    }
    repeated_recovery = event()
    repeated_recovery["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 32.0,
        "observation_utc": "2026-08-03T06:10:00+00:00",
        "decision_influence": False,
    }
    for generation, raw, capture_at in (
        ("g-high", high, datetime(2026, 8, 3, 6, 1, tzinfo=timezone.utc)),
        ("g-low", low, datetime(2026, 8, 3, 6, 6, tzinfo=timezone.utc)),
        ("g-recover", recovered, datetime(2026, 8, 3, 6, 11, tzinfo=timezone.utc)),
        ("g-repeat", repeated_recovery, datetime(2026, 8, 3, 6, 12, tzinfo=timezone.utc)),
    ):
        BUILDER.update_capture_coverage(
            state,
            [raw],
            {("WMKK", "2026-08-03"): timing_row},
            capture_at=capture_at,
            capture_generation_id=generation,
        )

    contract = repeated_recovery["weather"]["same_station_aviation_high_water"][
        "source_regression_recovery_contract"
    ]
    assert contract["status"] == "NO_EVIDENCE"
    assert contract["observed_streak"] == 1


def test_nearby_hko_aviation_context_never_enters_retained_high_water() -> None:
    state: dict = {}
    source = event()
    source["icao"] = "HKO"
    source["local_date"] = "2026-08-03"
    source["weather"].update({
        "market_station": "HKO",
        "settlement_station": "HKO",
        "aviation_context": {
            "station": "VHHH",
            "role": "nearby_aviation_reference",
            "cannot_set_hko_maximum": True,
            "running_daily_max_c": 33.0,
            "observation_utc": "2026-08-03T06:00:00+00:00",
            "decision_influence": False,
        },
    })
    BUILDER.update_capture_coverage(
        state,
        [source],
        {("HKO", "2026-08-03"): {"timezone": "Asia/Hong_Kong"}},
        capture_at=datetime(2026, 8, 3, 6, 1, tzinfo=timezone.utc),
        capture_generation_id="generation-hko",
    )

    assert "same_station_aviation_high_water" not in source["weather"]
    assert "same_station_aviation_high_water" not in state[
        "capture_coverage"
    ]["HKO|2026-08-03"]


def test_journal_migration_recovers_predeploy_station_day_high_water(
    tmp_path: Path,
) -> None:
    journal_dir = tmp_path / "journal"
    journal_dir.mkdir()
    historical = event()
    historical["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 32.0,
        "observation_utc": "2026-08-03T06:00:00+00:00",
        "decision_influence": False,
    }
    (journal_dir / "airport_degree_transition_2026-08-03.jsonl").write_text(
        json.dumps({
            "capture_generation_id": "historical-generation",
            "captured_at_utc": "2026-08-03T06:01:00+00:00",
            "events": [historical],
        }) + "\n",
        encoding="utf-8",
    )
    current = event()
    current["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 31.0,
        "observation_utc": "2026-08-03T06:05:00+00:00",
        "decision_influence": False,
    }
    timing_row = {
        **timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
        ),
        "timezone": "Asia/Kuala_Lumpur",
    }
    state: dict = {}
    migration = BUILDER.backfill_same_station_aviation_high_water_from_journal(
        state,
        journal_dir,
        [current],
        {("WMKK", "2026-08-03"): timing_row},
    )

    assert migration["status"] == "PROVEN"
    assert migration["recovered_station_dates"] == ["WMKK|2026-08-03"]
    assert migration["journal_mutated"] is False
    assert state["capture_coverage"]["WMKK|2026-08-03"][
        "same_station_aviation_high_water"
    ]["running_daily_max_c"] == 32.0

    payload, state = BUILDER.build_payload(
        {
            "capture_generation_id": "current-generation",
            "captured_at_utc": "2026-08-03T06:06:00+00:00",
            "events": [current],
        },
        {"rows": [timing_row]},
        state,
        stake_usd=1.0,
        fee_rate=.05,
        decision_at=datetime(2026, 8, 3, 6, 6, tzinfo=timezone.utc),
    )
    recovered = payload["events"][0]["weather"][
        "same_station_aviation_high_water"
    ]
    assert recovered["running_daily_max_c"] == 32.0
    assert recovered["latest_reported_running_daily_max_c"] == 31.0
    assert recovered["source_regression_detected"] is True

    repeated = BUILDER.backfill_same_station_aviation_high_water_from_journal(
        state,
        journal_dir,
        [current],
        {("WMKK", "2026-08-03"): timing_row},
    )
    assert repeated["status"] == "not_needed"
    assert repeated["rows_scanned"] == 0


def test_journal_migration_reads_only_new_tail_after_no_evidence_attempt(
    tmp_path: Path,
) -> None:
    journal_dir = tmp_path / "journal"
    journal_dir.mkdir()
    journal = journal_dir / "airport_degree_transition_2026-08-03.jsonl"
    journal.write_text(
        json.dumps({
            "capture_generation_id": "no-evidence-generation",
            "captured_at_utc": "2026-08-03T05:01:00+00:00",
            "events": [],
        }) + "\n",
        encoding="utf-8",
    )
    current = event()
    current["weather"].pop("aviation_context", None)
    timing_row = {
        **timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
        ),
        "timezone": "Asia/Kuala_Lumpur",
    }
    state: dict = {}

    first = BUILDER.backfill_same_station_aviation_high_water_from_journal(
        state,
        journal_dir,
        [current],
        {("WMKK", "2026-08-03"): timing_row},
    )
    assert first["status"] == "NO_EVIDENCE"
    assert first["rows_scanned"] == 1

    unchanged = (
        BUILDER.backfill_same_station_aviation_high_water_from_journal(
            state,
            journal_dir,
            [current],
            {("WMKK", "2026-08-03"): timing_row},
        )
    )
    assert unchanged["status"] == "not_needed"
    assert unchanged["rows_scanned"] == 0

    historical = event()
    historical["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 32.0,
        "observation_utc": "2026-08-03T06:00:00+00:00",
        "decision_influence": False,
    }
    with journal.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({
            "capture_generation_id": "new-evidence-generation",
            "captured_at_utc": "2026-08-03T06:01:00+00:00",
            "events": [historical],
        }) + "\n")

    incremental = (
        BUILDER.backfill_same_station_aviation_high_water_from_journal(
            state,
            journal_dir,
            [current],
            {("WMKK", "2026-08-03"): timing_row},
        )
    )
    assert incremental["status"] == "PROVEN"
    assert incremental["rows_scanned"] == 1
    assert state["capture_coverage"]["WMKK|2026-08-03"][
        "same_station_aviation_high_water"
    ]["running_daily_max_c"] == 32.0


def test_completed_migration_baselines_new_nonactive_day_then_reads_tail(
    tmp_path: Path,
) -> None:
    journal_dir = tmp_path / "journal"
    journal_dir.mkdir()
    journal = journal_dir / "airport_degree_transition_2026-08-03.jsonl"
    historical = event()
    historical["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 32.0,
        "observation_utc": "2026-08-03T06:00:00+00:00",
        "decision_influence": False,
    }
    journal.write_text(json.dumps({
        "capture_generation_id": "pre-baseline-generation",
        "captured_at_utc": "2026-08-03T06:01:00+00:00",
        "events": [historical],
    }) + "\n", encoding="utf-8")
    initial_size = journal.stat().st_size
    current = event()
    current["weather"].pop("aviation_context", None)
    timing_row = {
        **timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
        ),
        "timezone": "Asia/Kuala_Lumpur",
    }
    state = {
        "same_station_aviation_high_water_migration": {
            "schema_version": (
                "same_station_aviation_high_water_migration_v1"
            ),
            "attempted_station_dates": ["WSSS|2026-08-03"],
            "initial_historical_backfill_completed": True,
        },
    }

    baseline = (
        BUILDER.backfill_same_station_aviation_high_water_from_journal(
            state,
            journal_dir,
            [current],
            {("WMKK", "2026-08-03"): timing_row},
        )
    )
    assert baseline["status"] == "not_needed"
    assert baseline["rows_scanned"] == 0
    assert baseline["baseline_initialized_station_dates"] == [
        "WMKK|2026-08-03"
    ]
    migration = state["same_station_aviation_high_water_migration"]
    assert "WMKK|2026-08-03" in migration["attempted_station_dates"]
    assert migration["journal_offsets_by_station_date"][
        "WMKK|2026-08-03"
    ][str(journal)] == initial_size
    assert "same_station_aviation_high_water" not in (
        state.get("capture_coverage", {}).get("WMKK|2026-08-03", {})
    )

    newer = event()
    newer["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 33.0,
        "observation_utc": "2026-08-03T06:05:00+00:00",
        "decision_influence": False,
    }
    with journal.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({
            "capture_generation_id": "post-baseline-generation",
            "captured_at_utc": "2026-08-03T06:06:00+00:00",
            "events": [newer],
        }) + "\n")

    incremental = (
        BUILDER.backfill_same_station_aviation_high_water_from_journal(
            state,
            journal_dir,
            [current],
            {("WMKK", "2026-08-03"): timing_row},
        )
    )
    assert incremental["status"] == "PROVEN"
    assert incremental["rows_scanned"] == 1
    assert state["capture_coverage"]["WMKK|2026-08-03"][
        "same_station_aviation_high_water"
    ]["running_daily_max_c"] == 33.0


def test_completed_migration_still_scans_new_active_legacy_day(
    tmp_path: Path,
) -> None:
    journal_dir = tmp_path / "journal"
    journal_dir.mkdir()
    historical = event()
    historical["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 32.0,
        "observation_utc": "2026-08-03T06:00:00+00:00",
        "decision_influence": False,
    }
    (journal_dir / "airport_degree_transition_2026-08-03.jsonl").write_text(
        json.dumps({
            "capture_generation_id": "active-legacy-generation",
            "captured_at_utc": "2026-08-03T06:01:00+00:00",
            "events": [historical],
        }) + "\n",
        encoding="utf-8",
    )
    timing_row = {
        **timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
        ),
        "timezone": "Asia/Kuala_Lumpur",
    }
    state = {
        "active_positions": {"WMKK|2026-08-03": {"status": "OPEN"}},
        "same_station_aviation_high_water_migration": {
            "schema_version": (
                "same_station_aviation_high_water_migration_v1"
            ),
            "attempted_station_dates": ["WSSS|2026-08-03"],
            "initial_historical_backfill_completed": True,
        },
    }

    recovered = (
        BUILDER.backfill_same_station_aviation_high_water_from_journal(
            state,
            journal_dir,
            [],
            {("WMKK", "2026-08-03"): timing_row},
        )
    )
    assert recovered["status"] == "PROVEN"
    assert recovered["rows_scanned"] == 1
    assert recovered["recovered_station_dates"] == ["WMKK|2026-08-03"]
    assert state["capture_coverage"]["WMKK|2026-08-03"][
        "same_station_aviation_high_water"
    ]["running_daily_max_c"] == 32.0


def test_completed_migration_does_not_skip_partial_jsonl_tail(
    tmp_path: Path,
) -> None:
    journal_dir = tmp_path / "journal"
    journal_dir.mkdir()
    journal = journal_dir / "airport_degree_transition_2026-08-03.jsonl"
    historical = event()
    historical["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 32.0,
        "observation_utc": "2026-08-03T06:00:00+00:00",
        "decision_influence": False,
    }
    journal.write_text(json.dumps({
        "capture_generation_id": "partial-generation",
        "captured_at_utc": "2026-08-03T06:01:00+00:00",
        "events": [historical],
    }), encoding="utf-8")
    current = event()
    current["weather"].pop("aviation_context", None)
    timing_row = {
        **timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
        ),
        "timezone": "Asia/Kuala_Lumpur",
    }
    state = {
        "same_station_aviation_high_water_migration": {
            "schema_version": (
                "same_station_aviation_high_water_migration_v1"
            ),
            "attempted_station_dates": ["WSSS|2026-08-03"],
            "initial_historical_backfill_completed": True,
        },
    }

    baseline = (
        BUILDER.backfill_same_station_aviation_high_water_from_journal(
            state,
            journal_dir,
            [current],
            {("WMKK", "2026-08-03"): timing_row},
        )
    )
    assert baseline["rows_scanned"] == 0
    assert state["same_station_aviation_high_water_migration"][
        "journal_offsets_by_station_date"
    ]["WMKK|2026-08-03"][str(journal)] == 0

    with journal.open("a", encoding="utf-8") as stream:
        stream.write("\n")
    recovered = (
        BUILDER.backfill_same_station_aviation_high_water_from_journal(
            state,
            journal_dir,
            [current],
            {("WMKK", "2026-08-03"): timing_row},
        )
    )
    assert recovered["status"] == "PROVEN"
    assert recovered["rows_scanned"] == 1
    assert state["capture_coverage"]["WMKK|2026-08-03"][
        "same_station_aviation_high_water"
    ]["running_daily_max_c"] == 32.0


def test_existing_v1_attempt_bootstraps_eof_and_active_legacy_can_backfill(
    tmp_path: Path,
) -> None:
    journal_dir = tmp_path / "journal"
    journal_dir.mkdir()
    journal = journal_dir / "airport_degree_transition_2026-08-03.jsonl"
    historical = event()
    historical["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 32.0,
        "observation_utc": "2026-08-03T06:00:00+00:00",
        "decision_influence": False,
    }
    journal.write_text(
        json.dumps({
            "capture_generation_id": "already-scanned-generation",
            "captured_at_utc": "2026-08-03T06:01:00+00:00",
            "events": [historical],
        }) + "\n",
        encoding="utf-8",
    )
    timing_row = {
        **timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
        ),
        "timezone": "Asia/Kuala_Lumpur",
    }
    state = {
        "active_positions": {"WMKK|2026-08-03": {"status": "OPEN"}},
        "same_station_aviation_high_water_migration": {
            "schema_version": (
                "same_station_aviation_high_water_migration_v1"
            ),
            "attempted_station_dates": ["WMKK|2026-08-03"],
        },
    }

    upgraded = (
        BUILDER.backfill_same_station_aviation_high_water_from_journal(
            state,
            journal_dir,
            [],
            {("WMKK", "2026-08-03"): timing_row},
        )
    )
    assert upgraded["status"] == "not_needed"
    assert upgraded["rows_scanned"] == 0
    assert upgraded["baseline_initialized_station_dates"] == [
        "WMKK|2026-08-03"
    ]

    newer = event()
    newer["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 33.0,
        "observation_utc": "2026-08-03T06:05:00+00:00",
        "decision_influence": False,
    }
    with journal.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({
            "capture_generation_id": "legacy-position-new-evidence",
            "captured_at_utc": "2026-08-03T06:06:00+00:00",
            "events": [newer],
        }) + "\n")

    recovered = (
        BUILDER.backfill_same_station_aviation_high_water_from_journal(
            state,
            journal_dir,
            [],
            {("WMKK", "2026-08-03"): timing_row},
        )
    )
    assert recovered["status"] == "PROVEN"
    assert recovered["rows_scanned"] == 1
    assert state["capture_coverage"]["WMKK|2026-08-03"][
        "same_station_aviation_high_water"
    ]["running_daily_max_c"] == 33.0


def test_journal_migration_skips_future_and_capture_proven_events(
    tmp_path: Path,
) -> None:
    current = event()
    current["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 32.0,
        "retained_station_day_high_water_c": 32.0,
        "observation_utc": "2026-08-03T05:55:00+00:00",
        "station_day_high_water_evidence": {
            "status": "PROVEN",
            "station": "WMKK",
            "local_date": "2026-08-03",
            "retained_station_day_high_water_c": 32.0,
            "high_water_observation_utc": "2026-08-03T05:55:00+00:00",
            "decision_influence": False,
            "physical_pass_guard_influence": True,
            "positive_selection_influence": False,
        },
        "decision_influence": False,
    }
    future = json.loads(json.dumps(event()))
    future["local_date"] = "2026-08-04"
    future["capture_local_date"] = "2026-08-03"
    future["source_status"] = "future_event_pending"
    timing_current = {
        **timing(),
        "station": "WMKK",
        "local_date": "2026-08-03",
        "timezone": "Asia/Kuala_Lumpur",
    }
    journal_dir = tmp_path / "journal"
    journal_dir.mkdir()
    # If either event were incorrectly targeted, this path would be opened
    # and counted.  Both are deliberately excluded before journal I/O.
    (journal_dir / "airport_degree_transition_2026-08-03.jsonl").write_text(
        json.dumps({"events": [current]}) + "\n",
        encoding="utf-8",
    )

    result = BUILDER.backfill_same_station_aviation_high_water_from_journal(
        {},
        journal_dir,
        [current, future],
        {
            ("WMKK", "2026-08-03"): timing_current,
        },
        reference_utc=datetime(
            2026, 8, 3, 6, 0, tzinfo=timezone.utc
        ),
    )

    assert result["status"] == "not_needed"
    assert result["rows_scanned"] == 0
    assert result["scanned_paths"] == []
    assert result["skipped_capture_proven_station_dates"] == [
        "WMKK|2026-08-03"
    ]
    assert result["skipped_future_station_dates"] == [
        "WMKK|2026-08-04"
    ]


def test_future_aviation_observation_cannot_enter_causal_high_water() -> None:
    state: dict = {}
    source = event()
    for quote_row in source["market_ladder"]:
        quote_row["captured_at_utc"] = "2026-08-03T06:01:00+00:00"
        quote_row["book_timestamp"] = "2026-08-03T06:00:30+00:00"
    source["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 32.0,
        "observation_utc": "2026-08-03T06:10:00+00:00",
        "decision_influence": False,
    }
    timing_row = {
        **timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
        ),
        "timezone": "Asia/Kuala_Lumpur",
    }
    BUILDER.update_capture_coverage(
        state,
        [source],
        {("WMKK", "2026-08-03"): timing_row},
        capture_at=datetime(2026, 8, 3, 6, 1, tzinfo=timezone.utc),
        capture_generation_id="future-observation-generation",
    )

    assert "same_station_aviation_high_water" not in source["weather"]
    rejection = source["weather"][
        "same_station_aviation_high_water_rejection"
    ]
    assert rejection["status"] == "NO_EVIDENCE"
    assert rejection["reason"] == "aviation_observation_after_capture"
    result = build_airport_transition_event(
        source,
        peak_timing=timing_row,
        decision_at=datetime(2026, 8, 3, 6, 1, tzinfo=timezone.utc),
    )
    candidate = result["strategy_observations"]["POST_PEAK_UPPER_NO"][
        "candidate"
    ]
    physical = candidate["monetary_shadow_contract"][
        "same_station_physical_bucket"
    ]
    assert result["source_integrity"]["code"] == (
        "AVIATION_HIGH_WATER_OBSERVATION_NOT_CAUSAL"
    )
    assert physical["current_observation_causal"] is False
    assert physical["candidate_bucket_physically_reached"] is False
    assert result["single_monetary_shadow_selection"] is None


def test_malformed_nested_station_identity_cannot_enter_high_water() -> None:
    state: dict = {}
    source = event()
    source["icao"] = "RKSI"
    source["weather"]["settlement_station"] = "RPLL"
    source["weather"]["market_station"] = "RPLL"
    source["weather"]["aviation_context"] = {
        "station": "RPLL",
        "running_daily_max_c": 29.0,
        "observation_utc": "2026-08-03T06:00:00+00:00",
        "decision_influence": False,
    }
    timing_row = {
        **timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
        ),
        "icao": "RKSI",
        "timezone": "Asia/Seoul",
    }

    BUILDER.update_capture_coverage(
        state,
        [source],
        {("RKSI", "2026-08-03"): timing_row},
        capture_at=datetime(2026, 8, 3, 6, 1, tzinfo=timezone.utc),
        capture_generation_id="station-mismatch-generation",
    )

    coverage = state["capture_coverage"]["RKSI|2026-08-03"]
    assert "same_station_aviation_high_water" not in coverage
    rejection = coverage[
        "latest_same_station_aviation_high_water_rejection"
    ]
    assert rejection["status"] == "NO_EVIDENCE"
    assert rejection["reason"] == "aviation_station_identity_mismatch"
    assert rejection["station"] == "RKSI"


def test_future_retained_coverage_state_is_quarantined_on_restart() -> None:
    source = event()
    source["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 32.0,
        "observation_utc": "2026-08-03T06:00:00+00:00",
        "decision_influence": False,
    }
    timing_row = {
        **timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
        ),
        "timezone": "Asia/Kuala_Lumpur",
    }
    state = {
        "capture_coverage": {
            "WMKK|2026-08-03": {
                "schema_version": "airport_transition_capture_coverage_v3",
                "station": "WMKK",
                "local_date": "2026-08-03",
                "same_station_aviation_high_water": {
                    "schema_version": "same_station_aviation_high_water_v1",
                    "status": "PROVEN",
                    "station": "WMKK",
                    "local_date": "2026-08-03",
                    "running_daily_max_c": 40.0,
                    "high_water_observation_utc": "2026-08-03T09:00:00+00:00",
                    "decision_influence": False,
                    "physical_pass_guard_influence": True,
                    "positive_selection_influence": False,
                },
            }
        }
    }

    BUILDER.update_capture_coverage(
        state,
        [source],
        {("WMKK", "2026-08-03"): timing_row},
        capture_at=datetime(2026, 8, 3, 6, 1, tzinfo=timezone.utc),
        capture_generation_id="restart-generation",
    )

    coverage = state["capture_coverage"]["WMKK|2026-08-03"]
    retained = coverage["same_station_aviation_high_water"]
    assert retained["running_daily_max_c"] == 32.0
    assert retained["high_water_observation_utc"] == (
        "2026-08-03T06:00:00+00:00"
    )
    assert coverage["quarantined_same_station_aviation_high_water"][
        "running_daily_max_c"
    ] == 40.0
    rejection = coverage["latest_retained_high_water_rejection"]
    assert rejection["status"] == "NO_EVIDENCE"
    assert rejection["reason"] == "retained_high_water_after_capture"


def test_future_capture_high_water_evidence_is_revalidated_by_builder() -> None:
    source = event()
    source["weather"]["aviation_context"] = {
        "station": "WMKK",
        "current_temp_c": 32.0,
        "running_daily_max_c": 32.0,
        "source_reported_running_daily_max_c": 32.0,
        "retained_station_day_high_water_c": 40.0,
        "observation_utc": "2026-08-03T06:00:00+00:00",
        "station_day_high_water_evidence": {
            "status": "PROVEN",
            "station": "WMKK",
            "local_date": "2026-08-03",
            "retained_station_day_high_water_c": 40.0,
            "high_water_observation_utc": "2026-08-03T09:00:00+00:00",
            "decision_influence": False,
            "physical_pass_guard_influence": True,
            "positive_selection_influence": False,
        },
        "decision_influence": False,
    }
    timing_row = {
        **timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
        ),
        "timezone": "Asia/Kuala_Lumpur",
    }
    state: dict = {}

    BUILDER.update_capture_coverage(
        state,
        [source],
        {("WMKK", "2026-08-03"): timing_row},
        capture_at=datetime(2026, 8, 3, 6, 1, tzinfo=timezone.utc),
        capture_generation_id="future-capture-high-water",
    )

    coverage = state["capture_coverage"]["WMKK|2026-08-03"]
    retained = coverage["same_station_aviation_high_water"]
    assert retained["running_daily_max_c"] == 32.0
    assert retained["high_water_observation_utc"] == (
        "2026-08-03T06:00:00+00:00"
    )
    assert coverage["quarantined_capture_station_day_high_water"][
        "retained_station_day_high_water_c"
    ] == 40.0
    rejection = coverage["latest_capture_high_water_rejection"]
    assert rejection["status"] == "NO_EVIDENCE"
    assert rejection["reason"] == (
        "capture_high_water_observation_after_capture"
    )
    assert source["weather"]["same_station_aviation_high_water_rejection"][
        "status"
    ] == "NO_EVIDENCE"


def test_wrong_local_date_aviation_is_rejected_through_full_payload() -> None:
    source = event()
    source["weather"]["aviation_context"] = {
        "station": "WMKK",
        "running_daily_max_c": 32.0,
        # Causal in UTC ordering, but belongs to the prior Kuala Lumpur day.
        "observation_utc": "2026-08-02T13:59:00+00:00",
        "decision_influence": False,
    }
    timing_row = {
        **timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
        ),
        "timezone": "Asia/Kuala_Lumpur",
    }
    payload, state = BUILDER.build_payload(
        {
            "capture_generation_id": "wrong-date-generation",
            "captured_at_utc": "2026-08-03T14:00:00+00:00",
            "events": [source],
        },
        {"rows": [timing_row]},
        {},
        stake_usd=1.0,
        fee_rate=.05,
        decision_at=datetime(2026, 8, 3, 14, 0, tzinfo=timezone.utc),
    )

    built = payload["events"][0]
    rejection = built["weather"][
        "same_station_aviation_high_water_rejection"
    ]
    assert rejection["status"] == "NO_EVIDENCE"
    assert rejection["reason"] == "aviation_observation_local_date_mismatch"
    assert "same_station_aviation_high_water" not in built["weather"]
    assert built["source_integrity"]["code"] == (
        "AVIATION_HIGH_WATER_OBSERVATION_NOT_CAUSAL"
    )
    candidate = built["strategy_observations"]["POST_PEAK_UPPER_NO"][
        "candidate"
    ]
    physical = candidate["monetary_shadow_contract"][
        "same_station_physical_bucket"
    ]
    assert physical["status"] == "NO_EVIDENCE"
    assert physical["current_observation_causal"] is False
    assert physical["candidate_bucket_physically_reached"] is False
    assert candidate["monetary_shadow_contract"]["status"] == (
        "OBSERVATION_ONLY"
    )
    assert state.get("active_positions") == {}
    coverage = state["capture_coverage"]["WMKK|2026-08-03"]
    assert "same_station_aviation_high_water" not in coverage
    assert coverage["latest_same_station_aviation_high_water_rejection"][
        "reason"
    ] == "aviation_observation_local_date_mismatch"


def test_raw_hko_identity_cannot_be_disguised_as_same_station_vhhh() -> None:
    state: dict = {}
    source = event()
    source["icao"] = "HKO"
    source["weather"].update({
        # Deliberately malformed legacy identity: raw market says HKO while
        # the nested contract incorrectly claims VHHH owns settlement.
        "market_station": "VHHH",
        "settlement_station": "VHHH",
        "date_aligned": True,
        "aviation_context": {
            "station": "VHHH",
            "running_daily_max_c": 32.0,
            "observation_utc": "2026-08-03T06:00:00+00:00",
            "decision_influence": False,
        },
    })
    timing_row = {
        **timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
        ),
        "station": "HKO",
        "timezone": "Asia/Hong_Kong",
    }
    BUILDER.update_capture_coverage(
        state,
        [source],
        {("HKO", "2026-08-03"): timing_row},
        capture_at=datetime(2026, 8, 3, 6, 1, tzinfo=timezone.utc),
        capture_generation_id="malformed-hko-generation",
    )
    assert "same_station_aviation_high_water" not in source["weather"]

    result = build_airport_transition_event(
        source,
        peak_timing=timing_row,
    )
    physical = result["strategy_observations"]["POST_PEAK_UPPER_NO"][
        "candidate"
    ]["monetary_shadow_contract"]["same_station_physical_bucket"]
    assert physical["context_only"] is True
    assert physical["same_station"] is False
    assert physical["candidate_bucket_physically_reached"] is False


def test_hko_nearby_vhhh_max_cannot_block_or_choose_hko_money() -> None:
    source = event()
    source.update({
        "icao": "HKO",
        "city": "Hong Kong",
        "bucket_rule": "one_decimal_floor",
    })
    source["weather"].update({
        "market_station": "HKO",
        "settlement_station": "HKO",
        "date_aligned": True,
        "nearby_aviation_reference": "VHHH",
        "hko_running_daily_max_c": 31.0,
        "running_daily_max_c": 31.0,
        "operational_running_daily_max_c": 31.0,
        "aviation_context": {
            "station": "VHHH",
            "role": "nearby_aviation_reference",
            "running_daily_max_c": 32.5,
            "cannot_set_hko_maximum": True,
            "decision_influence": False,
        },
    })

    result = build_airport_transition_event(
        source,
        peak_timing=timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
        ),
    )
    contract = result["strategy_observations"]["POST_PEAK_UPPER_NO"][
        "candidate"
    ]["monetary_shadow_contract"]

    assert "same_station_physical_max_reached_candidate_bucket" not in contract[
        "reasons"
    ]
    assert contract["same_station_physical_bucket"]["context_only"] is True
    assert contract["same_station_physical_bucket"]["same_station"] is False
    risk = contract["strategy_risk_diagnostics"]
    assert risk["running_max_reference_market_unit"] == 31.0
    assert risk["running_max_reference_source"] == "hko_running_max_context"
    assert risk["candidate_gap_market_units"] == 1.0


def test_date_mismatched_aviation_max_cannot_claim_physical_bucket() -> None:
    source = event()
    source["weather"].update({
        "date_aligned": False,
        "aviation_context": {
            "station": "WMKK",
            "running_daily_max_c": 32.0,
            "decision_influence": False,
        },
    })
    result = build_airport_transition_event(
        source,
        peak_timing=timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
        ),
    )
    physical = result["strategy_observations"]["POST_PEAK_UPPER_NO"][
        "candidate"
    ]["monetary_shadow_contract"]["same_station_physical_bucket"]

    assert physical["date_aligned"] is False
    assert physical["same_station"] is False
    assert physical["candidate_bucket_physically_reached"] is False
    risk = result["strategy_observations"]["POST_PEAK_UPPER_NO"][
        "candidate"
    ]["monetary_shadow_contract"]["strategy_risk_diagnostics"]
    assert risk["running_max_reference_market_unit"] is None
    assert risk["candidate_gap_market_units"] is None
    assert risk["running_max_reference_source"] == (
        "no_date_aligned_running_max_reference"
    )


def test_fahrenheit_two_degree_bucket_uses_native_market_interval() -> None:
    source = event()
    source["market_unit"] = "F"
    source["weather"].update({
        "market_station": "WMKK",
        "settlement_station": "WMKK",
            "aviation_context": {
                "station": "WMKK",
                "running_daily_max_c": 31.2,
                "observation_utc": "2026-08-03T13:59:00+00:00",
                "decision_influence": False,
            },
    })
    next_no = source["strategy_roles"]["higher_step_1_no"]
    next_no.update({"bucket_label": "88-89", "bucket_market_unit": 88.0})
    source["probability_surface"]["rows"].append({
        "bucket_label": "88-89", "probability": 0.01,
    })
    result = build_airport_transition_event(
        source,
        peak_timing=timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"
        ),
    )
    physical = result["strategy_observations"]["POST_PEAK_UPPER_NO"][
        "candidate"
    ]["monetary_shadow_contract"]["same_station_physical_bucket"]

    assert physical["running_daily_max_market_unit"] == 88.16
    assert physical["candidate_bucket_physically_reached"] is True


def test_reheat_and_pre_hit_can_overlap_without_duplicate_money() -> None:
    previous = {
        "current_bucket_label": "31",
        "weather": {"current_temp_c": 30.0, "running_daily_max_c": 31.0},
        "timing_evidence": {
            "fifth_layer_verdict": "COOLING_STARTED",
            "uncertainty_reasons": ["post_rain_reheating_possible"],
        },
    }
    result = build_airport_transition_event(
        event(),
        peak_timing=timing(uncertainty=["post_rain_reheating_possible"]),
        previous_event=previous,
    )

    assert result["strategy_observations"]["PRE_HIT_NEXT_YES"]["status"] == "OBSERVED"
    assert result["strategy_observations"]["REHEAT_REVERSAL_YES"]["status"] == "OBSERVED"
    assert result["single_monetary_shadow_selection"] is None
    assert result["selection_formula"] == (
        "six_observers_horizon_separated_causal_money_contract_v10"
    )


def test_many_hours_before_peak_is_observation_only_even_with_cheap_ask() -> None:
    source = event()
    source["ladder_roles"]["higher_step_1_yes"].update({
        "best_ask": .001,
        "best_bid": .0005,
        "asks_top": [{"price": .001, "size": 5000.0}],
        "bids_top": [{"price": .0005, "size": 5000.0}],
    })
    early = timing(phase="BEFORE_EXPECTED_WINDOW", verdict="HEATING_CONTINUES")
    early["minutes_to_peak"] = {"p10": 430, "p50": 510, "p90": 660}

    result = build_airport_transition_event(source, peak_timing=early)

    assert result["strategy_observations"]["PRE_HIT_NEXT_YES"]["status"] == "OBSERVED"
    selection = result["single_monetary_shadow_selection"]
    assert selection is None or selection["strategy"] != "CONFIRMED_FACT_LAG_YES"
    assert result["selection_status"] == "OBSERVATION_ONLY"
    candidate = result["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]
    assert "too_early_for_transition_money" in candidate[
        "monetary_shadow_contract"
    ]["reasons"]


def test_positive_time_to_peak_does_not_override_cooling_started() -> None:
    early = timing(phase="BEFORE_EXPECTED_WINDOW", verdict="COOLING_STARTED")
    early["minutes_to_peak"] = {"p10": 300, "p50": 420, "p90": 540}

    result = build_airport_transition_event(event(), peak_timing=early)

    assert result["strategy_observations"]["PRE_HIT_NEXT_YES"]["status"] == "NO_EVIDENCE"
    assert result["single_monetary_shadow_selection"] is None


def test_early_forecast_value_is_retained_but_never_moves_shadow_money() -> None:
    early = timing(phase="BEFORE_EXPECTED_WINDOW", verdict="HEATING_CONTINUES")
    early["minutes_to_peak"] = {"p10": 360, "p50": 480, "p90": 600}

    result = build_airport_transition_event(event(), peak_timing=early)

    observer = result["strategy_observations"]["EARLY_FORECAST_VALUE"]
    assert observer["status"] == "OBSERVED"
    assert observer["candidate"] is not None
    assert observer["candidate"]["monetary_shadow_contract"]["status"] == "OBSERVATION_ONLY"
    assert "forecast_only_requires_causal_forward_calibration" in observer[
        "candidate"
    ]["monetary_shadow_contract"]["reasons"]
    assert result["single_monetary_shadow_selection"] is None


def test_ask_only_candidate_is_observation_not_monetary_selection() -> None:
    source = event(missing_next_bid=True)
    # Remove competing monetary candidates so the assertion targets +1 YES.
    source["ladder_roles"]["current_yes"]["present"] = False
    source["ladder_roles"]["current_no"]["present"] = False
    source["strategy_roles"]["higher_step_1_no"]["present"] = False

    result = build_airport_transition_event(
        source, peak_timing=timing(),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )

    candidate = result["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]
    assert candidate["economics"]["exit_status"] == "missing_bid"
    assert candidate["monetary_shadow_contract"]["status"] == "OBSERVATION_ONLY"
    assert result["single_monetary_shadow_selection"] is None


def test_uncalibrated_surface_cannot_open_money() -> None:
    source = event()
    source["model"]["calibration_sample_size"] = 0

    result = build_airport_transition_event(source, peak_timing=timing())

    assert result["single_monetary_shadow_selection"] is None
    candidate = result["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]
    assert "probability_surface_not_calibrated" in candidate[
        "monetary_shadow_contract"
    ]["reasons"]


def test_confirmed_fact_early_is_observation_because_exact_bucket_can_overshoot() -> None:
    result = build_airport_transition_event(event(), peak_timing=timing())
    candidate = result["strategy_observations"]["CONFIRMED_FACT_LAG_YES"]["candidate"]

    assert candidate["monetary_shadow_contract"]["status"] == "OBSERVATION_ONLY"
    assert "exact_bucket_can_still_overshoot" in candidate[
        "monetary_shadow_contract"
    ]["reasons"]


def test_confirmed_fact_requires_settlement_source_candidate_bucket() -> None:
    source = event()
    source.update({"icao": "OEJN", "city": "Jeddah"})
    source["weather"].update({
        "market_station": "OEJN",
        "settlement_station": "OEJN",
        "current_temp_c": 40.0,
        "running_daily_max_c": 41.0,
        "operational_running_daily_max_c": 41.0,
        "official_history_running_daily_max_c": None,
        "official_history_confirm_status": "row_missing",
        "aviation_context": {"running_daily_max_c": 41.0},
    })
    current = source["ladder_roles"]["current_yes"]
    current.update({"bucket_label": "41", "bucket_market_unit": 41.0})
    source["probability_surface"]["rows"] = [
        {"bucket_label": "41", "probability": .80},
        {"bucket_label": "42", "probability": .15},
        {"bucket_label": "43", "probability": .05},
    ]

    result = build_airport_transition_event(
        source,
        peak_timing=timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )

    candidate = result["strategy_observations"]["CONFIRMED_FACT_LAG_YES"][
        "candidate"
    ]
    contract = candidate["monetary_shadow_contract"]
    assert candidate["bucket_label"] == "41"
    assert contract["status"] == "OBSERVATION_ONLY"
    assert "settlement_source_candidate_bucket_not_confirmed" in contract[
        "reasons"
    ]
    assert contract["settlement_source_candidate_confirmation"]["status"] == (
        "NO_EVIDENCE"
    )
    risk = contract["strategy_risk_diagnostics"]
    assert risk["status"] == "NO_EVIDENCE"
    assert risk["risk_class"] == "SOURCE_BUCKET_NOT_CONFIRMED"
    assert risk["risk_present"] is None
    assert risk["forward_revision_probability_status"] == "NO_EVIDENCE"
    assert result["single_monetary_shadow_selection"] is None


def test_confirmed_fact_keeps_matching_open_daily_summary_observation_only() -> None:
    source = event()
    source["weather"].update({
        "official_history_running_daily_max_c": 31.0,
        "official_history_confirm_status": "current_day_summary_open",
    })

    result = build_airport_transition_event(
        source,
        peak_timing=timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )

    contract = result["strategy_observations"]["CONFIRMED_FACT_LAG_YES"][
        "candidate"
    ]["monetary_shadow_contract"]
    assert "settlement_source_candidate_bucket_not_confirmed" in contract[
        "reasons"
    ]
    assert "open_day_daily_summary_not_station_observation_proof" in contract[
        "reasons"
    ]
    assert contract["status"] == "OBSERVATION_ONLY"
    confirmation = contract["settlement_source_candidate_confirmation"]
    assert confirmation["status"] == "PROVEN"
    assert confirmation["candidate_bucket_observed"] is True
    assert confirmation["candidate_bucket_confirmed"] is True
    assert confirmation["positive_yes_confirmation_status"] == "NO_EVIDENCE"
    assert confirmation["positive_yes_candidate_bucket_confirmed"] is False
    assert confirmation["daily_summary_observation_only"] is True
    assert confirmation["positive_yes_confirmation_basis"] == (
        "wu_daily_summary_open_observation_only"
    )
    assert confirmation["confirmation_scope"] == "open_day_running_max"
    assert confirmation["source_finalized"] is False
    assert confirmation["terminal_bucket_guaranteed"] is False
    assert confirmation["open_day_revision_risk"] is True
    risk = contract["strategy_risk_diagnostics"]
    assert risk["status"] == "NO_EVIDENCE"
    assert risk["risk_class"] == "OPEN_DAY_DAILY_SUMMARY_OBSERVATION_ONLY"
    assert risk["risk_present"] is None
    assert risk["forward_revision_probability_status"] == "NO_EVIDENCE"
    assert risk["decision_influence"] is False
    selection = result["single_monetary_shadow_selection"]
    assert selection is None or selection["strategy"] != "CONFIRMED_FACT_LAG_YES"


def test_causal_intraday_settlement_station_proof_confirms_current_yes() -> None:
    source = event()
    source["capture_generation_id"] = "g-airport-v1"
    source["captured_at_utc"] = "2026-08-03T14:00:00+00:00"
    source["weather"]["wu_intraday_settlement_station_observation"] = (
        intraday_settlement_proof()
    )
    source["intraday_source_row_consistency"] = {
        "status": "PROVEN",
        "decision_row_count": 8,
        "distinct_proof_fingerprint_count": 1,
    }

    confirmation = _settlement_source_candidate_confirmation(
        source, {"quote": source["ladder_roles"]["current_yes"]},
    )

    assert confirmation["positive_yes_confirmation_status"] == "PROVEN"
    assert confirmation["positive_yes_candidate_bucket_confirmed"] is True
    assert confirmation["positive_yes_confirmation_basis"] == (
        "wu_intraday_settlement_station_observations"
    )
    assert confirmation["confirmation_scope"] == (
        "provisional_intraday_station_observations"
    )
    assert confirmation["source_finalized"] is False
    assert confirmation["terminal_bucket_guaranteed"] is False
    assert confirmation["open_day_revision_risk"] is True


def test_intraday_fahrenheit_two_degree_bucket_uses_native_interval() -> None:
    source = event()
    source.update({
        "market_unit": "F",
        "capture_generation_id": "g-airport-v1",
        "captured_at_utc": "2026-08-03T14:00:00+00:00",
    })
    source["weather"]["wu_intraday_settlement_station_observation"] = (
        intraday_settlement_proof(native_unit="F", maximum=84.4)
    )
    candidate = {"quote": {"bucket_market_unit": 84.0}}

    confirmation = _settlement_source_candidate_confirmation(source, candidate)

    assert confirmation["positive_yes_candidate_bucket_confirmed"] is True
    assert confirmation["intraday_settlement_station_observation"][
        "station_day_max_native"
    ] == 84.4


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("station", "WSSS", "intraday_station_mismatch"),
        ("local_date", "2026-08-02", "intraday_local_date_mismatch"),
        ("query_role", "physical_airport", "intraday_query_role_not_settlement"),
        (
            "settlement_source_identity_status", "NO_EVIDENCE",
            "intraday_settlement_identity_not_proven",
        ),
        (
            "capture_generation_id", "different-generation",
            "intraday_capture_generation_mismatch",
        ),
        (
            "observation_ids", ["WMKK", "WSSS"],
            "intraday_observation_identity_set_not_exact",
        ),
        (
            "latest_observation_at_utc", "2026-08-03T12:00:00+00:00",
            "intraday_latest_observation_outside_cadence",
        ),
        (
            "station_day_max_observed_at_utc", "2026-08-02T13:30:00+00:00",
            "intraday_maximum_observation_local_date_mismatch",
        ),
        (
            "latest_observation_at_utc", "2026-08-02T13:45:00+00:00",
            "intraday_latest_observation_local_date_mismatch",
        ),
    ],
)
def test_intraday_positive_yes_proof_fails_closed(
    field: str, value: object, reason: str,
) -> None:
    source = event()
    source["capture_generation_id"] = "g-airport-v1"
    source["captured_at_utc"] = "2026-08-03T14:00:00+00:00"
    proof = intraday_settlement_proof()
    proof[field] = value
    source["weather"]["wu_intraday_settlement_station_observation"] = proof

    confirmation = _settlement_source_candidate_confirmation(
        source, {"quote": source["ladder_roles"]["current_yes"]},
    )
    intraday = confirmation["intraday_settlement_station_observation"]

    assert intraday["status"] == "NO_EVIDENCE"
    assert reason in intraday["rejection_reasons"]
    assert confirmation["positive_yes_candidate_bucket_confirmed"] is False


def test_intraday_core_rejects_self_consistent_identity_not_in_registry() -> None:
    source = event()
    source["capture_generation_id"] = "g-airport-v1"
    source["captured_at_utc"] = "2026-08-03T14:00:00+00:00"
    proof = intraday_settlement_proof()
    proof["expected_observation_id"] = "FAKE"
    proof["observation_ids"] = ["FAKE"]
    source["weather"]["wu_intraday_settlement_station_observation"] = proof

    confirmation = _settlement_source_candidate_confirmation(
        source, {"quote": source["ladder_roles"]["current_yes"]},
    )
    intraday = confirmation["intraday_settlement_station_observation"]

    assert intraday["status"] == "NO_EVIDENCE"
    assert "intraday_expected_identity_not_registry_canonical" in intraday[
        "rejection_reasons"
    ]


def test_intraday_core_rejects_physical_zgsz_identity_for_settlement() -> None:
    source = event()
    source.update({
        "icao": "ZGSZ",
        "city": "Shenzhen",
        "capture_generation_id": "g-airport-v1",
        "captured_at_utc": "2026-08-03T14:00:00+00:00",
    })
    source["weather"].update({
        "market_station": "ZGSZ",
        "settlement_station": "ZGSZ",
    })
    proof = intraday_settlement_proof(station="ZGSZ")
    proof["expected_observation_name"] = "Shenzhen/Bao'An"
    proof["observation_names"] = ["Shenzhen/Bao'An"]
    source["weather"]["wu_intraday_settlement_station_observation"] = proof

    confirmation = _settlement_source_candidate_confirmation(
        source, {"quote": source["ladder_roles"]["current_yes"]},
    )
    intraday = confirmation["intraday_settlement_station_observation"]

    assert intraday["status"] == "NO_EVIDENCE"
    assert "intraday_expected_identity_not_registry_canonical" in intraday[
        "rejection_reasons"
    ]
    assert "intraday_observation_name_not_registry_canonical" in intraday[
        "rejection_reasons"
    ]


def test_intraday_proof_cannot_bypass_post_peak_cooling_gate() -> None:
    source = event()
    source["capture_generation_id"] = "g-airport-v1"
    source["captured_at_utc"] = "2026-08-03T14:00:00+00:00"
    source["weather"]["wu_intraday_settlement_station_observation"] = (
        intraday_settlement_proof()
    )

    result = build_airport_transition_event(
        source,
        peak_timing=timing(
            phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_CONTINUES",
        ),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    candidate = result["strategy_observations"]["CONFIRMED_FACT_LAG_YES"][
        "candidate"
    ]

    assert candidate["monetary_shadow_contract"]["status"] == "OBSERVATION_ONLY"
    assert "exact_bucket_can_still_overshoot" in candidate[
        "monetary_shadow_contract"
    ]["reasons"]
    selection = result["single_monetary_shadow_selection"]
    assert selection is None or selection["strategy"] != "CONFIRMED_FACT_LAG_YES"


def test_intraday_positive_yes_proof_does_not_change_post_peak_no_contract() -> None:
    timing_row = timing(
        phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
    )
    baseline_source = event()
    baseline_source["capture_generation_id"] = "g-airport-v1"
    baseline_source["captured_at_utc"] = "2026-08-03T14:00:00+00:00"
    baseline = build_airport_transition_event(
        baseline_source,
        peak_timing=timing_row,
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )

    proof_source = event()
    proof_source["capture_generation_id"] = "g-airport-v1"
    proof_source["captured_at_utc"] = "2026-08-03T14:00:00+00:00"
    proof_source["weather"]["wu_intraday_settlement_station_observation"] = (
        intraday_settlement_proof(maximum=32.0)
    )
    with_intraday = build_airport_transition_event(
        proof_source,
        peak_timing=timing_row,
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )

    baseline_no = baseline["strategy_observations"]["POST_PEAK_UPPER_NO"][
        "candidate"
    ]["monetary_shadow_contract"]
    intraday_no = with_intraday["strategy_observations"]["POST_PEAK_UPPER_NO"][
        "candidate"
    ]["monetary_shadow_contract"]

    assert intraday_no["status"] == baseline_no["status"]
    assert intraday_no["reasons"] == baseline_no["reasons"]
    assert "settlement_source_candidate_bucket_reached" not in intraday_no[
        "reasons"
    ]


def test_open_daily_summary_conflict_quarantines_intraday_confirmation() -> None:
    source = event()
    source["capture_generation_id"] = "g-airport-v1"
    source["captured_at_utc"] = "2026-08-03T14:00:00+00:00"
    source["weather"].update({
        "wu_intraday_settlement_station_observation": (
            intraday_settlement_proof()
        ),
        "official_history_running_daily_max_c": 32.0,
        "official_history_finalized": False,
        "official_history_confirm_status": "current_day_summary_open",
    })

    confirmation = _settlement_source_candidate_confirmation(
        source, {"quote": source["ladder_roles"]["current_yes"]},
    )
    intraday = confirmation["intraday_settlement_station_observation"]

    assert intraday["status"] == "NO_EVIDENCE"
    assert "open_daily_summary_conflicts_with_intraday_station_max" in (
        intraday["rejection_reasons"]
    )
    assert confirmation["positive_yes_candidate_bucket_confirmed"] is False


def test_hko_cannot_use_generic_wu_intraday_contract() -> None:
    source = event()
    source.update({
        "icao": "HKO",
        "capture_generation_id": "g-airport-v1",
        "captured_at_utc": "2026-08-03T14:00:00+00:00",
    })
    source["weather"].update({
        "market_station": "HKO",
        "settlement_station": "HKO",
        "wu_intraday_settlement_station_observation": (
            intraday_settlement_proof(station="HKO")
        ),
    })

    confirmation = _settlement_source_candidate_confirmation(
        source, {"quote": source["ladder_roles"]["current_yes"]},
    )

    assert "hko_uses_dedicated_observation_contract" in confirmation[
        "intraday_settlement_station_observation"
    ]["rejection_reasons"]


def test_health_proves_intraday_source_atomic_four_book_chain() -> None:
    source = event()
    source["capture_generation_id"] = "g-airport-v1"
    source["captured_at_utc"] = "2026-08-03T14:00:00+00:00"
    source["weather"]["wu_intraday_settlement_station_observation"] = (
        intraday_settlement_proof()
    )
    source["intraday_source_row_consistency"] = {
        "status": "PROVEN",
        "decision_row_count": 8,
        "distinct_proof_fingerprint_count": 1,
    }
    result = build_airport_transition_event(
        source,
        peak_timing=timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )

    health = BUILDER.build_health({"events": [result]}, {})
    invariant = {
        row["invariant"]: row for row in health["invariants"]
    }["intraday_settlement_station_positive_yes_chain"]

    assert invariant["status"] == "PROVEN"
    assert "WMKK|2026-08-03" in invariant["reason"]


def test_health_breaks_intraday_chain_on_four_book_generation_mismatch() -> None:
    source = event()
    source["capture_generation_id"] = "g-airport-v1"
    source["captured_at_utc"] = "2026-08-03T14:00:00+00:00"
    source["weather"]["wu_intraday_settlement_station_observation"] = (
        intraday_settlement_proof()
    )
    source["intraday_source_row_consistency"] = {
        "status": "PROVEN",
        "decision_row_count": 8,
        "distinct_proof_fingerprint_count": 1,
    }
    result = build_airport_transition_event(
        source,
        peak_timing=timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    result["ladder_roles"]["higher_step_2_yes"][
        "capture_generation_id"
    ] = "different-generation"

    health = BUILDER.build_health({"events": [result]}, {})
    invariant = {
        row["invariant"]: row for row in health["invariants"]
    }["intraday_settlement_station_positive_yes_chain"]

    assert invariant["status"] == "BROKEN"
    assert "WMKK|2026-08-03" in invariant["reason"]


def test_health_accepts_explicit_terminal_tail_without_fabricating_plus_two() -> None:
    source = event()
    source["capture_generation_id"] = "g-airport-v1"
    source["captured_at_utc"] = "2026-08-03T14:00:00+00:00"
    source["weather"]["wu_intraday_settlement_station_observation"] = (
        intraday_settlement_proof()
    )
    source["intraday_source_row_consistency"] = {
        "status": "PROVEN",
        "decision_row_count": 8,
        "distinct_proof_fingerprint_count": 1,
    }
    result = build_airport_transition_event(
        source,
        peak_timing=timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    result["ladder_roles"]["higher_step_1_yes"]["bucket_label"] = "≥32"
    result["ladder_roles"]["higher_step_2_yes"] = {
        "present": False,
        "status": "market_bucket_not_listed",
    }

    health = BUILDER.build_health({"events": [result]}, {})
    invariant = {
        row["invariant"]: row for row in health["invariants"]
    }["intraday_settlement_station_positive_yes_chain"]

    assert invariant["status"] == "PROVEN"
    assert "WMKK|2026-08-03" in invariant["reason"]


def test_health_accepts_current_terminal_tail_without_fabricating_higher_books() -> None:
    source = event()
    source["capture_generation_id"] = "g-airport-v1"
    source["captured_at_utc"] = "2026-08-03T14:00:00+00:00"
    source["weather"]["wu_intraday_settlement_station_observation"] = (
        intraday_settlement_proof()
    )
    source["intraday_source_row_consistency"] = {
        "status": "PROVEN",
        "decision_row_count": 8,
        "distinct_proof_fingerprint_count": 1,
    }
    result = build_airport_transition_event(
        source,
        peak_timing=timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    result["ladder_roles"]["current_yes"]["bucket_label"] = "≥31"
    result["ladder_roles"]["current_no"]["bucket_label"] = "≥31"
    for role in ("higher_step_1_yes", "higher_step_1_no", "higher_step_2_yes"):
        result["ladder_roles"][role] = {
            "present": False,
            "status": "market_bucket_not_listed",
        }

    health = BUILDER.build_health({"events": [result]}, {})
    invariant = {
        row["invariant"]: row for row in health["invariants"]
    }["intraday_settlement_station_positive_yes_chain"]

    assert invariant["status"] == "PROVEN"
    assert "WMKK|2026-08-03" in invariant["reason"]


def test_health_rejects_missing_plus_two_when_next_bucket_is_not_terminal() -> None:
    source = event()
    source["capture_generation_id"] = "g-airport-v1"
    source["captured_at_utc"] = "2026-08-03T14:00:00+00:00"
    source["weather"]["wu_intraday_settlement_station_observation"] = (
        intraday_settlement_proof()
    )
    source["intraday_source_row_consistency"] = {
        "status": "PROVEN",
        "decision_row_count": 8,
        "distinct_proof_fingerprint_count": 1,
    }
    result = build_airport_transition_event(
        source,
        peak_timing=timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    result["ladder_roles"]["higher_step_1_yes"]["bucket_label"] = "32"
    result["ladder_roles"]["higher_step_2_yes"] = {
        "present": False,
        "status": "market_bucket_not_listed",
    }

    health = BUILDER.build_health({"events": [result]}, {})
    invariant = {
        row["invariant"]: row for row in health["invariants"]
    }["intraday_settlement_station_positive_yes_chain"]

    assert invariant["status"] == "BROKEN"
    assert "WMKK|2026-08-03" in invariant["reason"]


def test_health_breaks_intraday_chain_on_atomic_row_proof_divergence() -> None:
    source = event()
    source["capture_generation_id"] = "g-airport-v1"
    source["captured_at_utc"] = "2026-08-03T14:00:00+00:00"
    source["weather"]["wu_intraday_settlement_station_observation"] = (
        intraday_settlement_proof()
    )
    source["intraday_source_row_consistency"] = {
        "status": "BROKEN",
        "decision_row_count": 8,
        "distinct_proof_fingerprint_count": 2,
    }
    result = build_airport_transition_event(
        source,
        peak_timing=timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )

    health = BUILDER.build_health({"events": [result]}, {})
    invariant = {
        row["invariant"]: row for row in health["invariants"]
    }["intraday_settlement_station_positive_yes_chain"]

    assert invariant["status"] == "BROKEN"
    assert "WMKK|2026-08-03" in invariant["reason"]


def test_health_exposes_bounded_intraday_priority_capacity_overflow() -> None:
    source = event()
    source["capture_generation_id"] = "g-airport-v1"
    source["captured_at_utc"] = "2026-08-03T14:00:00+00:00"
    proof = intraday_settlement_proof()
    proof["collector_coverage"].update({
        "priority_target_count": 10,
        "priority_selected_count": 8,
        "priority_overflow_count": 2,
        "decision_relevant_coverage_status": "NO_EVIDENCE",
    })
    source["weather"]["wu_intraday_settlement_station_observation"] = proof
    source["intraday_source_row_consistency"] = {
        "status": "PROVEN",
        "decision_row_count": 8,
        "distinct_proof_fingerprint_count": 1,
    }
    result = build_airport_transition_event(
        source,
        peak_timing=timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )

    health = BUILDER.build_health({"events": [result]}, {})
    invariant = {
        row["invariant"]: row for row in health["invariants"]
    }["intraday_settlement_station_priority_coverage"]

    assert invariant["status"] == "NO_EVIDENCE"
    assert "priority_overflow=2" in invariant["reason"]
    candidate = result["strategy_observations"]["CONFIRMED_FACT_LAG_YES"][
        "candidate"
    ]
    confirmation = candidate["monetary_shadow_contract"][
        "settlement_source_candidate_confirmation"
    ]["intraday_settlement_station_observation"]
    assert confirmation["status"] == "NO_EVIDENCE"
    assert "intraday_priority_coverage_not_proven" in confirmation[
        "rejection_reasons"
    ]
    assert candidate["monetary_shadow_contract"]["status"] == (
        "OBSERVATION_ONLY"
    )
    selection = result["single_monetary_shadow_selection"]
    assert selection is None or selection["strategy"] != "CONFIRMED_FACT_LAG_YES"


def test_finalized_settlement_source_confirmation_is_terminal() -> None:
    source = event()
    source["weather"].update({
        "official_history_running_daily_max_c": 31.0,
        "official_history_finalized": True,
        "official_history_confirm_status": "finalized",
    })

    result = build_airport_transition_event(
        source,
        peak_timing=timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )

    confirmation = result["strategy_observations"][
        "CONFIRMED_FACT_LAG_YES"
    ]["candidate"]["monetary_shadow_contract"][
        "settlement_source_candidate_confirmation"
    ]
    assert confirmation["status"] == "PROVEN"
    assert confirmation["positive_yes_confirmation_status"] == "PROVEN"
    assert confirmation["positive_yes_candidate_bucket_confirmed"] is True
    assert confirmation["positive_yes_confirmation_basis"] == (
        "wu_station_observations_finalized"
    )
    assert confirmation["confirmation_scope"] == "finalized_daily_max"
    assert confirmation["source_finalized"] is True
    assert confirmation["terminal_bucket_guaranteed"] is True
    assert confirmation["open_day_revision_risk"] is False
    risk = result["strategy_observations"][
        "CONFIRMED_FACT_LAG_YES"
    ]["candidate"]["monetary_shadow_contract"]["strategy_risk_diagnostics"]
    assert risk["status"] == "PROVEN"
    assert risk["risk_class"] == "FINALIZED_DAILY_MAX"
    assert risk["risk_present"] is False
    assert risk["forward_revision_probability_status"] == "NOT_APPLICABLE"


def test_hko_confirmation_uses_hko_running_max_not_vhhh() -> None:
    source = event()
    source.update({
        "icao": "HKO",
        "city": "Hong Kong",
        "bucket_rule": "one_decimal_floor",
    })
    source["weather"].update({
        "source": "hko_regional_weather",
        "market_station": "HKO",
        "settlement_station": "HKO",
        "nearby_aviation_reference": "VHHH",
        "hko_running_daily_max_c": 31.2,
        "operational_running_daily_max_c": 31.2,
        "aviation_context": {
            "station": "VHHH", "running_daily_max_c": 32.5,
        },
    })
    current = source["ladder_roles"]["current_yes"]
    current.update({"bucket_label": "31", "bucket_market_unit": 31.0})

    result = build_airport_transition_event(
        source,
        peak_timing=timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )

    confirmation = result["strategy_observations"][
        "CONFIRMED_FACT_LAG_YES"
    ]["candidate"]["monetary_shadow_contract"][
        "settlement_source_candidate_confirmation"
    ]
    assert confirmation["status"] == "PROVEN"
    assert confirmation["station"] == "HKO"
    assert confirmation["running_daily_max_c"] == 31.2
    assert confirmation["candidate_bucket_market_unit"] == 31.0
    assert confirmation["positive_yes_confirmation_status"] == "PROVEN"
    assert confirmation["positive_yes_confirmation_basis"] == (
        "hko_regional_observation_contract"
    )


@pytest.mark.parametrize(
    ("station", "bucket"),
    [("EHAM", 26.0), ("FACT", 18.0), ("CYYZ", 31.0), ("EPWA", 23.0)],
)
def test_august_8_open_summary_cases_cannot_open_confirmed_fact_money(
    station: str, bucket: float,
) -> None:
    source = event()
    source.update({"icao": station, "city": station})
    source["weather"].update({
        "market_station": station,
        "settlement_station": station,
        "current_temp_c": bucket - 1.0,
        "running_daily_max_c": bucket,
        "operational_running_daily_max_c": bucket,
        "official_history_running_daily_max_c": bucket,
        "official_history_finalized": False,
        "official_history_confirm_status": "current_day_summary_open",
        "aviation_context": {
            "station": station,
            "running_daily_max_c": bucket,
            "observation_utc": "2026-08-03T13:59:00+00:00",
            "decision_influence": False,
        },
    })
    current = source["ladder_roles"]["current_yes"]
    current.update({
        "bucket_label": str(int(bucket)),
        "bucket_market_unit": bucket,
    })
    source["probability_surface"]["rows"] = [
        {"bucket_label": str(int(bucket)), "probability": .80},
        {"bucket_label": str(int(bucket + 1.0)), "probability": .15},
        {"bucket_label": str(int(bucket + 2.0)), "probability": .05},
    ]

    result = build_airport_transition_event(
        source,
        peak_timing=timing(
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )

    candidate = result["strategy_observations"]["CONFIRMED_FACT_LAG_YES"][
        "candidate"
    ]
    confirmation = candidate["monetary_shadow_contract"][
        "settlement_source_candidate_confirmation"
    ]
    assert candidate["bucket_label"] == str(int(bucket))
    assert candidate["monetary_shadow_contract"]["status"] == (
        "OBSERVATION_ONLY"
    )
    assert confirmation["candidate_bucket_observed"] is True
    assert confirmation["positive_yes_candidate_bucket_confirmed"] is False
    selection = result["single_monetary_shadow_selection"]
    assert selection is None or selection["strategy"] != "CONFIRMED_FACT_LAG_YES"


def test_before_window_near_p10_retains_warming_but_cannot_move_money() -> None:
    early = timing(phase="BEFORE_EXPECTED_WINDOW", verdict="HEATING_CONTINUES")
    early["minutes_to_peak"] = {"p10": 60, "p50": 120, "p90": 180}
    previous = {
        "current_bucket_label": "31",
        "weather": {"current_temp_c": 30.5, "running_daily_max_c": 30.5},
        "timing_evidence": {"fifth_layer_verdict": "HEATING_CONTINUES"},
    }

    result = build_airport_transition_event(
        event(), peak_timing=early, previous_event=previous,
    )

    observer = result["strategy_observations"]["PRE_HIT_NEXT_YES"]
    assert observer["status"] == "OBSERVED"
    assert observer["candidate"]["monetary_shadow_contract"]["status"] == "OBSERVATION_ONLY"
    assert "too_early_for_transition_money" in observer["candidate"][
        "monetary_shadow_contract"
    ]["reasons"]
    assert result["single_monetary_shadow_selection"] is None


def test_continuous_heating_is_not_mislabeled_as_reheat_reversal() -> None:
    previous = {
        "current_bucket_label": "30",
        "weather": {"current_temp_c": 30.0, "running_daily_max_c": 30.0},
        "timing_evidence": {
            "fifth_layer_verdict": "HEATING_CONTINUES",
            "uncertainty_reasons": [],
        },
    }
    result = build_airport_transition_event(
        event(),
        peak_timing=timing(uncertainty=["post_rain_reheating_possible"]),
        previous_event=previous,
    )

    assert result["strategy_observations"]["PRE_HIT_NEXT_YES"]["status"] == "OBSERVED"
    assert result["strategy_observations"]["REHEAT_REVERSAL_YES"]["status"] == "NO_EVIDENCE"


def test_global_arbiter_chooses_weather_supported_degree_not_cheap_current_tail() -> None:
    source = event()
    source["probability_surface"]["rows"] = [
        {"bucket_label": "31", "probability": .10},
        {"bucket_label": "32", "probability": .60},
        {"bucket_label": "33", "probability": .30},
    ]
    cheap_current = source["ladder_roles"]["current_yes"]
    cheap_current.update({
        "best_ask": .001,
        "best_bid": None,
        "spread": None,
        "asks_top": [{"price": .001, "size": 5000.0}],
        "bids_top": [],
    })

    result = build_airport_transition_event(
        source, peak_timing=timing(),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )

    assert result["strategy_observations"]["CONFIRMED_FACT_LAG_YES"]["candidate"]["bucket_label"] == "31"
    assert result["single_monetary_shadow_selection"]["bucket_label"] == "32"
    assert result["single_monetary_shadow_selection"]["probability"] == .6


def test_zero_calibration_sample_still_chooses_degree_from_weather_not_market() -> None:
    source = event()
    source["model"]["calibration_sample_size"] = 0
    source["probability_surface"]["rows"] = [
        {"bucket_label": "31", "probability": .10},
        {"bucket_label": "32", "probability": .70},
        {"bucket_label": "33", "probability": .20},
    ]
    # Market midpoint strongly favors 33, but it must not own degree choice.
    source["ladder_roles"]["higher_step_1_yes"].update({
        "best_bid": .08, "best_ask": .10,
    })
    source["ladder_roles"]["higher_step_2_yes"].update({
        "best_bid": .80, "best_ask": .82,
    })

    result = build_airport_transition_event(source, peak_timing=timing())
    candidate = result["strategy_observations"]["EARLY_FORECAST_VALUE"]["candidate"]

    assert result["joint_probability_surface"]["weather_weight"] == 0.0
    assert candidate["bucket_label"] == "32"
    assert candidate["weather_probability"] == .7


def test_early_forecast_searches_full_ladder_beyond_plus_two() -> None:
    source = event()
    higher = quote("34", "YES", .40, .37, role="unassigned_yes")
    mode = quote("35", "YES", .55, .52, role="unassigned_yes")
    source["market_ladder"].extend([higher, mode])
    source["probability_surface"]["rows"] = [
        {"bucket_label": "31", "probability": .05},
        {"bucket_label": "32", "probability": .10},
        {"bucket_label": "33", "probability": .15},
        {"bucket_label": "34", "probability": .20},
        {"bucket_label": "35", "probability": .50},
    ]

    result = build_airport_transition_event(source, peak_timing=timing())
    candidate = result["strategy_observations"]["EARLY_FORECAST_VALUE"]["candidate"]

    assert candidate["bucket_label"] == "35"
    assert candidate["weather_probability"] == .5
    assert candidate["role"] == "unassigned_yes"


def test_builder_runs_from_tmp_and_persists_health_journal_and_portfolio(tmp_path: Path) -> None:
    atomic_path = tmp_path / "atomic.json"
    timing_path = tmp_path / "timing.json"
    output_path = tmp_path / "out/latest.json"
    health_path = tmp_path / "out/health.json"
    state_path = tmp_path / "out/state.json"
    journal_dir = tmp_path / "out/journal"
    atomic_path.write_text(json.dumps({
        "capture_generation_id": "g-airport-v1",
        "probability_formula_version": "market_interval_normal_calibrated_v1",
        "events": [event()],
    }), encoding="utf-8")
    timing_path.write_text(json.dumps({"rows": [timing()]}), encoding="utf-8")

    subprocess.run([
        sys.executable, str(BUILDER_PATH), "--atomic", str(atomic_path),
        "--timing", str(timing_path), "--output", str(output_path),
        "--health", str(health_path), "--state", str(state_path),
        "--journal-dir", str(journal_dir),
        "--decision-at-utc", "2026-08-03T14:00:00+00:00",
    ], cwd="/tmp", check=True, capture_output=True, text=True)

    payload = json.loads(output_path.read_text())
    health = json.loads(health_path.read_text())
    state = json.loads(state_path.read_text())
    assert payload["summary"]["active_positions"] == 0
    assert payload["portfolio_actions"][0]["action"] == "OBSERVE"
    pre_hit = payload["events"][0]["strategy_observations"]["PRE_HIT_NEXT_YES"]
    assert "transition_exit_policy_not_causally_proven" in pre_hit[
        "candidate"
    ]["monetary_shadow_contract"]["reasons"]
    assert len(payload["strategy_ledgers"]) == 6
    assert health["overall_status"] == "NO_EVIDENCE"
    assert all(row["status"] != "BROKEN" for row in health["invariants"])
    assert len(state["active_positions"]) == 0
    assert len(list(journal_dir.glob("*.jsonl"))) == 1
    assert payload["change_gate"]["paper_version_promotion_allowed"] is False


def test_replay_keeps_negative_and_missing_evidence_cases(tmp_path: Path) -> None:
    atomic_dir = tmp_path / "atomic"
    atomic_dir.mkdir()
    first = event()
    second = event()
    second["icao"] = "ZBAA"
    second["city"] = "Beijing"
    second["event_slug"] = "beijing-aug-3"
    second["source_status"] = "source_missing"
    (atomic_dir / "001.json").write_text(json.dumps({
        "captured_at_utc": "2026-08-03T14:00:00Z",
        "capture_generation_id": "g1",
        "probability_formula_version": "v1",
        "events": [first],
    }))
    (atomic_dir / "002.json").write_text(json.dumps({
        "captured_at_utc": "2026-08-03T14:05:00Z",
        "capture_generation_id": "g2",
        "probability_formula_version": "v1",
        "events": [second],
    }))
    timing_path = tmp_path / "timing.json"
    timing_path.write_text(json.dumps({"rows": [timing()]}))
    output = tmp_path / "replay/report.json"

    subprocess.run([
        sys.executable, str(REPLAY_PATH), "--atomic-dir", str(atomic_dir),
        "--timing", str(timing_path), "--output", str(output),
    ], cwd="/tmp", check=True, capture_output=True, text=True)
    report = json.loads(output.read_text())

    assert report["case_count"] == 2
    assert report["source_missing_case_count"] == 1
    assert report["negative_set_preserved"] is True
    assert report["winner_only_selection"] is False
    assert report["acceptance"]["status"] == "NO_EVIDENCE"


def test_combined_portfolio_replacement_uses_real_old_bid_before_new_ask() -> None:
    raw = event()
    built = build_airport_transition_event(
        raw, peak_timing=timing(),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    state = {
        "cash_usd": 99.0,
        "active_positions": {
            "WMKK|2026-08-03": {
                "token_id": "yes-31", "strategy": "CONFIRMED_FACT_LAG_YES",
                "role": "current_yes", "bucket_label": "31", "side": "YES",
                "shares": 2.0, "stake_usd": .9, "entry_fee_usd": 0.0,
                "entry_monetary_shadow_contract": {"status": "ELIGIBLE"},
            }
        },
    }

    actions = BUILDER.apply_combined_portfolio([built], [raw], state, fee_rate=.05)

    assert actions[0]["action"] == "REPLACE"
    assert actions[0]["sold_token_id"] == "yes-31"
    assert actions[0]["bought_token_id"] == "yes-32"
    economics = actions[0]["replacement_economics"]
    assert economics["old_average_bid"] == .42
    assert economics["old_bid_depth_usd"] == 100.0
    assert economics["new_average_ask"] == .1
    assert economics["new_ask_depth_usd"] == 100.0
    assert economics["exit_fee_usd"] > 0
    assert economics["new_entry_fee_usd"] > 0
    assert economics["old_quote_freshness"]["status"] == "fresh"
    assert economics["old_weather_probability"] == .2
    assert economics["new_weather_probability"] == .7
    assert actions[0]["old_weather_probability"] == .2
    assert actions[0]["new_weather_probability"] == .7
    assert actions[0]["switch_expected_terminal_value_usd"] > actions[0][
        "switch_expected_increment_usd"
    ]
    assert actions[0]["switch_expected_increment_usd"] == round(
        actions[0]["switch_expected_terminal_value_usd"]
        - actions[0]["replacement_economics"]["hold_expected_value_usd"],
        8,
    )
    active = state["active_positions"]["WMKK|2026-08-03"]
    assert active["replaced_token_id"] == "yes-31"
    assert len(active["replacement_history"]) == 1
    replacement = active["replacement_history"][0]
    assert replacement["replacement_id"] == actions[0]["replacement_id"]
    assert replacement["sold_token_id"] == "yes-31"
    assert replacement["bought_token_id"] == "yes-32"
    assert replacement["replacement_realized_pnl_usd"] == actions[0][
        "replacement_realized_pnl_usd"
    ]
    assert replacement["replacement_economics"] == economics


def test_active_position_without_replacement_is_reported_as_hold() -> None:
    raw = event()
    built = build_airport_transition_event(
        raw, peak_timing=timing(),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    built["single_monetary_shadow_selection"] = None
    state = {
        "cash_usd": 99.0,
        "active_positions": {
            "WMKK|2026-08-03": {
                "token_id": "yes-31",
                "strategy": "CONFIRMED_FACT_LAG_YES",
                "role": "current_yes",
                "bucket_label": "31",
                "side": "YES",
                "shares": 2.0,
                "stake_usd": .9,
                "entry_fee_usd": 0.0,
                "entry_monetary_shadow_contract": {"status": "ELIGIBLE"},
            }
        },
    }

    actions = BUILDER.apply_combined_portfolio(
        [built], [raw], state, fee_rate=.05,
    )

    assert len(actions) == 1
    action = actions[0]
    assert action["exposure_key"] == "WMKK|2026-08-03"
    assert action["action"] == "HOLD"
    assert action["reason"] == "no_positive_executable_replacement"
    assert action["token_id"] == "yes-31"
    assert action["observations_retained"] is True
    observation = action["replacement_observation"]
    assert BUILDER._replacement_observation_valid(observation) is True
    assert observation["incumbent_exit"]["best_bid"] == .42
    assert observation["incumbent_exit"]["bid_depth_usd"] == 100.0
    assert observation["incumbent_exit"]["scenario_status"] == "PROVEN"
    assert observation["candidate_count"] == len(
        built["strategy_candidates"]
    )
    assert all(
        "contract_reasons" in candidate
        and "best_ask" in candidate["quote"]
        and "best_bid" in candidate["quote"]
        for candidate in observation["candidates"]
    )
    active = state["active_positions"]["WMKK|2026-08-03"]
    assert active["token_id"] == "yes-31"
    assert active["latest_replacement_evidence"] == observation
    assert active["latest_exit_evidence"]["best_bid"] == .42
    assert active["latest_exit_evidence"]["bid_depth_usd"] == 100.0
    assert active["latest_exit_evidence"]["quick_exit"]["status"] == "executable"
    assert active["latest_market_observation_generation_id"] == (
        built["capture_generation_id"]
    )


def test_active_position_same_token_hold_persists_latest_exit_evidence() -> None:
    raw = event()
    built = build_airport_transition_event(
        raw, peak_timing=timing(),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    selected = next(
        candidate for candidate in built["strategy_candidates"]
        if candidate.get("token_id") == "yes-31"
    )
    built["single_monetary_shadow_selection"] = selected
    state = {
        "cash_usd": 99.0,
        "active_positions": {
            "WMKK|2026-08-03": {
                "token_id": "yes-31",
                "strategy": "CONFIRMED_FACT_LAG_YES",
                "role": "current_yes",
                "bucket_label": "31",
                "side": "YES",
                "shares": 2.0,
                "stake_usd": .9,
                "entry_fee_usd": 0.0,
                "entry_monetary_shadow_contract": {"status": "ELIGIBLE"},
            }
        },
    }

    actions = BUILDER.apply_combined_portfolio(
        [built], [raw], state, fee_rate=.05,
    )

    assert actions[0]["action"] == "HOLD"
    observation = actions[0]["replacement_observation"]
    assert BUILDER._replacement_observation_valid(observation) is True
    assert observation["incumbent_exit"]["best_bid"] == .42
    assert state["active_positions"]["WMKK|2026-08-03"][
        "latest_exit_evidence"
    ]["quick_exit"]["status"] == "executable"


def test_stale_repeat_preserves_fresh_exit_as_observation_only() -> None:
    raw = event()
    fresh = build_airport_transition_event(
        raw, peak_timing=timing(),
        decision_at=datetime(2026, 8, 3, 14, 4, tzinfo=timezone.utc),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    fresh["single_monetary_shadow_selection"] = None
    state = {
        "cash_usd": 99.0,
        "active_positions": {
            "WMKK|2026-08-03": {
                "token_id": "yes-31", "strategy": "CONFIRMED_FACT_LAG_YES",
                "role": "current_yes", "bucket_label": "31", "side": "YES",
                "shares": 2.0, "stake_usd": .9, "entry_fee_usd": 0.0,
                "entry_monetary_shadow_contract": {"status": "ELIGIBLE"},
            }
        },
    }

    first_actions = BUILDER.apply_combined_portfolio(
        [fresh], [raw], state, fee_rate=.05,
    )
    active = state["active_positions"]["WMKK|2026-08-03"]
    retained = active["latest_fresh_executable_exit_evidence"]
    assert first_actions[0]["action"] == "HOLD"
    assert retained["status"] == "PROVEN"
    assert retained["incumbent_exit"]["best_bid"] == .42
    assert retained["historical_observation_only"] is True
    assert retained["decision_influence"] is False
    retained_hash = retained["evidence_sha256"]

    stale_raw = deepcopy(raw)
    for quote in stale_raw["strategy_roles"].values():
        quote["book_timestamp"] = "2026-08-03T14:05:00+00:00"
        quote["captured_at_utc"] = "2026-08-03T14:05:00+00:00"
    stale = build_airport_transition_event(
        stale_raw, peak_timing=timing(),
        decision_at=datetime(2026, 8, 3, 14, 12, tzinfo=timezone.utc),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    stale["single_monetary_shadow_selection"] = None

    second_actions = BUILDER.apply_combined_portfolio(
        [stale], [stale_raw], state, fee_rate=.05,
    )

    assert second_actions[0]["action"] != "REPLACE"
    assert active["latest_exit_evidence"]["scenario_status"] == "NO_EVIDENCE"
    assert active["latest_exit_evidence"]["scenario_reason"] == "stale_quote"
    assert active["latest_fresh_executable_exit_evidence"][
        "evidence_sha256"
    ] == retained_hash
    assert active["latest_fresh_executable_exit_evidence"][
        "decision_influence"
    ] is False
    assert BUILDER._fresh_executable_exit_evidence_valid(
        active["latest_fresh_executable_exit_evidence"]
    ) is True

    health = BUILDER.build_health({
        "capture_generation_id": stale["capture_generation_id"],
        "events": [stale],
        "portfolio_actions": second_actions,
    }, state)
    current_exit = next(
        row for row in health["invariants"]
        if row["invariant"] == "active_position_executable_exit_evidence"
    )
    historical_exit = next(
        row for row in health["invariants"]
        if row["invariant"]
        == "active_position_historical_fresh_exit_evidence"
    )
    assert current_exit["status"] == "NO_EVIDENCE"
    assert historical_exit["status"] == "PROVEN"


def test_missing_bid_does_not_create_historical_executable_exit() -> None:
    raw = event()
    current = raw["ladder_roles"]["current_yes"]
    current["best_bid"] = None
    current["bid_depth_usd"] = 0.0
    current["bids_top"] = []
    current["status"] = "ask_only"
    built = build_airport_transition_event(
        raw, peak_timing=timing(),
        decision_at=datetime(2026, 8, 3, 14, 4, tzinfo=timezone.utc),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    built["single_monetary_shadow_selection"] = None
    state = {
        "cash_usd": 99.0,
        "active_positions": {
            "WMKK|2026-08-03": {
                "token_id": "yes-31", "strategy": "CONFIRMED_FACT_LAG_YES",
                "role": "current_yes", "bucket_label": "31", "side": "YES",
                "shares": 2.0, "stake_usd": .9, "entry_fee_usd": 0.0,
                "entry_monetary_shadow_contract": {"status": "ELIGIBLE"},
            }
        },
    }

    actions = BUILDER.apply_combined_portfolio(
        [built], [raw], state, fee_rate=.05,
    )

    active = state["active_positions"]["WMKK|2026-08-03"]
    assert actions[0]["action"] != "REPLACE"
    assert active["latest_exit_evidence"]["scenario_reason"] == (
        "missing_or_insufficient_bid"
    )
    assert "latest_fresh_executable_exit_evidence" not in active


def test_health_marks_tampered_historical_fresh_exit_broken() -> None:
    raw = event()
    built = build_airport_transition_event(
        raw, peak_timing=timing(),
        decision_at=datetime(2026, 8, 3, 14, 4, tzinfo=timezone.utc),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    built["single_monetary_shadow_selection"] = None
    state = {
        "cash_usd": 99.0,
        "active_positions": {
            "WMKK|2026-08-03": {
                "token_id": "yes-31", "strategy": "CONFIRMED_FACT_LAG_YES",
                "role": "current_yes", "bucket_label": "31", "side": "YES",
                "shares": 2.0, "stake_usd": .9, "entry_fee_usd": 0.0,
                "entry_monetary_shadow_contract": {"status": "ELIGIBLE"},
            }
        },
    }
    actions = BUILDER.apply_combined_portfolio(
        [built], [raw], state, fee_rate=.05,
    )
    state["active_positions"]["WMKK|2026-08-03"][
        "latest_fresh_executable_exit_evidence"
    ]["incumbent_exit"]["best_bid"] = .99

    health = BUILDER.build_health({
        "capture_generation_id": built["capture_generation_id"],
        "events": [built],
        "portfolio_actions": actions,
    }, state)
    invariant = next(
        row for row in health["invariants"]
        if row["invariant"]
        == "active_position_historical_fresh_exit_evidence"
    )
    assert invariant["status"] == "BROKEN"
    assert "WMKK|2026-08-03" in invariant["reason"]


def test_health_rejects_tampered_active_replacement_observation() -> None:
    raw = event()
    built = build_airport_transition_event(
        raw, peak_timing=timing(),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    built["single_monetary_shadow_selection"] = None
    state = {
        "cash_usd": 99.0,
        "active_positions": {
            "WMKK|2026-08-03": {
                "token_id": "yes-31",
                "strategy": "CONFIRMED_FACT_LAG_YES",
                "role": "current_yes",
                "bucket_label": "31",
                "side": "YES",
                "shares": 2.0,
                "stake_usd": .9,
                "entry_fee_usd": 0.0,
                "entry_monetary_shadow_contract": {"status": "ELIGIBLE"},
            }
        },
    }
    actions = BUILDER.apply_combined_portfolio(
        [built], [raw], state, fee_rate=.05,
    )
    actions[0]["replacement_observation"]["candidate_count"] += 1
    health = BUILDER.build_health({
        "capture_generation_id": "g-tampered-replacement",
        "events": [built],
        "portfolio_actions": actions,
    }, state)
    row = next(
        item for item in health["invariants"]
        if item["invariant"] == "active_replacement_observation_passport"
    )
    assert row["status"] == "BROKEN"


def test_replacement_cannot_leave_more_likely_degree_for_cheaper_tail() -> None:
    raw = event()
    raw["probability_surface"]["rows"] = [
        {"bucket_label": "31", "probability": .55},
        {"bucket_label": "32", "probability": .35},
        {"bucket_label": "33", "probability": .10},
    ]
    # Preserve the KSFO failure shape: the new degree is very cheap and has
    # attractive nominal EV, but the incumbent degree remains weather-first.
    raw["ladder_roles"]["higher_step_1_yes"]["best_ask"] = .02
    raw["ladder_roles"]["higher_step_1_yes"]["asks_top"] = [
        {"price": .02, "size": 1000.0},
    ]
    built = build_airport_transition_event(
        raw, peak_timing=timing(),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    state = {
        "cash_usd": 99.0,
        "active_positions": {
            "WMKK|2026-08-03": {
                "token_id": "yes-31", "strategy": "CONFIRMED_FACT_LAG_YES",
                "role": "current_yes", "bucket_label": "31", "side": "YES",
                "shares": 2.0, "stake_usd": .9, "entry_fee_usd": 0.0,
                "entry_monetary_shadow_contract": {"status": "ELIGIBLE"},
            }
        },
    }

    actions = BUILDER.apply_combined_portfolio([built], [raw], state, fee_rate=.05)

    assert actions[0]["action"] == "HOLD"
    assert actions[0]["reason"] == "replacement_target_not_more_weather_supported"
    assert actions[0]["old_weather_probability"] == .55
    assert actions[0]["new_weather_probability"] == .35
    assert actions[0]["observations_retained"] is True
    assert state["active_positions"]["WMKK|2026-08-03"]["token_id"] == "yes-31"


def test_health_breaks_if_weather_priority_is_bypassed_on_replacement() -> None:
    health = BUILDER.build_health({
        "capture_generation_id": "g-weather-priority",
        "events": [],
        "portfolio_actions": [{
            "action": "REPLACE",
            "exposure_key": "KSFO|2026-07-30",
            "old_weather_probability": .47,
            "new_weather_probability": .33,
        }],
    }, {})

    invariant = next(
        row for row in health["invariants"]
        if row["invariant"] == "replacement_degree_weather_priority"
    )
    assert invariant["status"] == "BROKEN"
    assert health["overall_status"] == "BROKEN"


def test_health_surfaces_provisional_weather_adverse_to_active_no_position() -> None:
    raw = event()
    raw["weather"].update({
        "operational_running_daily_max_c": 31.0,
        "official_history_running_daily_max_c": 30.0,
        "official_history_finalized": False,
        "source_status": "operational_fast_available_history_conflict",
    })
    built = build_airport_transition_event(raw, peak_timing=timing())
    built.update({"market_unit": "C", "bucket_rule": "nearest_integer"})
    state = {
        "active_positions": {
            "WMKK|2026-08-03": {
                "icao": "WMKK", "settlement_station": "WMKK",
                "market_date": "2026-08-03", "market_temperature_unit": "C",
                "bucket_rule": "nearest_integer", "bucket_label": "31",
                "side": "NO",
            }
        }
    }
    health = BUILDER.build_health({
        "capture_generation_id": "g-weather-adverse",
        "events": [built],
        "portfolio_actions": [{
            "exposure_key": "WMKK|2026-08-03", "action": "HOLD",
        }],
    }, state)

    invariant = next(
        row for row in health["invariants"]
        if row["invariant"] == "active_position_current_weather_alignment"
    )
    assert invariant["status"] == "NO_EVIDENCE"
    assert "operational_station_day_adverse_to_active_position" in invariant[
        "reason"
    ]


def test_health_surfaces_settlement_history_max_adverse_to_active_yes() -> None:
    """The settlement-source running max must not be hidden by lower feeds."""

    raw = event()
    raw["weather"].update({
        "operational_running_daily_max_c": 27.0,
        "official_history_running_daily_max_c": 28.0,
        "official_history_finalized": False,
        "source_status": "operational_fast_available_history_conflict",
    })
    built = build_airport_transition_event(raw, peak_timing=timing())
    built.update({"market_unit": "C", "bucket_rule": "nearest_integer"})
    state = {
        "active_positions": {
            "WMKK|2026-08-03": {
                "icao": "WMKK", "settlement_station": "WMKK",
                "market_date": "2026-08-03", "market_temperature_unit": "C",
                "bucket_rule": "nearest_integer", "bucket_label": "27",
                "side": "YES",
            }
        }
    }
    health = BUILDER.build_health({
        "capture_generation_id": "g-settlement-max-adverse",
        "events": [built],
        "portfolio_actions": [{
            "exposure_key": "WMKK|2026-08-03", "action": "HOLD",
        }],
    }, state)

    invariant = next(
        row for row in health["invariants"]
        if row["invariant"] == "active_position_current_weather_alignment"
    )
    assert invariant["status"] == "NO_EVIDENCE"
    assert (
        "settlement_station_official_history_adverse_to_active_position"
        in invariant["reason"]
    )
    row = health["active_position_weather_alignment"][0]
    assert row["effective_running_daily_max_source"] == (
        "settlement_station_official_history_running_max"
    )
    assert row["operational_running_daily_max_c"] == 28.0
    assert row["raw_operational_running_daily_max_c"] == 27.0
    assert row["official_history_running_daily_max_c"] == 28.0
    assert row["same_station_source_conflict"] is True


def test_health_uses_final_official_value_over_higher_provisional_max() -> None:
    """Once final, preliminary source highs cannot contradict the result."""

    raw = event()
    raw["weather"].update({
        "operational_running_daily_max_c": 32.0,
        "official_history_running_daily_max_c": 32.0,
        "official_final_c": 31.0,
        "official_history_finalized": True,
        "source_status": "official_final_available",
    })
    built = build_airport_transition_event(raw, peak_timing=timing())
    built.update({"market_unit": "C", "bucket_rule": "nearest_integer"})
    state = {
        "active_positions": {
            "WMKK|2026-08-03": {
                "icao": "WMKK", "settlement_station": "WMKK",
                "market_date": "2026-08-03", "market_temperature_unit": "C",
                "bucket_rule": "nearest_integer", "bucket_label": "31",
                "side": "YES",
            }
        }
    }
    health = BUILDER.build_health({
        "capture_generation_id": "g-final-authoritative",
        "events": [built],
        "portfolio_actions": [{
            "exposure_key": "WMKK|2026-08-03", "action": "HOLD",
        }],
    }, state)

    row = health["active_position_weather_alignment"][0]
    assert row["status"] == "PROVEN"
    assert row["effective_running_daily_max_source"] == (
        "settlement_station_official_final"
    )
    assert row["operational_running_daily_max_c"] == 31.0
    assert row["raw_operational_running_daily_max_c"] == 32.0
    assert row["official_final_c"] == 31.0


def test_health_uses_final_official_value_after_event_rollover() -> None:
    """A finalized prior-day result remains visible while its token is open."""

    state = {
        "active_positions": {
            "CYYZ|2026-08-07": {
                "icao": "CYYZ", "settlement_station": "CYYZ",
                "market_date": "2026-08-07", "market_temperature_unit": "C",
                "bucket_rule": "nearest_integer", "bucket_label": "27",
                "side": "YES",
            }
        }
    }
    health = BUILDER.build_health({
        "capture_generation_id": "g-after-rollover",
        "events": [],
        "portfolio_actions": [],
        "active_position_official_weather": {
            "CYYZ|2026-08-07": {
                "official_final_c": 26.0,
                "source_status": "PROVEN",
                "passport_sha256": "a" * 64,
                "official_market_settlement_pending": True,
            },
        },
    }, state)

    row = health["active_position_weather_alignment"][0]
    assert row["status"] == "NO_EVIDENCE"
    assert row["reason"] == (
        "finalized_station_day_adverse_exchange_settlement_pending"
    )
    assert row["effective_running_daily_max_source"] == (
        "settlement_station_official_final"
    )
    assert row["official_final_c"] == 26.0
    assert row["operational_bucket_relation"] == "below"


def test_health_overlays_final_official_value_on_active_exit_only_event() -> None:
    """A retained active-token board must not hide a proven closeout."""

    raw = event()
    raw["icao"] = "CYYZ"
    raw["local_date"] = "2026-08-07"
    raw["weather"].update({
        "settlement_station": "CYYZ",
        "market_station": "CYYZ",
        "operational_running_daily_max_c": 27.0,
        "official_final_c": 26.0,
        "official_history_finalized": False,
        "source_status": "operational_fast_available_history_pending",
    })
    built = build_airport_transition_event(raw, peak_timing=timing())
    built.update({"market_unit": "C", "bucket_rule": "nearest_integer"})
    original_weather = deepcopy(built["weather"])
    state = {
        "active_positions": {
            "CYYZ|2026-08-07": {
                "icao": "CYYZ", "settlement_station": "CYYZ",
                "market_date": "2026-08-07",
                "market_temperature_unit": "C",
                "bucket_rule": "nearest_integer", "bucket_label": "27",
                "side": "YES",
            }
        }
    }
    health = BUILDER.build_health({
        "capture_generation_id": "g-exit-only-final",
        "events": [built],
        "portfolio_actions": [{
            "exposure_key": "CYYZ|2026-08-07", "action": "HOLD",
        }],
        "active_position_official_weather": {
            "CYYZ|2026-08-07": {
                "official_final_c": 26.0,
                "source_status": "PROVEN",
                "passport_sha256": "a" * 64,
                "official_market_settlement_pending": True,
            },
        },
    }, state)

    row = health["active_position_weather_alignment"][0]
    assert row["status"] == "NO_EVIDENCE"
    assert row["reason"] == (
        "finalized_station_day_adverse_exchange_settlement_pending"
    )
    assert row["official_final_c"] == 26.0
    assert row["official_history_finalized"] is True
    assert row["official_market_settlement_pending"] is True
    assert row["raw_operational_running_daily_max_c"] == 27.0
    assert built["weather"] == original_weather


def test_health_overlays_hko_final_on_active_exit_only_event() -> None:
    raw = event()
    raw["icao"] = "VHHH"
    raw["local_date"] = "2026-08-03"
    raw["weather"].update({
        "market_station": "HKO",
        "settlement_station": "HKO",
        "hko_running_daily_max_c": 29.1,
        "hko_final_daily_max_c": None,
        "official_history_finalized": False,
    })
    built = build_airport_transition_event(raw, peak_timing=timing())
    built.update({"market_unit": "C", "bucket_rule": "one_decimal_floor"})
    state = {
        "active_positions": {
            "HKO|2026-08-03": {
                "icao": "VHHH", "settlement_station": "HKO",
                "market_date": "2026-08-03",
                "market_temperature_unit": "C",
                "bucket_rule": "one_decimal_floor", "bucket_label": "29",
                "side": "YES",
            }
        }
    }
    health = BUILDER.build_health({
        "capture_generation_id": "g-hko-exit-only-final",
        "events": [built],
        "portfolio_actions": [{
            "exposure_key": "HKO|2026-08-03", "action": "HOLD",
        }],
        "active_position_official_weather": {
            "HKO|2026-08-03": {
                "official_final_c": 28.4,
                "source_status": "PROVEN",
                "passport_sha256": "b" * 64,
                "official_market_settlement_pending": True,
            },
        },
    }, state)

    row = health["active_position_weather_alignment"][0]
    assert row["status"] == "NO_EVIDENCE"
    assert row["reason"] == (
        "finalized_station_day_adverse_exchange_settlement_pending"
    )
    assert row["official_final_c"] == 28.4
    assert row["official_history_finalized"] is True
    assert row["operational_bucket_relation"] == "below"


def test_health_breaks_if_finalized_weather_contradicts_active_position() -> None:
    raw = event()
    raw["weather"].update({
        "operational_running_daily_max_c": 31.0,
        "official_history_running_daily_max_c": 31.0,
        "official_history_finalized": True,
        "source_status": "official_final_available",
    })
    built = build_airport_transition_event(raw, peak_timing=timing())
    built.update({"market_unit": "C", "bucket_rule": "nearest_integer"})
    state = {
        "active_positions": {
            "WMKK|2026-08-03": {
                "icao": "WMKK", "settlement_station": "WMKK",
                "market_date": "2026-08-03", "market_temperature_unit": "C",
                "bucket_rule": "nearest_integer", "bucket_label": "31",
                "side": "NO",
            }
        }
    }
    health = BUILDER.build_health({
        "capture_generation_id": "g-weather-final",
        "events": [built],
        "portfolio_actions": [{
            "exposure_key": "WMKK|2026-08-03", "action": "HOLD",
        }],
    }, state)

    invariant = next(
        row for row in health["invariants"]
        if row["invariant"] == "active_position_current_weather_alignment"
    )
    assert invariant["status"] == "BROKEN"
    assert "finalized_station_day_contradicts_active_position" in invariant[
        "reason"
    ]
    assert health["overall_status"] == "BROKEN"


def test_health_matches_hko_position_by_settlement_station_and_floor_rule() -> None:
    raw = event()
    raw["icao"] = "VHHH"
    raw["weather"].update({
        "market_station": "HKO",
        "settlement_station": "HKO",
        "hko_running_daily_max_c": 28.9,
        "official_history_finalized": False,
    })
    built = build_airport_transition_event(raw, peak_timing=timing())
    built.update({"market_unit": "C", "bucket_rule": "one_decimal_floor"})
    state = {
        "active_positions": {
            "HKO|2026-08-03": {
                "icao": "VHHH", "settlement_station": "HKO",
                "market_date": "2026-08-03", "market_temperature_unit": "C",
                "bucket_rule": "one_decimal_floor", "bucket_label": "28°C",
                "side": "NO",
            }
        }
    }
    health = BUILDER.build_health({
        "capture_generation_id": "g-hko-weather-adverse",
        "events": [built],
        "portfolio_actions": [{
            "exposure_key": "HKO|2026-08-03", "action": "HOLD",
        }],
    }, state)

    invariant = next(
        row for row in health["invariants"]
        if row["invariant"] == "active_position_current_weather_alignment"
    )
    assert invariant["status"] == "NO_EVIDENCE"
    assert "operational_station_day_adverse_to_active_position" in invariant[
        "reason"
    ]
    assert "active_position_current_event_missing" not in invariant["reason"]


def test_health_weather_alignment_is_vacuously_proven_without_positions() -> None:
    health = BUILDER.build_health({
        "capture_generation_id": "g-no-active-weather-alignment",
        "events": [],
        "portfolio_actions": [],
    }, {"active_positions": {}})

    invariant = next(
        row for row in health["invariants"]
        if row["invariant"] == "active_position_current_weather_alignment"
    )
    assert invariant == {
        "invariant": "active_position_current_weather_alignment",
        "status": "PROVEN",
        "reason": "no active positions",
    }


def test_health_breaks_if_current_money_started_before_expected_window() -> None:
    health = BUILDER.build_health({
        "capture_generation_id": "g-premature-entry",
        "events": [],
        "portfolio_actions": [],
    }, {
        "active_positions": {
            "KSEA|2026-08-05": {
                "entry_monetary_shadow_contract": {
                    "status": "ELIGIBLE",
                    "contract_version": BUILDER.MONEY_CONTRACT_VERSION,
                },
                "entry_timing_evidence": {"phase": "BEFORE_EXPECTED_WINDOW"},
            }
        }
    })

    invariant = next(
        row for row in health["invariants"]
        if row["invariant"] == "no_money_before_expected_peak_window"
    )
    assert invariant["status"] == "BROKEN"
    assert invariant["reason"] == "premature monetary entries=['KSEA|2026-08-05']"
    assert health["overall_status"] == "BROKEN"


def test_health_proves_early_observations_were_retained_without_money() -> None:
    early = timing(phase="BEFORE_EXPECTED_WINDOW", verdict="HEATING_CONTINUES")
    early["minutes_to_peak"] = {"p10": 60, "p50": 120, "p90": 180}
    built = build_airport_transition_event(event(), peak_timing=early)

    health = BUILDER.build_health({
        "capture_generation_id": "g-early-observation",
        "events": [built],
        "portfolio_actions": [{
            "exposure_key": "WMKK|2026-08-03",
            "action": "OBSERVE",
        }],
    }, {})

    invariant = next(
        row for row in health["invariants"]
        if row["invariant"] == "no_money_before_expected_peak_window"
    )
    assert invariant == {
        "invariant": "no_money_before_expected_peak_window",
        "status": "PROVEN",
        "reason": "early observations retained without money=1",
    }


def test_existing_active_position_is_migrated_to_station_passport_without_reopening() -> None:
    raw = event()
    built = build_airport_transition_event(
        raw, peak_timing=timing(),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    state = {
        "cash_usd": 99.0,
        "active_positions": {
            "WMKK|2026-08-03": {
                "token_id": "yes-32", "strategy": "PRE_HIT_NEXT_YES",
                "role": "higher_step_1_yes", "bucket_label": "32", "side": "YES",
                "shares": 10.0, "stake_usd": 1.0, "entry_fee_usd": .005,
                "entry_monetary_shadow_contract": {"status": "ELIGIBLE"},
            }
        },
    }
    actions = BUILDER.apply_combined_portfolio([built], [raw], state, fee_rate=.05)
    migrated = state["active_positions"]["WMKK|2026-08-03"]
    assert actions[0]["action"] == "HOLD"
    assert migrated["settlement_station"] == "WMKK"
    assert migrated["market_date"] == "2026-08-03"
    assert migrated["entry_passport"]["station_contract"]["source_roles"]["official_settlement"] == "weather_underground_daily_history_summary"


def test_legacy_active_position_is_quarantined_from_replacement() -> None:
    raw = event()
    built = build_airport_transition_event(
        raw, peak_timing=timing(),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    state = {
        "cash_usd": 99.0,
        "active_positions": {
            "WMKK|2026-08-03": {
                "token_id": "yes-31",
                "strategy": "EARLY_FORECAST_VALUE",
                "role": "current_yes",
                "bucket_label": "31",
                "side": "YES",
                "shares": 2.0,
                "stake_usd": .9,
                "entry_fee_usd": 0.0,
            }
        },
    }

    actions = BUILDER.apply_combined_portfolio([built], [raw], state, fee_rate=.05)

    assert actions[0]["action"] == "HOLD_QUARANTINED"
    assert actions[0]["reason"] == "legacy_entry_contract_not_proven"
    assert state["active_positions"]["WMKK|2026-08-03"]["token_id"] == "yes-31"


def test_absent_legacy_position_is_preserved_in_quarantined_epoch() -> None:
    state = {"active_positions": {
        "WSSS|2026-08-03": {"token_id": "legacy-token", "shares": 2.0},
    }}
    payload, state = BUILDER.build_payload(
        {"capture_generation_id": "g-empty", "events": []}, {"rows": []}, state,
        stake_usd=1.0, fee_rate=.05,
    )
    assert state["active_positions"] == {}
    epoch = state["quarantined_accounting_epochs"][0]
    position = epoch["active_positions"]["WSSS|2026-08-03"]
    assert position["settlement_station"] == "WSSS"
    assert position["market_date"] == "2026-08-03"
    assert position["market_temperature_unit"] is None
    assert position["entry_passport"]["status"] == "NO_EVIDENCE"
    assert payload["summary"]["position_passports_migrated"] == 1
    assert payload["accounting_quarantine"]["quarantined"] is True
    assert epoch["all_observations_retained"] is True


def test_combined_portfolio_does_not_replace_when_old_bid_is_missing() -> None:
    raw = event()
    old = raw["ladder_roles"]["current_yes"]
    old["best_bid"] = None
    old["bids_top"] = []
    old["bid_depth_usd"] = 0.0
    built = build_airport_transition_event(
        raw, peak_timing=timing(),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    state = {
        "cash_usd": 99.0,
        "active_positions": {
            "WMKK|2026-08-03": {
                "token_id": "yes-31", "strategy": "CONFIRMED_FACT_LAG_YES",
                "role": "current_yes", "bucket_label": "31", "side": "YES",
                "shares": 2.0, "stake_usd": .9, "entry_fee_usd": 0.0,
                "entry_monetary_shadow_contract": {"status": "ELIGIBLE"},
            }
        },
    }

    actions = BUILDER.apply_combined_portfolio([built], [raw], state, fee_rate=.05)

    assert actions[0]["exposure_key"] == "WMKK|2026-08-03"
    assert actions[0]["action"] == "REPLACEMENT_NO_EVIDENCE"
    assert actions[0]["reason"] == "missing_or_insufficient_exit_bid"
    assert actions[0]["replacement_economics"]["old_best_bid"] is None
    assert actions[0]["replacement_economics"]["exit_status"] == "NO_EVIDENCE"
    assert state["active_positions"]["WMKK|2026-08-03"]["token_id"] == "yes-31"


def test_replacement_and_exit_scenarios_use_decision_time_freshness() -> None:
    raw = event()
    # The incumbent quote is five minutes old while the replacement quote is
    # genuinely current.  Reload time must not refresh the incumbent bid.
    for role in ("higher_step_1_yes", "higher_step_2_yes"):
        raw["ladder_roles"][role]["captured_at_utc"] = (
            "2026-08-03T14:05:00+00:00"
        )
        raw["ladder_roles"][role]["book_timestamp"] = (
            "2026-08-03T14:05:00+00:00"
        )
    raw["strategy_roles"]["higher_step_1_no"]["captured_at_utc"] = (
        "2026-08-03T14:05:00+00:00"
    )
    raw["strategy_roles"]["higher_step_1_no"]["book_timestamp"] = (
        "2026-08-03T14:05:00+00:00"
    )
    built = build_airport_transition_event(
        raw, peak_timing=timing(),
        decision_at=datetime(2026, 8, 3, 14, 5, 1, tzinfo=timezone.utc),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    state = {
        "cash_usd": 99.0,
        "active_positions": {
            "WMKK|2026-08-03": {
                "token_id": "yes-31", "strategy": "CONFIRMED_FACT_LAG_YES",
                "role": "current_yes", "bucket_label": "31", "side": "YES",
                "shares": 2.0, "stake_usd": .9, "entry_fee_usd": 0.0,
                "entry_monetary_shadow_contract": {"status": "ELIGIBLE"},
            }
        },
    }

    actions = BUILDER.apply_combined_portfolio([built], [raw], state, fee_rate=.05)

    assert actions[0]["action"] == "REPLACEMENT_NO_EVIDENCE"
    assert actions[0]["reason"] == "stale_quote"
    scenarios = built["lifecycle_scenarios"]
    assert scenarios["status"] == "NO_EVIDENCE"
    assert scenarios["reason"] == "stale_quote"
    assert scenarios["quick_exit"]["status"] == "NO_EVIDENCE"
    assert scenarios["partial_25_percent"]["status"] == "NO_EVIDENCE"
    health = BUILDER.build_health({
        "capture_generation_id": "g-stale-exit",
        "events": [built],
        "portfolio_actions": actions,
    }, state)
    exit_invariant = next(
        row for row in health["invariants"]
        if row["invariant"] == "position_exit_quote_freshness"
    )
    assert exit_invariant["status"] == "PROVEN"
    availability = next(
        row for row in health["invariants"]
        if row["invariant"] == "active_position_executable_exit_evidence"
    )
    assert availability["status"] == "NO_EVIDENCE"
    assert "WMKK|2026-08-03" in availability["reason"]


def test_health_exposes_active_position_missing_from_current_board() -> None:
    raw = event()
    payload, state = BUILDER.build_payload(
        {"capture_generation_id": "g-current", "events": [raw]},
        {"rows": [timing()]}, {}, stake_usd=1.0, fee_rate=.05,
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    state["active_positions"]["ZGGG|2026-08-03"] = {
        "token_id": "zggg-token",
        "entry_monetary_shadow_contract": {
            "status": "ELIGIBLE", "contract_version": BUILDER.MONEY_CONTRACT_VERSION,
        },
    }

    health = BUILDER.build_health(payload, state)
    invariant = next(
        row for row in health["invariants"]
        if row["invariant"] == "active_position_current_board_evidence"
    )

    assert invariant["status"] == "NO_EVIDENCE"
    assert "ZGGG|2026-08-03" in invariant["reason"]


def test_health_calls_missing_probability_surface_no_evidence_not_broken() -> None:
    raw = event()
    raw["source_status"] = "source_missing"
    raw["probability_surface"]["rows"] = []
    payload, state = BUILDER.build_payload(
        {"capture_generation_id": "g-missing", "events": [raw]},
        {"rows": [timing()]}, {}, stake_usd=1.0, fee_rate=.05,
    )
    health = BUILDER.build_health(payload, state)

    mass = next(row for row in health["invariants"] if row["invariant"] == "mutually_exclusive_probability_mass")
    assert mass["status"] == "NO_EVIDENCE"
    assert health["overall_status"] == "NO_EVIDENCE"


def test_decision_time_not_capture_time_controls_five_minute_freshness() -> None:
    result = build_airport_transition_event(
        event(),
        peak_timing=timing(),
        decision_at=datetime(2026, 8, 3, 14, 5, 1, tzinfo=timezone.utc),
    )
    candidate = result["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]

    assert result["capture_age_at_decision_seconds"] == 301.0
    assert candidate["economics"]["freshness"]["status"] == "stale_quote"
    assert candidate["economics"]["entry_status"] == "not_executable"
    assert result["single_monetary_shadow_selection"] is None


def test_open_position_freezes_atomic_entry_execution_receipt() -> None:
    raw = event()
    payload, state = BUILDER.build_payload(
        {
            "capture_generation_id": "g-airport-v1",
            "captured_at_utc": "2026-08-03T14:00:00+00:00",
            "events": [raw],
        },
        {"rows": [timing()]}, {}, stake_usd=1.0, fee_rate=.05,
        decision_at=datetime(2026, 8, 3, 14, 0, tzinfo=timezone.utc),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )

    assert payload["portfolio_actions"][0]["action"] == "OPEN"
    position = state["active_positions"]["WMKK|2026-08-03"]
    receipt = position["entry_execution_receipt"]
    assert receipt["status"] == "PROVEN"
    assert receipt["capture_generation_id"] == "g-airport-v1"
    assert receipt["quote"]["best_ask"] == .1
    assert receipt["quote"]["best_bid"] == .08
    assert receipt["quote"]["ask_depth_usd"] == 100.0
    assert receipt["quote"]["bid_depth_usd"] == 100.0
    assert receipt["quote"]["spread"] == pytest.approx(.02)
    assert receipt["fill"]["fully_filled"] is True
    assert receipt["freshness"]["status"] == "fresh"
    invariant = next(
        row for row in BUILDER.build_health(payload, state)["invariants"]
        if row["invariant"] == "position_entry_execution_receipts"
    )
    assert invariant["status"] == "PROVEN"


def test_existing_position_receipt_is_recovered_only_from_entry_generation() -> None:
    raw = event()
    raw["capture_generation_id"] = "g-airport-v1"
    raw["captured_at_utc"] = "2026-08-03T14:00:00+00:00"
    position = {
        "token_id": "yes-32", "role": "higher_step_1_yes",
        "bucket_label": "32", "side": "YES", "stake_usd": 1.0,
        "entry_fee_usd": .0475, "entry_average_ask": .1,
        "shares": 10.0, "capture_generation_id": "g-airport-v1",
        "decision_at_utc": "2026-08-03T14:00:00+00:00",
    }
    state = {"active_positions": {"WMKK|2026-08-03": position}}

    result = BUILDER.backfill_position_entry_receipts(
        state, {"WMKK|2026-08-03": raw},
    )

    assert result == {"changed": 1, "proven": 1, "no_evidence": 0}
    assert position["entry_execution_receipt"]["status"] == "PROVEN"


def test_entry_receipt_uses_same_best_ask_depth_fallback_as_execution() -> None:
    raw = event()
    next_yes = raw["ladder_roles"]["higher_step_1_yes"]
    next_yes["asks_top"] = []
    payload, state = BUILDER.build_payload(
        {
            "capture_generation_id": "g-airport-v1",
            "captured_at_utc": "2026-08-03T14:00:00+00:00",
            "events": [raw],
        },
        {"rows": [timing()]}, {}, stake_usd=1.0, fee_rate=.05,
        decision_at=datetime(2026, 8, 3, 14, 0, tzinfo=timezone.utc),
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )

    assert payload["portfolio_actions"][0]["action"] == "OPEN"
    receipt = state["active_positions"]["WMKK|2026-08-03"][
        "entry_execution_receipt"
    ]
    assert receipt["status"] == "PROVEN"
    assert receipt["fill"]["average_ask"] == .1


def test_duplicate_station_date_is_grouped_to_one_action_and_health_breaks() -> None:
    first = event()
    duplicate = event()
    duplicate["event_slug"] = "duplicate-market-same-station-date"
    payload, state = BUILDER.build_payload(
        {"capture_generation_id": "g-duplicate", "events": [first, duplicate]},
        {"rows": [timing()]}, {}, stake_usd=1.0, fee_rate=.05,
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    health = BUILDER.build_health(payload, state)

    assert len(payload["portfolio_actions"]) == 1
    assert payload["portfolio_actions"][0]["action"] == "OPEN"
    assert len(state["active_positions"]) == 1
    conflict = next(
        row for row in health["invariants"]
        if row["invariant"] == "duplicate_station_date_input"
    )
    action_gate = next(
        row for row in health["invariants"]
        if row["invariant"] == "one_monetary_action_per_station_date_generation"
    )
    assert conflict["status"] == "BROKEN"
    assert action_gate["status"] == "PROVEN"
    assert health["overall_status"] == "BROKEN"


def test_journal_index_deduplicates_capture_generation_without_full_rescan(tmp_path: Path) -> None:
    journal = tmp_path / "journal"
    index = journal / "index.json"
    first = {
        "generated_at_utc": "2026-08-03T14:00:00+00:00",
        "capture_generation_id": "same-generation",
        "events": [{"value": 1}],
        "portfolio_actions": [{"action": "OPEN"}],
        "safety": {"shadow_only": True},
    }
    second = {
        **first,
        "events": [{"value": 2}],
        "portfolio_actions": [{"action": "HOLD"}],
    }

    assert BUILDER.append_journal(first, journal, index)["status"] == "appended"
    assert BUILDER.append_journal(second, journal, index)["status"] == "already_recorded"
    assert len(next(journal.glob("*.jsonl")).read_text().splitlines()) == 1
    saved_index = json.loads(index.read_text())
    assert saved_index["journal_rows"] == 1
    assert set(saved_index["generation_records"]) == {"same-generation"}


def test_journal_keeps_late_official_transition_for_same_capture_generation(tmp_path: Path) -> None:
    journal = tmp_path / "journal"
    index = journal / "index.json"
    base = {
        "generated_at_utc": "2026-08-03T14:00:00+00:00",
        "capture_generation_id": "settlement-generation",
        "events": [], "safety": {"shadow_only": True},
    }
    first = {**base, "portfolio_actions": [{
        "exposure_key": "WMKK|2026-08-03", "action": "OPEN", "token_id": "yes-32",
    }]}
    settlement = {**base, "portfolio_actions": [{
        "exposure_key": "WMKK|2026-08-03", "action": "SETTLE_OFFICIAL",
        "token_id": "yes-32", "final_value_per_share": 1.0,
    }]}
    repeated = {**base, "portfolio_actions": [{
        "exposure_key": "WMKK|2026-08-03", "action": "OBSERVE_SETTLED",
    }]}

    assert BUILDER.append_journal(first, journal, index)["status"] == "appended"
    assert BUILDER.append_journal(settlement, journal, index)["status"] == "appended"
    assert BUILDER.append_journal(repeated, journal, index)["status"] == "already_recorded"
    assert len(next(journal.glob("*.jsonl")).read_text().splitlines()) == 2


def test_journal_rebuilds_missing_index_without_duplicate_transition(tmp_path: Path) -> None:
    journal = tmp_path / "journal"
    index = journal / "index.json"
    payload = {
        "generated_at_utc": "2026-08-03T14:00:00+00:00",
        "capture_generation_id": "crash-generation",
        "events": [],
        "portfolio_actions": [{
            "exposure_key": "WMKK|2026-08-03", "action": "OPEN", "token_id": "yes-32",
        }],
        "safety": {"shadow_only": True},
    }
    assert BUILDER.append_journal(payload, journal, index)["status"] == "appended"
    index.unlink()

    assert BUILDER.append_journal(payload, journal, index)["status"] == "already_recorded"
    assert len(next(journal.glob("*.jsonl")).read_text().splitlines()) == 1


def test_journal_keeps_all_observers_but_references_full_atomic_books(tmp_path: Path) -> None:
    payload, state = BUILDER.build_payload(
        {"capture_generation_id": "compact-generation", "events": [event()]},
        {"rows": [timing()]}, {}, stake_usd=1.0, fee_rate=.05,
    )
    journal = tmp_path / "journal"
    BUILDER.append_journal(payload, journal, journal / "index.json")
    record = json.loads(next(journal.glob("*.jsonl")).read_text())

    assert record["atomic_archive_path"].endswith("compact-generation.json.gz")
    assert set(record["events"][0]["strategy_observations"]) == set(STRATEGIES)
    serialized = json.dumps(record)
    assert "asks_top" not in serialized
    assert "bids_top" not in serialized
    assert "best_ask" in serialized
    assert record["events"][0]["all_observations_retained"] is True


def test_official_token_settlement_closes_once_and_accounts_pnl() -> None:
    payload, state = BUILDER.build_payload(
        {"capture_generation_id": "g-open", "events": [event()]},
        {"rows": [timing()]}, {}, stake_usd=1.0, fee_rate=.05,
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    position = state["active_positions"]["WMKK|2026-08-03"]
    token = position["token_id"]
    expected = (
        float(position["shares"]) - float(position["stake_usd"])
        - float(position["entry_fee_usd"])
    )

    settled_event = event()
    settled_event["weather"]["official_final_c"] = 32.0
    settled_event["weather"]["official_history_finalized"] = True
    settled_payload, state = BUILDER.build_payload(
        {"capture_generation_id": "g-settle", "events": [settled_event]},
        {"rows": [timing()]}, state, stake_usd=1.0, fee_rate=.05,
        settlements={token: (1.0, "2026-08-04T00:00:00+00:00")},
    )

    assert settled_payload["portfolio_actions"][0]["action"] == "SETTLE_OFFICIAL"
    assert state["active_positions"] == {}
    closed = state["closed_positions"]["WMKK|2026-08-03"]
    assert closed["position_pnl_after_costs_usd"] == round(expected, 8)
    assert closed["official_weather_final_c"] == 32.0
    assert closed["official_weather_result_confirmed"] is True
    assert closed["official_market_settlement_pending"] is False
    assert state["realized_pnl_usd"] == round(expected, 10)
    assert settled_payload["summary"]["officially_settled_positions"] == 1
    assert settled_payload["summary"]["wins"] == 1


def test_exchange_settlement_does_not_promote_intraday_weather_final() -> None:
    _, state = BUILDER.build_payload(
        {"capture_generation_id": "g-open", "events": [event()]},
        {"rows": [timing()]}, {}, stake_usd=1.0, fee_rate=.05,
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    position = state["active_positions"]["WMKK|2026-08-03"]
    token = position["token_id"]
    provisional = event()
    provisional["weather"]["official_final_c"] = 32.0
    provisional["weather"]["official_history_finalized"] = False

    _, state = BUILDER.build_payload(
        {"capture_generation_id": "g-settle", "events": [provisional]},
        {"rows": [timing()]}, state, stake_usd=1.0, fee_rate=.05,
        settlements={token: (1.0, "2026-08-04T00:00:00+00:00")},
    )

    closed = state["closed_positions"]["WMKK|2026-08-03"]
    assert closed["official_weather_final_c"] is None
    assert closed["official_weather_result_confirmed"] is False


def test_build_payload_retains_final_weather_for_open_prior_day_position() -> None:
    _, state = BUILDER.build_payload(
        {"capture_generation_id": "g-open", "events": [event()]},
        {"rows": [timing()]}, {}, stake_usd=1.0, fee_rate=.05,
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    key = "WMKK|2026-08-03"
    assert key in state["active_positions"]

    payload, state = BUILDER.build_payload(
        {"capture_generation_id": "g-after-rollover", "events": []},
        {"rows": []}, state, stake_usd=1.0, fee_rate=.05,
        official_weather_closeouts={"passports": {
            key: {
                "status": "PROVEN", "source_finalized": True,
                "official_daily_max_c": 31.0,
                "station_day_collection_due_evidence": {
                    "status": "PROVEN", "collection_due": True,
                },
                "passport_sha256": "b" * 64,
            },
        }},
    )

    assert key in state["active_positions"]
    assert payload["active_position_official_weather"][key] == {
        "official_final_c": 31.0,
        "source_status": "PROVEN",
        "passport_sha256": "b" * 64,
        "official_market_settlement_pending": True,
    }
    active = state["active_positions"][key]
    assert active["official_weather_final_c"] == 31.0
    assert active["official_weather_result_confirmed"] is True
    assert active["official_weather_passport_sha256"] == "b" * 64
    assert active["official_market_settlement_pending"] is True
    row = BUILDER.build_health(payload, state)[
        "active_position_weather_alignment"
    ][0]
    assert row["status"] == "NO_EVIDENCE"
    assert row["official_final_c"] == 31.0


def test_closeout_board_requires_finalized_source_after_local_rollover() -> None:
    state = {
        "closed_positions": {
            "WMKK|2026-08-03": {
                "token_id": "yes-32", "official_result_confirmed": True,
                "final_value_per_share": 1.0,
                "position_pnl_after_costs_usd": 2.0,
                "official_weather_result_confirmed": False,
            }
        }
    }
    _, state = BUILDER.build_payload(
        {"capture_generation_id": "g-no-market", "events": []},
        {"rows": []}, state, stake_usd=1.0, fee_rate=.05,
        official_weather_closeouts={"passports": {
            "WMKK|2026-08-03": {
                "status": "PROVEN", "source_finalized": True,
                "official_daily_max_c": 32.0,
                "station_day_collection_due_evidence": {
                    "status": "PROVEN", "collection_due": False,
                },
                "passport_sha256": "premature",
            }
        }},
    )
    archived = state["quarantined_accounting_epochs"][0]["closed_positions"][
        "WMKK|2026-08-03"
    ]
    assert archived["official_weather_result_confirmed"] is False
    assert "official_weather_final_c" not in archived


def _set_generation(raw: dict, generation: str, captured_at: str | None = None) -> None:
    for quote_row in raw["ladder_roles"].values():
        quote_row["capture_generation_id"] = generation
        if captured_at and quote_row.get("present") is True:
            quote_row["captured_at_utc"] = captured_at
            quote_row["book_timestamp"] = captured_at


def _timing_contract() -> dict:
    return {
        **timing(),
        "timezone": "UTC",
        "expected_peak_local": {
            "p10": "14:05:00", "p50": "14:10:00", "p90": "14:15:00",
        },
    }


def test_capture_coverage_proves_four_books_before_p10_and_through_p90() -> None:
    state = {}
    for stamp, generation in (
        ("2026-08-03T14:00:00Z", "g-p10-1"),
        ("2026-08-03T14:10:00Z", "g-p10-2"),
        ("2026-08-03T14:15:00Z", "g-p10-3"),
    ):
        raw = event()
        _set_generation(raw, generation, stamp)
        payload, state = BUILDER.build_payload(
            {"captured_at_utc": stamp, "capture_generation_id": generation, "events": [raw]},
            {"rows": [_timing_contract()]}, state, stake_usd=1.0, fee_rate=.05,
            decision_at=datetime.fromisoformat(stamp.replace("Z", "+00:00")),
        )
    coverage = state["capture_coverage"]["WMKK|2026-08-03"]
    assert coverage["capture_before_p10"]["status"] == "PROVEN"
    assert coverage["p10_to_p90_continuity"]["status"] == "PROVEN"
    assert coverage["complete_four_book_capture_count"] == 3
    assert coverage["max_gap_seconds"] == 600.0
    assert coverage["max_complete_gap_p10_p90_seconds"] == 600.0
    assert payload["events"][0]["capture_coverage"] == coverage


def test_late_or_mixed_generation_capture_is_retained_as_no_evidence() -> None:
    raw = event()
    _set_generation(raw, "old-generation")
    payload, state = BUILDER.build_payload(
        {"captured_at_utc": "2026-08-03T14:10:00Z", "capture_generation_id": "new-generation", "events": [raw]},
        {"rows": [_timing_contract()]}, {}, stake_usd=1.0, fee_rate=.05,
        decision_at=datetime(2026, 8, 3, 14, 10, tzinfo=timezone.utc),
    )
    coverage = state["capture_coverage"]["WMKK|2026-08-03"]
    assert coverage["capture_before_p10"]["status"] == "NO_EVIDENCE"
    assert "atomic_generation_id" in coverage["latest_four_book_reason"]
    assert len(payload["events"]) == 1
    assert payload["events"][0]["all_observations_retained"] is True


def test_terminal_tail_without_plus_two_is_explicitly_complete_not_fabricated() -> None:
    raw = event()
    generation = "g-terminal-tail"
    _set_generation(raw, generation)
    raw["ladder_roles"]["higher_step_1_yes"]["bucket_label"] = "≥32"
    raw["ladder_roles"]["higher_step_2_yes"] = {
        "present": False, "status": "market_bucket_not_listed",
        "role": "higher_step_2_yes", "token_id": None,
    }
    payload, state = BUILDER.build_payload(
        {"captured_at_utc": "2026-08-03T14:00:00Z", "capture_generation_id": generation, "events": [raw]},
        {"rows": [_timing_contract()]}, {}, stake_usd=1.0, fee_rate=.05,
        decision_at=datetime(2026, 8, 3, 14, 0, tzinfo=timezone.utc),
    )
    coverage = state["capture_coverage"]["WMKK|2026-08-03"]
    assert coverage["latest_four_book_status"] == "complete"
    assert "explicit market_not_listed=higher_step_2_yes" in coverage["latest_four_book_reason"]
    assert raw["ladder_roles"]["higher_step_2_yes"]["token_id"] is None
    assert payload["events"][0]["all_observations_retained"] is True


def test_market_not_listed_is_allowed_only_for_terminal_plus_two() -> None:
    raw = event()
    generation = "g-bad-current"
    _set_generation(raw, generation, "2026-08-03T14:00:00Z")
    raw["ladder_roles"]["current_yes"] = {
        "present": False, "status": "market_bucket_not_listed",
        "role": "current_yes", "token_id": None,
    }
    complete, reason = BUILDER._complete_four_book_capture(raw, generation)
    assert complete is False
    assert "current_yes" in reason

    numeric_tail = event()
    _set_generation(numeric_tail, generation, "2026-08-03T14:00:00Z")
    numeric_tail["ladder_roles"]["higher_step_2_yes"] = {
        "present": False, "status": "market_bucket_not_listed",
        "role": "higher_step_2_yes", "token_id": None,
    }
    complete, reason = BUILDER._complete_four_book_capture(numeric_tail, generation)
    assert complete is False
    assert "higher_step_2_yes" in reason


def test_p10_requires_complete_weather_source_and_fresh_books() -> None:
    raw = event()
    generation = "g-source-missing"
    _set_generation(raw, generation, "2026-08-03T14:00:00Z")
    raw["source_status"] = "source_missing"
    _, state = BUILDER.build_payload(
        {"captured_at_utc": "2026-08-03T14:00:00Z", "capture_generation_id": generation, "events": [raw]},
        {"rows": [_timing_contract()]}, {}, stake_usd=1.0, fee_rate=.05,
        decision_at=datetime(2026, 8, 3, 14, 0, tzinfo=timezone.utc),
    )
    coverage = state["capture_coverage"]["WMKK|2026-08-03"]
    assert coverage["capture_before_p10"]["status"] == "NO_EVIDENCE"
    assert coverage["latest_unified_capture_status"] == "NO_EVIDENCE"

    stale = event()
    generation = "g-stale-books"
    _set_generation(stale, generation, "2026-08-03T13:50:00Z")
    _, state = BUILDER.build_payload(
        {"captured_at_utc": "2026-08-03T14:00:00Z", "capture_generation_id": generation, "events": [stale]},
        {"rows": [_timing_contract()]}, {}, stake_usd=1.0, fee_rate=.05,
        decision_at=datetime(2026, 8, 3, 14, 0, tzinfo=timezone.utc),
    )
    coverage = state["capture_coverage"]["WMKK|2026-08-03"]
    assert coverage["capture_before_p10"]["status"] == "NO_EVIDENCE"
    assert "stale_quote" in coverage["latest_unified_capture_reason"]


def test_us_position_passport_keeps_fahrenheit_and_hashes() -> None:
    raw = event()
    raw["icao"] = "KLGA"
    raw["market_unit"] = "F"
    raw["weather"]["market_station"] = "KLGA"
    raw["weather"]["settlement_station"] = "KLGA"
    payload, state = BUILDER.build_payload(
        {"capture_generation_id": "g-fahrenheit", "events": [raw]},
        {"rows": [{**timing(), "station": "KLGA"}]}, {},
        stake_usd=1.0, fee_rate=.05,
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    position = state["active_positions"]["KLGA|2026-08-03"]
    passport = position["entry_passport"]
    assert position["market_temperature_unit"] == "F"
    assert passport["version"] == BUILDER.POSITION_PASSPORT_VERSION
    assert passport["status"] == "PROVEN"
    assert position["event_slug"] == raw["event_slug"]
    assert position["icao"] == "KLGA"
    assert len(passport["passport_sha256"]) == 64
    assert len(passport["station_contract"]["contract_sha256"]) == 64
    health = BUILDER.build_health(payload, state)
    invariant = next(
        row for row in health["invariants"]
        if row["invariant"] == "versioned_station_market_position_passports"
    )
    assert invariant["status"] == "PROVEN"


def test_legacy_us_celsius_passport_is_replaced_from_atomic_event() -> None:
    raw = event()
    raw["icao"] = "KLAX"
    raw["market_unit"] = "F"
    raw["weather"]["market_station"] = "KLAX"
    raw["weather"]["settlement_station"] = "KLAX"
    state = {"active_positions": {
        "KLAX|2026-08-03": {
            "token_id": "legacy", "shares": 1.0,
            "market_temperature_unit": "C",
            "entry_passport": {"station_contract": {"market_temperature_unit": "C"}},
        }
    }}
    _, state = BUILDER.build_payload(
        {"capture_generation_id": "g-migrate-f", "events": [raw]},
        {"rows": [{**timing(), "station": "KLAX"}]}, state,
        stake_usd=1.0, fee_rate=.05,
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    position = state["active_positions"]["KLAX|2026-08-03"]
    assert position["market_temperature_unit"] == "F"
    assert position["entry_passport"]["version"] == BUILDER.POSITION_PASSPORT_VERSION
    assert position["entry_passport"]["provenance"] == "entry_atomic_event"
    archived = state["quarantined_accounting_epochs"][0]["active_positions"][
        "KLAX|2026-08-03"
    ]
    assert archived["market_temperature_unit"] == "F"
    assert archived["entry_passport"]["provenance"] == (
        "state_migration_from_current_atomic_event"
    )


def test_proven_entry_passport_is_immutable_across_later_cycles() -> None:
    raw = event()
    first, state = BUILDER.build_payload(
        {"capture_generation_id": "g-entry", "events": [raw]},
        {"rows": [timing()]}, {}, stake_usd=1.0, fee_rate=.05,
        transition_exit_policy=PROVEN_TRANSITION_EXIT_POLICY,
    )
    position = state["active_positions"]["WMKK|2026-08-03"]
    original_hash = position["entry_passport"]["passport_sha256"]
    original_capture = position["entry_passport"]["captured_at_utc"]

    later = event()
    _set_generation(later, "g-later", "2026-08-03T14:04:00Z")
    _, state = BUILDER.build_payload(
        {"captured_at_utc": "2026-08-03T14:04:00Z", "capture_generation_id": "g-later", "events": [later]},
        {"rows": [timing()]}, state, stake_usd=1.0, fee_rate=.05,
    )
    position = state["active_positions"]["WMKK|2026-08-03"]
    assert position["entry_passport"]["passport_sha256"] == original_hash
    assert position["entry_passport"]["captured_at_utc"] == original_capture


def test_missing_current_market_recovers_passport_from_entry_atomic_archive(tmp_path: Path) -> None:
    generation = "g-archived-entry"
    archive = tmp_path / "archive"
    archive.mkdir()
    raw = event()
    raw["icao"] = "NZWN"
    raw["market_unit"] = "C"
    raw["weather"]["market_station"] = "NZWN"
    raw["weather"]["settlement_station"] = "NZWN"
    (archive / f"{generation}.json").write_text(json.dumps({
        "captured_at_utc": "2026-08-03T14:00:00Z",
        "capture_generation_id": generation,
        "events": [raw],
    }))
    state = {"active_positions": {
        "NZWN|2026-08-03": {
            "token_id": "old", "shares": 2.0,
            "capture_generation_id": generation,
        }
    }}
    history = BUILDER.load_archived_position_events(state, archive)
    assert set(history) == {"NZWN|2026-08-03"}
    payload, state = BUILDER.build_payload(
        {"capture_generation_id": "g-current-empty", "events": []},
        {"rows": []}, state, stake_usd=1.0, fee_rate=.05,
        passport_event_history=history,
    )
    assert state["active_positions"] == {}
    position = state["quarantined_accounting_epochs"][0]["active_positions"][
        "NZWN|2026-08-03"
    ]
    assert position["market_temperature_unit"] == "C"
    assert position["entry_passport"]["status"] == "PROVEN"
    assert position["entry_passport"]["capture_generation_id"] == generation
    assert position["entry_passport"]["provenance"] == "state_migration_from_entry_atomic_archive"
    assert payload["summary"]["position_passports_no_evidence"] == 0


def test_missing_current_market_recovers_from_compressed_atomic_archive(tmp_path: Path) -> None:
    generation = "g-compressed-entry"
    archive = tmp_path / "archive"
    archive.mkdir()
    raw = event()
    raw["icao"] = "NZWN"
    raw["market_unit"] = "C"
    raw["weather"]["market_station"] = "NZWN"
    raw["weather"]["settlement_station"] = "NZWN"
    with gzip.open(archive / f"{generation}.json.gz", "wt", encoding="utf-8") as stream:
        json.dump({
            "captured_at_utc": "2026-08-03T14:00:00Z",
            "capture_generation_id": generation,
            "events": [raw],
        }, stream)
    state = {"active_positions": {
        "NZWN|2026-08-03": {
            "token_id": "old", "shares": 2.0,
            "capture_generation_id": generation,
        }
    }}
    history = BUILDER.load_archived_position_events(state, archive)
    assert set(history) == {"NZWN|2026-08-03"}
    assert history["NZWN|2026-08-03"]["capture_generation_id"] == generation


def test_official_weather_board_can_enrich_closed_position_after_market_disappears() -> None:
    state = {
        "closed_positions": {
            "WMKK|2026-08-03": {
                "token_id": "yes-32", "official_result_confirmed": True,
                "final_value_per_share": 1.0, "position_pnl_after_costs_usd": 2.0,
                "official_weather_result_confirmed": False,
            }
        }
    }
    payload, state = BUILDER.build_payload(
        {"capture_generation_id": "g-no-market", "events": []},
        {"rows": []}, state, stake_usd=1.0, fee_rate=.05,
        official_weather_closeouts={"passports": {
                "WMKK|2026-08-03": {
                    "status": "PROVEN", "official_daily_max_c": 32.0,
                    "source_finalized": True,
                    "station_day_collection_due_evidence": {
                        "status": "PROVEN", "collection_due": True,
                    },
                    "passport_sha256": "abc",
                }
        }},
    )
    assert state["closed_positions"] == {}
    closed = state["quarantined_accounting_epochs"][0]["closed_positions"][
        "WMKK|2026-08-03"
    ]
    assert closed["official_weather_final_c"] == 32.0
    assert closed["official_weather_result_confirmed"] is True
    assert payload["official_weather_updates"] == ["WMKK|2026-08-03"]


def test_legacy_money_epoch_is_quarantined_once_and_current_pnl_restarts() -> None:
    state = {
        "initial_cash_usd": 100.0,
        "cash_usd": 39.5,
        "realized_pnl_usd": -45.7,
        "active_positions": {
            "OPKC|2026-08-05": {
                "token_id": "legacy-active",
                "shares": 10.0,
                "entry_monetary_shadow_contract": {
                    "status": "OBSERVATION_ONLY",
                    "reasons": ["before_expected_peak_window"],
                },
            }
        },
        "closed_positions": {
            "WMKK|2026-08-03": {
                "token_id": "legacy-closed",
                "position_pnl_after_costs_usd": -4.2,
            }
        },
    }
    payload, state = BUILDER.build_payload(
        {"capture_generation_id": "g-quarantine", "events": []},
        {"rows": []}, state, stake_usd=1.0, fee_rate=.05,
    )

    assert state["active_positions"] == {}
    assert state["closed_positions"] == {}
    assert state["cash_usd"] == 100.0
    assert state["realized_pnl_usd"] == 0.0
    assert len(state["quarantined_accounting_epochs"]) == 1
    epoch = state["quarantined_accounting_epochs"][0]
    assert epoch["cash_usd"] == 39.5
    assert epoch["realized_pnl_usd"] == -45.7
    assert set(epoch["active_positions"]) == {"OPKC|2026-08-05"}
    assert set(epoch["closed_positions"]) == {"WMKK|2026-08-03"}
    assert payload["summary"]["quarantined_legacy_realized_pnl_usd"] == -45.7
    assert payload["accounting_quarantine"]["quarantined"] is True

    second, state = BUILDER.build_payload(
        {"capture_generation_id": "g-quarantine-2", "events": []},
        {"rows": []}, state, stake_usd=1.0, fee_rate=.05,
    )
    assert len(state["quarantined_accounting_epochs"]) == 1
    assert second["accounting_quarantine"]["quarantined"] is False
    health = BUILDER.build_health(second, state)
    invariant = next(
        row for row in health["invariants"]
        if row["invariant"] == "legacy_accounting_isolated"
    )
    assert invariant["status"] == "PROVEN"


def test_quarantined_active_position_still_receives_official_settlement() -> None:
    state = {
        "initial_cash_usd": 100.0,
        "cash_usd": 99.0,
        "realized_pnl_usd": 0.0,
        "active_positions": {
            "ZGGG|2026-08-06": {
                "token_id": "legacy-zggg-no-37",
                "shares": 20.0,
                "stake_usd": 0.04,
                "entry_fee_usd": 0.002,
                "prior_realized_pnl_usd": 0.0,
                "entry_monetary_shadow_contract": {
                    "status": "ELIGIBLE",
                    "contract_version": "airport_transition_money_contract_v5",
                },
            }
        },
        "closed_positions": {},
    }
    _, state = BUILDER.build_payload(
        {"capture_generation_id": "g-v6-start", "events": []},
        {"rows": []}, state, stake_usd=1.0, fee_rate=.05,
    )

    assert state["active_positions"] == {}
    assert "ZGGG|2026-08-06" in state[
        "quarantined_accounting_epochs"
    ][0]["active_positions"]

    payload, state = BUILDER.build_payload(
        {"capture_generation_id": "g-v6-settle", "events": []},
        {"rows": []}, state, stake_usd=1.0, fee_rate=.05,
        settlements={
            "legacy-zggg-no-37": (0.0, "2026-08-06T16:57:11+00:00")
        },
    )

    epoch = state["quarantined_accounting_epochs"][0]
    assert epoch["active_positions"] == {}
    closed = epoch["closed_positions"]["ZGGG|2026-08-06"]
    assert closed["status"] == "officially_settled"
    assert closed["position_pnl_after_costs_usd"] == -0.042
    assert closed["accounting_scope"] == "quarantined_research_epoch"
    assert state["realized_pnl_usd"] == 0.0
    assert payload["summary"]["quarantined_positions_settled_this_cycle"] == 1
