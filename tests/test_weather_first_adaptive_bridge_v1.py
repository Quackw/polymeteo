from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from work import build_weather_first_adaptive_bridge_v1 as mod

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 18, 8, 0, tzinfo=timezone.utc)


def contract():
    return mod.load_contract(ROOT / "config/weather_first_adaptive_bridge_v1.json")


def receipt(role: str, *, verdict: str, phase: str, ask: float, at: datetime, new_max: int = 28) -> dict:
    delta = {"current_yes": 0, "current_no": 0, "higher_step_1_yes": 1, "higher_step_2_yes": 2}[role]
    side = "NO" if role == "current_no" else "YES"
    bucket = new_max + delta
    return {
        "observation_id": f"obs-{role}-{at.timestamp()}", "request_id": f"req-{at.timestamp()}",
        "role": role, "side": side, "station": "TEST", "local_date": "2026-08-18",
        "event_slug": "event", "new_max_native": new_max, "bucket_market_unit": bucket,
        "market_unit": "C", "bucket_interval_c": {"low": bucket - .5, "high": bucket + .5},
        "bucket_label": str(bucket), "token_id": f"yes{bucket}" if side == "YES" else f"no{bucket}",
        "book_hash": f"book-{role}", "trigger_observed_at_utc": at.isoformat(),
        "quote_captured_at_utc": (at + timedelta(seconds=5)).isoformat(),
        "entry_status": "OBSERVATION_ONLY", "entry_reasons": ["order_minimum_not_met"],
        "entry_best_ask": ask, "entry_best_bid": max(.001, ask - .03),
        "entry_asks_top": [{"price": ask, "size": 100}],
        "entry_bids_top": [{"price": max(.001, ask - .03), "size": 100}],
        "order_min_size": 5.0,
        "transition_context": {"status": "PROVEN", "reasons": [], "fifth_layer_verdict": verdict, "phase": phase},
    }


def group(*, verdict="HEATING_LIMITED", phase="EXPECTED_PEAK_WINDOW", current_ask=.55, next_ask=.10, upper_ask=.02, at=None):
    at = at or (T0 + timedelta(minutes=1))
    return [
        receipt("current_yes", verdict=verdict, phase=phase, ask=current_ask, at=at),
        receipt("current_no", verdict=verdict, phase=phase, ask=.10, at=at),
        receipt("higher_step_1_yes", verdict=verdict, phase=phase, ask=next_ask, at=at),
        receipt("higher_step_2_yes", verdict=verdict, phase=phase, ask=upper_ask, at=at),
    ]


def test_weather_selects_exact_reached_before_adaptive_sizing():
    cfg, _ = contract()
    candidate, reason = mod.candidate_from_group(group(), cfg, T0)
    assert reason == "eligible"
    assert candidate["selected_role"] == "current_yes"
    assert candidate["target_bucket_market_unit"] == 28
    assert candidate["entry_fill"]["mode"] == "EXACT_EXCHANGE_MINIMUM"
    assert candidate["entry_fill"]["shares"] == 5
    assert candidate["entry_fill"]["cost_usd"] == pytest.approx(2.75)


def test_heating_continues_selects_only_plus_one_not_cheapest_plus_two():
    cfg, _ = contract()
    rows = group(verdict="HEATING_CONTINUES", phase="BEFORE_EXPECTED_WINDOW", next_ask=.18, upper_ask=.01)
    candidate, reason = mod.candidate_from_group(rows, cfg, T0)
    assert reason == "eligible"
    assert candidate["selected_role"] == "higher_step_1_yes"
    assert candidate["target_bucket_market_unit"] == 29
    assert candidate["entry_fill"]["average_ask"] == .18


def test_lower_range_current_bucket_uses_interval_adjacency_not_raw_degree_delta():
    cfg, _ = contract()
    rows = group(verdict="HEATING_CONTINUES", phase="BEFORE_EXPECTED_WINDOW", next_ask=.18)
    for row in rows:
        if row["role"] in {"current_yes", "current_no"}:
            row["bucket_market_unit"] = 29
            row["bucket_label"] = "≤29"
            row["bucket_interval_c"] = {"low": None, "high": 29.5}
        elif row["role"] == "higher_step_1_yes":
            row["bucket_market_unit"] = 30
            row["bucket_interval_c"] = {"low": 29.5, "high": 30.5}
        else:
            row["bucket_market_unit"] = 31
            row["bucket_interval_c"] = {"low": 30.5, "high": 31.5}
        row["new_max_native"] = 24
    candidate, reason = mod.candidate_from_group(rows, cfg, T0)
    assert reason == "eligible"
    assert candidate["selected_role"] == "higher_step_1_yes"
    assert candidate["target_bucket_market_unit"] == 30


def test_expensive_late_winner_and_non_sizing_failures_stay_blocked():
    cfg, _ = contract()
    candidate, reason = mod.candidate_from_group(group(current_ask=.94), cfg, T0)
    assert candidate is None and reason == "entry_price_cannot_support_tp25"
    rows = group(); rows[0]["entry_reasons"] = ["settlement_authority_not_clean", "order_minimum_not_met"]
    candidate, reason = mod.candidate_from_group(rows, cfg, T0)
    assert candidate is None and reason == "selected_role_has_non_sizing_rejection"


def test_missing_causal_ladder_and_wrong_phase_fail_closed():
    cfg, _ = contract()
    rows = group(); rows[0]["entry_asks_top"] = []
    candidate, reason = mod.candidate_from_group(rows, cfg, T0)
    assert candidate is None and reason == "causal_ask_ladder_missing"
    candidate, reason = mod.candidate_from_group(group(phase="BEFORE_EXPECTED_WINDOW"), cfg, T0)
    assert candidate is None and reason == "weather_scenario_phase_not_allowed"


def test_forward_boundary_prevents_manila_style_backfill_and_one_station_day_risk():
    cfg, sha = contract()
    old_rows = group(at=T0 - timedelta(minutes=1))
    old_state = {row["observation_id"]: row for row in old_rows}
    state = mod.initialize_state(sha, {"observations_by_id": old_state}, reference=T0)
    assert set(state["processed_observation_ids"]) == set(old_state)
    new_rows = group(at=T0 + timedelta(minutes=1))
    observations = {**old_state, **{row["observation_id"]: row for row in new_rows}}
    state, report, events = mod.process_cycle(
        {"observations_by_id": observations}, {"events": []}, state, cfg, sha,
        reference=T0 + timedelta(minutes=2),
    )
    assert len(state["opportunities"]) == 1
    assert report["economic_opportunities"] == 1
    assert events[0]["event"] == "weather_first_adaptive_entry_frozen"
    again = group(at=T0 + timedelta(minutes=3))
    observations.update({row["observation_id"]: row for row in again})
    state, report, _ = mod.process_cycle(
        {"observations_by_id": observations}, {"events": []}, state, cfg, sha,
        reference=T0 + timedelta(minutes=4),
    )
    assert len(state["opportunities"]) == 1
    assert state["last_diagnostics"]["rejection_counts"]["station_day_opportunity_already_exists"] == 1


def test_second_pass_with_reached_target_uses_bridge_fee_for_tp_mark():
    cfg, sha = contract()
    state = mod.initialize_state(sha, {"observations_by_id": {}}, reference=T0)
    rows = group(current_ask=.20, at=T0 + timedelta(minutes=1))
    observations = {row["observation_id"]: row for row in rows}
    state, _, _ = mod.process_cycle(
        {"observations_by_id": observations}, {"events": []}, state, cfg, sha,
        reference=T0 + timedelta(minutes=2),
    )
    quote = {
        "token_id": "yes28", "captured_at_utc": (T0 + timedelta(minutes=3)).isoformat(),
        "best_bid": .30, "bids_top": [{"price": .30, "size": 100}],
        "best_ask": .31, "asks_top": [{"price": .31, "size": 100}],
        "book_hash": "later-book",
    }
    state, report, events = mod.process_cycle(
        {"observations_by_id": observations}, {"events": [{"market_ladder": [{**quote, "side": "YES"}]}]},
        state, cfg, sha, reference=T0 + timedelta(minutes=4),
    )
    policy = state["opportunities"]["TEST|2026-08-18"]["execution_policies"]["WEATHER_FIRST_ADAPTIVE"]
    assert policy["latest_executable_mark"]["exit_fee_usd"] == pytest.approx(
        mod.execution.fee(policy["shares"], .30, cfg["execution"]["fee_rate"])
    )
    assert policy["exit_lanes"]["TP25"]["status"] == "CLOSED_TP_DEPTH_PROVEN"
    assert report["realized_paper_tp"]["TP25"]["closed"] == 1
    assert any(event["event"] == "tp25_closed" for event in events)


def test_state_integrity_and_frozen_contract_fail_closed():
    cfg, sha = contract()
    state = mod.initialize_state(sha, {"observations_by_id": {}}, reference=T0)
    broken = deepcopy(state); broken["activation_boundary_utc"] = (T0 - timedelta(days=1)).isoformat()
    with pytest.raises(ValueError, match="integrity"):
        mod.validate_state(broken, sha)


def test_official_close_uses_exact_token_and_bridge_own_adaptive_economics():
    cfg, sha = contract()
    state = mod.initialize_state(sha, {"observations_by_id": {}}, reference=T0)
    rows = group(current_ask=.55, at=T0 + timedelta(minutes=1))
    observations = {row["observation_id"]: row for row in rows}
    closed_at = T0 + timedelta(hours=2)
    state, report, events = mod.process_cycle(
        {"observations_by_id": observations}, {"events": []}, state, cfg, sha,
        reference=closed_at + timedelta(minutes=1),
        token_settlements={"yes28": (1.0, closed_at.isoformat())},
    )
    opportunity = state["opportunities"]["TEST|2026-08-18"]
    lane = opportunity["execution_policies"]["WEATHER_FIRST_ADAPTIVE"]["exit_lanes"]["HOLD_OFFICIAL"]
    total = opportunity["execution_policies"]["WEATHER_FIRST_ADAPTIVE"]["entry_total_cost_usd"]
    assert opportunity["status"] == "CLOSED_OFFICIAL"
    assert lane["settlement_identity"] == "EXACT_TARGET_TOKEN"
    assert lane["realized_pnl_usd"] == pytest.approx(5.0 - total)
    assert report["official_settlement"]["closed"] == 1
    assert any(event["event"] == "weather_first_official_hold_closed" for event in events)


def test_lightweight_settlement_loader_reads_exact_resolved_tokens(tmp_path):
    cache = tmp_path / "settlements.json"
    cache.write_text(json.dumps({
        "event": {
            "resolution_status": "resolved",
            "closed_time": "2026-08-18T10:00:00Z",
            "token_settlements": {"yes28": "1", "no28": "0"},
        }
    }))
    assert mod.load_token_settlements(cache) == {
        "yes28": (1.0, "2026-08-18T10:00:00Z"),
        "no28": (0.0, "2026-08-18T10:00:00Z"),
    }


def test_jump_journal_loader_is_forward_only_and_skips_processed(tmp_path):
    journal = tmp_path / "observations_2026-08-18.jsonl"
    before = receipt("current_yes", verdict="HEATING_LIMITED", phase="EXPECTED_PEAK_WINDOW", ask=.55, at=T0 - timedelta(seconds=1))
    processed = receipt("current_yes", verdict="HEATING_LIMITED", phase="EXPECTED_PEAK_WINDOW", ask=.55, at=T0 + timedelta(seconds=1))
    fresh = receipt("higher_step_1_yes", verdict="HEATING_CONTINUES", phase="BEFORE_EXPECTED_WINDOW", ask=.18, at=T0 + timedelta(seconds=2))
    journal.write_text("\n".join(json.dumps(row) for row in (before, processed, fresh)) + "\n")
    result = mod.load_jump_journal_rows(
        tmp_path, boundary=T0, processed_ids={processed["observation_id"]}
    )
    assert set(result) == {fresh["observation_id"]}
