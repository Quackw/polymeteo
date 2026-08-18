from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from work import build_early_double_boundary_heat_shadow_v1 as mod

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 18, 12, 0, tzinfo=timezone.utc)


def contract():
    return mod.load_contract(ROOT / "config/early_double_boundary_heat_shadow_v1.json")


def receipt(role: str, *, at: datetime, ask: float, maximum: float = 31.4) -> dict:
    intervals = {
        "current_yes": {"low": 30.5, "high": 31.5},
        "higher_step_1_yes": {"low": 31.5, "high": 32.5},
        "higher_step_2_yes": {"low": 32.5, "high": 33.5},
    }
    bucket = {"current_yes": 31, "higher_step_1_yes": 32, "higher_step_2_yes": 33}[role]
    return {
        "observation_id": f"obs-{role}-{at.timestamp()}", "request_id": f"req-{at.timestamp()}",
        "role": role, "side": "YES", "station": "TEST", "local_date": "2026-08-18",
        "event_slug": "event", "new_max_native": maximum, "bucket_market_unit": bucket,
        "market_unit": "C", "bucket_interval_c": intervals[role], "bucket_label": str(bucket),
        "token_id": f"yes{bucket}", "book_hash": f"book-{role}",
        "trigger_observed_at_utc": at.isoformat(),
        "quote_captured_at_utc": (at + timedelta(seconds=4)).isoformat(),
        "entry_status": "OBSERVATION_ONLY", "entry_reasons": ["order_minimum_not_met"],
        "entry_best_ask": ask, "entry_best_bid": max(.001, ask - .03),
        "entry_asks_top": [{"price": ask, "size": 100}],
        "entry_bids_top": [{"price": max(.001, ask - .03), "size": 100}],
        "order_min_size": 5.0,
    }


def rows(*, at: datetime, ask: float = .30, maximum: float = 31.4):
    return [
        receipt("current_yes", at=at, ask=.55, maximum=maximum),
        receipt("higher_step_1_yes", at=at, ask=.30, maximum=maximum),
        receipt("higher_step_2_yes", at=at, ask=ask, maximum=maximum),
    ]


def assessment(at: datetime, *, low: float = 1.15, median: float = 1.4, high: float = 1.8):
    return {
        "observation_id": f"heat-{at.timestamp()}", "station": "TEST", "local_date": "2026-08-18",
        "station_observed_at_utc": at.isoformat(), "verdict": "HEATING_CONTINUES",
        "climatological_phase": "P10_TO_P50", "causal_clock": {"status": "PROVEN", "reasons": []},
        "remaining_gain": {"status": "PROVEN", "source_observed_at_utc": at.isoformat(), "low_c": low, "median_c": median, "high_c": high},
    }


def test_double_boundary_crossing_selects_plus_two_then_sizes_minimum():
    cfg, sha = contract(); at = T0 + timedelta(minutes=1)
    state = mod.initialize_state(sha, set(), reference=T0)
    batch = rows(at=at)
    state, latest, events = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in batch}},
        {"latest_assessments": {"TEST|2026-08-18": assessment(at)}}, {"events": []},
        state, cfg, sha, reference=at + timedelta(minutes=1),
    )
    opportunity = state["opportunities"]["TEST|2026-08-18"]
    assert opportunity["target_bucket_market_unit"] == 33
    assert opportunity["selected_role"] == "higher_step_2_yes"
    assert opportunity["crossing_assessment"]["double_boundary_distance_c"] == 1.1
    assert opportunity["crossing_assessment"]["price_used_for_selection"] is False
    assert opportunity["execution_policies"][mod.POLICY]["fill_mode"] == "EXACT_EXCHANGE_MINIMUM"
    assert latest["economic_opportunities"] == 1
    assert events[0]["event"] == "double_boundary_entry_frozen"


def test_median_only_double_crossing_is_watch_not_trade():
    cfg, sha = contract(); at = T0 + timedelta(minutes=1)
    state = mod.initialize_state(sha, set(), reference=T0)
    batch = rows(at=at, maximum=31.0)
    state, _, _ = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in batch}},
        {"latest_assessments": {"TEST|2026-08-18": assessment(at, low=.2, median=1.6, high=2.0)}},
        {"events": []}, state, cfg, sha, reference=at + timedelta(minutes=1),
    )
    assert not state["opportunities"]
    assert state["last_diagnostics"]["rejection_counts"]["crossing_double_boundary_watch"] == 1


def test_price_cannot_create_entry_when_weather_crossing_fails():
    cfg, sha = contract(); at = T0 + timedelta(minutes=1)
    state = mod.initialize_state(sha, set(), reference=T0)
    batch = rows(at=at, ask=.01, maximum=31.0)
    state, _, _ = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in batch}},
        {"latest_assessments": {"TEST|2026-08-18": assessment(at, low=.1, median=.2, high=.3)}},
        {"events": []}, state, cfg, sha, reference=at + timedelta(minutes=1),
    )
    assert not state["opportunities"]
    assert state["last_diagnostics"]["rejection_counts"]["crossing_double_boundary_not_proven"] == 1


def test_state_integrity_and_forward_boundary_fail_closed():
    _, sha = contract()
    state = mod.initialize_state(sha, {"old"}, reference=T0)
    assert state["baseline_observation_ids"] == ["old"]
    broken = deepcopy(state); broken["activation_boundary_utc"] = (T0 - timedelta(days=1)).isoformat()
    with pytest.raises(ValueError, match="integrity"):
        mod.validate_state(broken, sha)


def test_official_close_is_separate_from_paper_tp_and_open_mark():
    cfg, sha = contract(); at = T0 + timedelta(minutes=1)
    state = mod.initialize_state(sha, set(), reference=T0); batch = rows(at=at)
    closed = at + timedelta(hours=2)
    state, latest, events = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in batch}},
        {"latest_assessments": {"TEST|2026-08-18": assessment(at)}}, {"events": []},
        state, cfg, sha, reference=closed + timedelta(minutes=1),
        token_settlements={"yes33": (1.0, closed.isoformat())},
    )
    assert latest["official_settlement"]["closed"] == 1
    assert latest["realized_paper_tp"]["TP25"]["closed"] == 0
    assert latest["open_mark"]["positions"] == 0
    assert any(event["event"] == "double_boundary_official_hold_closed" for event in events)


def test_non_contiguous_ladder_fails_closed():
    cfg, sha = contract(); at = T0 + timedelta(minutes=1)
    state = mod.initialize_state(sha, set(), reference=T0); batch = rows(at=at)
    batch[-1]["bucket_interval_c"] = {"low": 33.5, "high": 34.5}
    state, _, _ = mod.process_cycle(
        {"observations_by_id": {row["observation_id"]: row for row in batch}},
        {"latest_assessments": {"TEST|2026-08-18": assessment(at)}}, {"events": []},
        state, cfg, sha, reference=at + timedelta(minutes=1),
    )
    assert not state["opportunities"]
    assert state["last_diagnostics"]["rejection_counts"]["crossing_uncertain_no_trade"] == 1
