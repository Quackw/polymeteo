from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from work import build_fast_causal_heating_forward_v1 as mod


ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 18, 8, 0, tzinfo=timezone.utc)


def contract():
    return mod.load_contract(ROOT / "config/fast_causal_heating_forward_v1.json")


def receipt(role: str, *, at: datetime, ask: float, new_max: int = 28) -> dict:
    delta = {"current_yes": 0, "higher_step_1_yes": 1}[role]
    bucket = new_max + delta
    return {
        "observation_id": f"obs-{role}-{at.timestamp()}",
        "request_id": f"req-{at.timestamp()}",
        "role": role,
        "side": "YES",
        "station": "TEST",
        "local_date": "2026-08-18",
        "event_slug": "event",
        "new_max_native": new_max,
        "bucket_market_unit": bucket,
        "market_unit": "C",
        "bucket_interval_c": {"low": bucket - 0.5, "high": bucket + 0.5},
        "bucket_label": str(bucket),
        "token_id": f"yes{bucket}",
        "book_hash": f"book-{role}",
        "trigger_observed_at_utc": at.isoformat(),
        "quote_captured_at_utc": (at + timedelta(seconds=5)).isoformat(),
        "entry_status": "OBSERVATION_ONLY",
        "entry_reasons": ["order_minimum_not_met"],
        "entry_best_ask": ask,
        "entry_best_bid": max(0.001, ask - 0.03),
        "entry_asks_top": [{"price": ask, "size": 100}],
        "entry_bids_top": [{"price": max(0.001, ask - 0.03), "size": 100}],
        "order_min_size": 5.0,
    }


def group(*, at=None, next_ask=0.10, new_max=28):
    at = at or T0 + timedelta(minutes=1)
    return [
        receipt("current_yes", at=at, ask=0.55, new_max=new_max),
        receipt("higher_step_1_yes", at=at, ask=next_ask, new_max=new_max),
    ]


def assessment(at: datetime, *, low=1.0, median=2.0, verdict="HEATING_CONTINUES"):
    return {
        "observation_id": f"heat-{at.timestamp()}",
        "station": "TEST",
        "local_date": "2026-08-18",
        "station_observed_at_utc": at.isoformat(),
        "verdict": verdict,
        "climatological_phase": "BEFORE_P10",
        "causal_clock": {"status": "PROVEN", "reasons": []},
        "remaining_gain": {
            "status": "PROVEN",
            "source_observed_at_utc": at.isoformat(),
            "low_c": low,
            "median_c": median,
            "high_c": 3.0,
        },
    }


def test_same_epoch_heating_and_adjacent_reachability_freeze_entry():
    cfg, sha = contract()
    at = T0 + timedelta(minutes=1)
    state = mod.initialize_state(sha, set(), reference=T0)
    rows = group(at=at, next_ask=0.30)
    state, latest, events = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in rows}},
        {"latest_assessments": {"TEST|2026-08-18": assessment(at)}},
        {"events": []}, state, cfg, sha, reference=at + timedelta(minutes=1),
    )
    opportunity = state["opportunities"]["TEST|2026-08-18"]
    assert opportunity["target_bucket_market_unit"] == 29
    assert opportunity["bucket_reachability"]["status"] == "NEXT_REACHABLE"
    assert opportunity["execution_policies"][mod.POLICY]["fill_mode"] == "EXACT_EXCHANGE_MINIMUM"
    assert opportunity["execution_policies"][mod.POLICY]["entered_at_utc"] == (at + timedelta(seconds=5)).isoformat()
    assert latest["economic_opportunities"] == 1
    assert events[0]["event"] == "fast_causal_heating_entry_frozen"
    assert events[0]["at_utc"] == (at + timedelta(seconds=5)).isoformat()


def test_mixed_station_epoch_is_rejected_not_refreshed_by_wrapper():
    cfg, sha = contract()
    at = T0 + timedelta(minutes=1)
    state = mod.initialize_state(sha, set(), reference=T0)
    rows = group(at=at)
    state, _, _ = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in rows}},
        {"latest_assessments": {"TEST|2026-08-18": assessment(at - timedelta(minutes=20))}},
        {"events": []}, state, cfg, sha, reference=at + timedelta(minutes=1),
    )
    assert not state["opportunities"]
    assert state["last_diagnostics"]["rejection_counts"]["fast_heating_station_epoch_mismatch"] == 1


def test_median_only_reachability_and_one_sided_book_fail_closed():
    cfg, _ = contract()
    at = T0 + timedelta(minutes=1)
    rows = group(at=at)
    candidate, reason = mod.candidate_from_group(rows, assessment(at, low=0.2, median=2.0), cfg, T0)
    assert candidate is None and reason == "bucket_next_reachable_median_only"
    rows = group(at=at)
    rows[1]["entry_bids_top"] = []
    candidate, reason = mod.candidate_from_group(rows, assessment(at), cfg, T0)
    assert candidate is None and reason == "two_sided_causal_book_missing"


def test_initialization_baselines_history_and_integrity_fails_closed():
    cfg, sha = contract()
    baseline = {"old-a", "old-b"}
    state = mod.initialize_state(sha, baseline, reference=T0)
    assert set(state["processed_observation_ids"]) == baseline
    broken = deepcopy(state)
    broken["activation_boundary_utc"] = (T0 - timedelta(days=1)).isoformat()
    with pytest.raises(ValueError, match="integrity"):
        mod.validate_state(broken, sha)


def test_reached_second_pass_uses_execution_fee_and_activates_tp_lanes():
    cfg, sha = contract()
    first_at = T0 + timedelta(minutes=1)
    state = mod.initialize_state(sha, set(), reference=T0)
    first_rows = group(at=first_at, next_ask=.20)
    state, _, _ = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in first_rows}},
        {"latest_assessments": {"TEST|2026-08-18": assessment(first_at)}},
        {"events": []}, state, cfg, sha, reference=first_at + timedelta(minutes=1),
    )
    reached_at = T0 + timedelta(minutes=3)
    reached_rows = group(at=reached_at, new_max=29)
    observations = {
        **{row["observation_id"]: row for row in first_rows},
        **{row["observation_id"]: row for row in reached_rows},
    }
    quote = {
        "side": "YES", "token_id": "yes29",
        "captured_at_utc": (reached_at + timedelta(seconds=10)).isoformat(),
        "best_bid": .30, "bids_top": [{"price": .30, "size": 100}],
        "best_ask": .31, "asks_top": [{"price": .31, "size": 100}],
        "book_hash": "reached-book",
    }
    state, latest, events = mod.process_cycle(
        {"observations_by_id": observations},
        {"latest_assessments": {"TEST|2026-08-18": assessment(reached_at)}},
        {"events": [{"market_ladder": [quote]}]}, state, cfg, sha,
        reference=reached_at + timedelta(minutes=1),
    )
    policy = state["opportunities"]["TEST|2026-08-18"]["execution_policies"][mod.POLICY]
    assert policy["latest_executable_mark"]["exit_fee_usd"] == pytest.approx(
        mod.execution.fee(policy["shares"], .30, cfg["execution"]["fee_rate"])
    )
    assert policy["exit_lanes"]["TP25"]["status"] == "CLOSED_TP_DEPTH_PROVEN"
    assert latest["realized_paper_tp"]["TP25"]["closed"] == 1
    assert any(event["event"] == "fast_causal_heating_target_reached" for event in events)
    assert any(event["event"] == "tp25_closed" for event in events)


def test_exact_token_official_close_is_separate_from_tp_and_open_mark():
    cfg, sha = contract()
    at = T0 + timedelta(minutes=1)
    state = mod.initialize_state(sha, set(), reference=T0)
    rows = group(at=at)
    closed_at = at + timedelta(hours=2)
    state, latest, events = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in rows}},
        {"latest_assessments": {"TEST|2026-08-18": assessment(at)}},
        {"events": []}, state, cfg, sha,
        reference=closed_at + timedelta(minutes=1),
        token_settlements={"yes29": (1.0, closed_at.isoformat())},
    )
    lane = state["opportunities"]["TEST|2026-08-18"]["execution_policies"][mod.POLICY]["exit_lanes"]["HOLD_OFFICIAL"]
    assert lane["settlement_identity"] == "EXACT_TARGET_TOKEN"
    assert latest["official_settlement"]["closed"] == 1
    assert latest["realized_paper_tp"]["TP25"]["closed"] == 0
    assert latest["open_mark"]["positions"] == 0
    assert any(event["event"] == "fast_causal_heating_official_hold_closed" for event in events)
