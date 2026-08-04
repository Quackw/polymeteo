from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

from core.airport_degree_transition_shadow_v1 import (
    STRATEGIES,
    build_airport_transition_event,
)


ROOT = Path(__file__).resolve().parents[1]
BUILDER_PATH = ROOT / "work/build_airport_degree_transition_shadow_v1.py"
REPLAY_PATH = ROOT / "work/replay_airport_degree_transition_shadow_v1.py"
SPEC = importlib.util.spec_from_file_location("airport_transition_builder", BUILDER_PATH)
assert SPEC and SPEC.loader
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)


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
        "event_slug": "kuala-lumpur-aug-3",
        "source_status": "complete",
        "weather": {"current_temp_c": 31.0, "running_daily_max_c": 31.0, "official_final_c": None},
        "model": {"calibration_sample_size": 20},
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


def test_joint_surface_six_observers_and_one_monetary_selection() -> None:
    result = build_airport_transition_event(event(), peak_timing=timing())

    assert set(result["strategy_observations"]) == set(STRATEGIES)
    assert abs(result["joint_probability_surface"]["total_probability_mass"] - 1.0) < 1e-9
    assert result["joint_probability_surface"]["mutually_exclusive"] is True
    assert result["strategy_observations"]["PRE_HIT_NEXT_YES"]["status"] == "OBSERVED"
    assert result["single_monetary_shadow_selection"]["role"] == "higher_step_1_yes"
    assert result["paper_only"] is True
    assert result["safety"]["orders_sent"] is False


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


def test_post_peak_upper_no_uses_real_plus_one_no_book() -> None:
    result = build_airport_transition_event(
        event(), peak_timing=timing(phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED")
    )
    observer = result["strategy_observations"]["POST_PEAK_UPPER_NO"]

    assert observer["status"] == "OBSERVED"
    assert observer["candidate"]["role"] == "higher_step_1_no"
    assert observer["candidate"]["token_id"] == "no-32"


def test_reheat_and_pre_hit_can_overlap_without_duplicate_money() -> None:
    result = build_airport_transition_event(
        event(),
        peak_timing=timing(uncertainty=["post_rain_reheating_possible"]),
    )

    assert result["strategy_observations"]["PRE_HIT_NEXT_YES"]["status"] == "OBSERVED"
    assert result["strategy_observations"]["REHEAT_REVERSAL_YES"]["status"] == "OBSERVED"
    assert result["single_monetary_shadow_selection"] is not None
    assert result["selection_formula"].startswith("six_observers_one_")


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
    ], cwd="/tmp", check=True, capture_output=True, text=True)

    payload = json.loads(output_path.read_text())
    health = json.loads(health_path.read_text())
    state = json.loads(state_path.read_text())
    assert payload["summary"]["active_positions"] == 1
    assert len(payload["strategy_ledgers"]) == 6
    assert health["overall_status"] == "NO_EVIDENCE"
    assert all(row["status"] != "BROKEN" for row in health["invariants"])
    assert len(state["active_positions"]) == 1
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
    built = build_airport_transition_event(raw, peak_timing=timing())
    state = {
        "cash_usd": 99.0,
        "active_positions": {
            "WMKK|2026-08-03": {
                "token_id": "yes-31", "strategy": "CONFIRMED_FACT_LAG_YES",
                "role": "current_yes", "bucket_label": "31", "side": "YES",
                "shares": 2.0, "stake_usd": .9, "entry_fee_usd": 0.0,
            }
        },
    }

    actions = BUILDER.apply_combined_portfolio([built], [raw], state, fee_rate=.05)

    assert actions[0]["action"] == "REPLACE"
    assert actions[0]["sold_token_id"] == "yes-31"
    assert actions[0]["bought_token_id"] == "yes-32"
    assert state["active_positions"]["WMKK|2026-08-03"]["replaced_token_id"] == "yes-31"


def test_combined_portfolio_does_not_replace_when_old_bid_is_missing() -> None:
    raw = event()
    old = raw["ladder_roles"]["current_yes"]
    old["best_bid"] = None
    old["bids_top"] = []
    old["bid_depth_usd"] = 0.0
    built = build_airport_transition_event(raw, peak_timing=timing())
    state = {
        "cash_usd": 99.0,
        "active_positions": {
            "WMKK|2026-08-03": {
                "token_id": "yes-31", "strategy": "CONFIRMED_FACT_LAG_YES",
                "role": "current_yes", "bucket_label": "31", "side": "YES",
                "shares": 2.0, "stake_usd": .9, "entry_fee_usd": 0.0,
            }
        },
    }

    actions = BUILDER.apply_combined_portfolio([built], [raw], state, fee_rate=.05)

    assert actions[0] == {
        "exposure_key": "WMKK|2026-08-03",
        "action": "REPLACEMENT_NO_EVIDENCE",
        "reason": "missing_or_insufficient_exit_bid",
    }
    assert state["active_positions"]["WMKK|2026-08-03"]["token_id"] == "yes-31"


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
