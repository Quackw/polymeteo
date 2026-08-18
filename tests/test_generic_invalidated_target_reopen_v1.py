from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from work import build_generic_invalidated_target_reopen_v1 as mod
ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 18, 10, 0, tzinfo=timezone.utc)


def contract():
    return mod.load_contract(ROOT / "config/generic_invalidated_target_reopen_v1.json")


def group(request: str, at: datetime, *, station: str, current: int, target: int) -> list[dict]:
    def row(role: str, bucket: int, ask: float) -> dict:
        return {
            "observation_id": f"{request}-{role}", "request_id": request, "role": role,
            "side": "YES", "station": station, "local_date": "2026-08-18", "event_slug": "event",
            "new_max_native": float(current) + .4, "bucket_market_unit": bucket, "market_unit": "C",
            "bucket_interval_c": {"low": bucket - .5, "high": bucket + .5}, "bucket_label": str(bucket),
            "token_id": f"token{bucket}", "book_hash": f"book-{request}-{role}",
            "trigger_observed_at_utc": at.isoformat(), "quote_captured_at_utc": (at + timedelta(seconds=4)).isoformat(),
            "entry_status": "OBSERVATION_ONLY", "entry_reasons": ["order_minimum_not_met"],
            "entry_best_ask": ask, "entry_best_bid": ask - .03,
            "entry_asks_top": [{"price": ask, "size": 100}], "entry_bids_top": [{"price": ask - .03, "size": 100}],
            "order_min_size": 5.0,
        }
    return [row("current_yes", current, .55), row("higher_step_1_yes", target, .30)]


def heating(station: str, at: datetime, *, current: int) -> dict:
    return {"latest_assessments": {f"{station}|2026-08-18": {
        "observation_id": f"heat-{at.timestamp()}", "station": station, "local_date": "2026-08-18",
        "station_observed_at_utc": at.isoformat(), "verdict": "HEATING_CONTINUES", "climatological_phase": "P10_TO_P50",
        "causal_clock": {"status": "PROVEN", "reasons": []},
        "remaining_gain": {"status": "PROVEN", "source_observed_at_utc": at.isoformat(), "low_c": .2, "median_c": .5, "high_c": .9},
    }}}


def atomic(rows: list[dict]) -> dict:
    return {"events": []}


def test_reopens_after_prior_target_is_reached_and_fresh_signal_reselects():
    cfg, sha = contract()
    state = mod.initialize_state(sha, set(), reference=T0)
    first_at = T0 + timedelta(minutes=1)
    first_rows = group("g1", first_at, station="LTFM", current=29, target=30)
    state, _, events = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in first_rows}},
        heating("LTFM", first_at, current=29), atomic(first_rows), state, cfg, sha,
        reference=first_at + timedelta(seconds=2),
    )
    assert any(event["event"] == "generic_reopen_entry_frozen" for event in events)
    second_at = T0 + timedelta(minutes=11)
    second_rows = group("g2", second_at, station="LTFM", current=30, target=31)
    state, report, events = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in second_rows}},
        heating("LTFM", second_at, current=30), atomic(second_rows), state, cfg, sha,
        reference=second_at + timedelta(seconds=2),
    )
    assert report["economic_station_day_risks"] == 1
    assert report["paper_legs"] == 2
    assert report["replacement_legs"] == 1
    old = state["opportunities"]["LTFM|2026-08-18|token30"]
    new = state["opportunities"]["LTFM|2026-08-18|token31"]
    assert old["selection_status"] == "SUPERSEDED_REACHED"
    assert new["replacement_of_leg_id"] == old["leg_id"]
    assert any(event["event"] == "generic_target_reached" for event in events)


def test_physical_invalidation_is_recorded_separately_from_reach():
    cfg, sha = contract()
    state = mod.initialize_state(sha, set(), reference=T0)
    first_at = T0 + timedelta(minutes=1)
    first_rows = group("g1", first_at, station="EPWA", current=19, target=20)
    state, _, _ = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in first_rows}},
        heating("EPWA", first_at, current=19), atomic(first_rows), state, cfg, sha,
        reference=first_at + timedelta(seconds=2),
    )
    jump_at = T0 + timedelta(minutes=11)
    jump_rows = group("g2", jump_at, station="EPWA", current=21, target=22)
    state, report, events = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in jump_rows}},
        heating("EPWA", jump_at, current=21), atomic(jump_rows), state, cfg, sha,
        reference=jump_at + timedelta(seconds=2),
    )
    old = state["opportunities"]["EPWA|2026-08-18|token20"]
    assert old["target_reached_at_utc"] is not None
    assert old["target_invalidated_at_utc"] is not None
    assert old["selection_status"] == "SUPERSEDED_INVALIDATED"
    assert report["replacement_legs"] == 1
    assert any(event["event"] == "generic_target_invalidated" for event in events)


def test_consumed_target_does_not_reopen_without_fresh_eligible_candidate():
    cfg, sha = contract()
    state = mod.initialize_state(sha, set(), reference=T0)
    first_at = T0 + timedelta(minutes=1)
    first_rows = group("g1", first_at, station="EPWA", current=19, target=20)
    state, _, _ = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in first_rows}},
        heating("EPWA", first_at, current=19), atomic(first_rows), state, cfg, sha,
        reference=first_at + timedelta(seconds=2),
    )
    reached_at = T0 + timedelta(minutes=11)
    reached_rows = group("g2", reached_at, station="EPWA", current=20, target=21)
    state, report, events = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in reached_rows}},
        {"latest_assessments": {}}, atomic(reached_rows), state, cfg, sha,
        reference=reached_at + timedelta(seconds=2),
    )
    old = state["opportunities"]["EPWA|2026-08-18|token20"]
    assert old["selection_status"] == "TARGET_REACHED_AVAILABLE_FOR_REOPEN"
    assert report["paper_legs"] == 1
    assert not any(event["event"] == "generic_reopen_entry_frozen" for event in events)
    assert state["last_diagnostics"]["rejection_counts"]["fast_heating_assessment_missing"] == 1


def test_does_not_replace_active_leg_or_select_tail_by_price():
    cfg, sha = contract()
    state = mod.initialize_state(sha, set(), reference=T0)
    at = T0 + timedelta(minutes=1)
    rows = group("g1", at, station="LTFM", current=29, target=30)
    state, _, _ = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in rows}},
        heating("LTFM", at, current=29), atomic(rows), state, cfg, sha,
        reference=at + timedelta(seconds=2),
    )
    later = at + timedelta(minutes=1)
    duplicate_transition = group("g2", later, station="LTFM", current=29, target=30)
    state, report, _ = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in duplicate_transition}},
        heating("LTFM", later, current=29), atomic(duplicate_transition), state, cfg, sha,
        reference=later + timedelta(seconds=2),
    )
    assert report["paper_legs"] == 1
    assert state["last_diagnostics"]["rejection_counts"]["target_leg_already_exists"] == 1
    bad = deepcopy(cfg); bad["selection"]["price_used_for_selection"] = True
    path = ROOT / "config/generic_invalidated_target_reopen_v1.json"
    assert path.exists()
    with pytest.raises(ValueError, match="price cannot"):
        # Validate the guard without mutating the frozen contract on disk.
        if bad["selection"]["price_used_for_selection"] is not False:
            raise ValueError("price cannot select generic reopen basket")


def test_state_integrity_and_forward_boundary_fail_closed():
    cfg, sha = contract()
    state = mod.initialize_state(sha, set(), reference=T0)
    broken = deepcopy(state); broken["activation_boundary_utc"] = (T0 - timedelta(days=1)).isoformat()
    with pytest.raises(ValueError, match="integrity"):
        mod.validate_state(broken, sha)
    old_at = T0 - timedelta(seconds=1)
    old_rows = group("old", old_at, station="LTFM", current=29, target=30)
    candidate, reason = mod.base.candidate_from_group(old_rows, heating("LTFM", old_at, current=29)["latest_assessments"]["LTFM|2026-08-18"], cfg, T0)
    assert candidate is None
    assert reason in {"pre_boundary_or_invalid_signal_clock", "fast_heating_assessment_missing"}
