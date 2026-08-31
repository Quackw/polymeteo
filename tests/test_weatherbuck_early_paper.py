from __future__ import annotations

import json
import sys
from pathlib import Path


WORK = Path(__file__).resolve().parents[1] / "work"
sys.path.insert(0, str(WORK))

import run_weatherbuck_early_paper as paper  # noqa: E402


def test_atomic_json_is_compact_and_round_trips(tmp_path):
    path = tmp_path / "state.json"
    payload = {"observations": [{"city": "München", "value": 1}]}

    paper.atomic_json(path, payload)

    raw = path.read_text(encoding="utf-8")
    assert json.loads(raw) == payload
    assert "\n  " not in raw
    assert ": " not in raw


def row(
    city: str,
    bucket: str,
    choice: str,
    ask: float,
    probability: float,
    opened: str,
    *,
    bid: float = 0.01,
    token: str | None = None,
) -> dict:
    token = token or f"{city}-{bucket}"
    return {
        "opportunity_id": f"{city}|2026-07-29|{bucket}|{opened}",
        "city": city,
        "station": city[:4].upper(),
        "market_date": "2026-07-29",
        "bucket": bucket,
        "opened_at_utc": opened,
        "entry_ask_depth_usd": 100.0,
        "model_explanation": {
            "entry_ask": ask,
            "bucket_probability": probability,
            "probability_minus_ask": probability - ask,
            "entry_weather_evidence": {"fresh": True},
        },
        "current_plus_1_plus_2_ladder": {
            "market_unit": "C",
            "baskets": [
                {
                    "bucket_label": bucket,
                    "bucket_center_native": float(bucket),
                    "token_id": token,
                    "selected_entry_token": True,
                    "latest_quote": {
                        "captured_at_utc": opened,
                        "best_bid": bid,
                        "best_ask": ask,
                        "bid_depth_usd": 100.0,
                        "ask_depth_usd": 100.0,
                    },
                }
            ],
        },
        "old_vs_three_step_comparison": {
            "old_selected_bucket": bucket,
            "new_model_choice_bucket": choice,
            "changed_from_old": bucket != choice,
        },
        "physically_confirmed_later": False,
        "official_token_payout": None,
    }


def test_initial_run_baselines_history_without_retroactive_entries() -> None:
    source = {"rows": [row("Wellington", "12", "12", 0.02, 0.258, "2026-07-29T00:10:00+00:00")]}
    state = paper.initial_state(source, "2026-07-29T10:00:00+00:00")

    assert state["baseline_observations"] == 1
    assert len(state["seen_opportunity_ids"]) == 1
    assert state["positions"] == []


def test_observation_counts_distinguish_new_cycle_from_retained_history() -> None:
    state = paper.initial_state({"rows": []}, "2026-07-29T00:00:00+00:00")
    source = {
        "rows": [
            row("Wellington", "12", "12", 0.02, 0.258, "2026-07-29T00:10:00+00:00")
        ]
    }
    paper.process_cycle(state, source, "2026-07-29T00:15:00+00:00")
    first = paper.build_report(state)["summary"]
    assert first["new_observations_last_cycle"] == 1
    assert first["observations_seen_after_baseline"] == 1

    paper.process_cycle(state, source, "2026-07-29T00:20:00+00:00")
    second = paper.build_report(state)["summary"]
    assert second["new_observations_last_cycle"] == 0
    assert second["observations_seen_after_baseline"] == 1
    assert second["observations_retained"] >= 1


def test_wellington_three_step_choice_opens_12_not_lower_alternate() -> None:
    state = paper.initial_state({"rows": []}, "2026-07-29T00:00:00+00:00")
    source = {
        "rows": [
            row("Wellington", "10", "12", 0.006, 0.095, "2026-07-29T00:10:00+00:00"),
            row("Wellington", "11", "12", 0.007, 0.176, "2026-07-29T00:10:01+00:00"),
            row("Wellington", "12", "12", 0.02, 0.258, "2026-07-29T00:10:02+00:00"),
        ]
    }

    paper.process_cycle(state, source, "2026-07-29T00:15:00+00:00")

    assert len(state["positions"]) == 1
    position = state["positions"][0]
    assert position["bucket"] == 12.0
    assert position["entry"]["entry_price"] == 0.02
    assert position["paper_only"] is True
    trace = position["decision_passport"]["decision_trace"]
    assert trace["schema_version"] == "paper_decision_trace_v1"
    assert trace["case_trace_id"]
    assert trace["stages"]["model_at_utc"] == "2026-07-29T00:10:02Z"
    assert trace["stages"]["book_source_at_utc"] == "2026-07-29T00:10:02Z"
    assert trace["stages"]["paper_at_utc"] == "2026-07-29T00:15:00Z"
    assert trace["observation_only"] is True
    assert trace["changes_eligibility"] is False
    reasons = {
        observation.get("paper_entry_reason")
        for observation in state["observations"]
    }
    assert "three_step_prefers_adjacent_without_entry_time_book" in reasons


def test_chengdu_early_entry_records_independent_exit_lanes() -> None:
    state = paper.initial_state({"rows": []}, "2026-07-29T00:00:00+00:00")
    early = row(
        "Chengdu",
        "31",
        "31",
        0.03,
        0.119,
        "2026-07-29T01:50:00+00:00",
        bid=0.01,
    )
    source = {"rows": [early]}
    paper.process_cycle(state, source, "2026-07-29T01:55:00+00:00")

    moved = row(
        "Chengdu",
        "31",
        "31",
        0.76,
        0.119,
        "2026-07-29T01:50:00+00:00",
        bid=0.70,
    )
    moved["opportunity_id"] = early["opportunity_id"]
    moved["official_token_payout"] = None
    paper.process_cycle(state, {"rows": [moved]}, "2026-07-29T06:00:00+00:00")

    position = state["positions"][0]
    assert position["status"] == "open"
    assert position["exit_lanes"]["quick"]["status"] == "closed_simulated"
    assert position["exit_lanes"]["profit_25"]["status"] == "closed_simulated"
    assert position["exit_lanes"]["profit_75"]["status"] == "closed_simulated"
    assert position["hold"]["status"] == "official_pending"
    assert position["exit_lanes"]["profit_75"]["exit"]["pnl_usd"] > 20.0


def test_official_token_payout_closes_hold_without_affecting_live() -> None:
    state = paper.initial_state({"rows": []}, "2026-07-29T00:00:00+00:00")
    early = row("Test", "20", "20", 0.20, 0.40, "2026-07-29T01:00:00+00:00")
    paper.process_cycle(state, {"rows": [early]}, "2026-07-29T01:05:00+00:00")
    settled = dict(early)
    settled["official_token_payout"] = 1.0
    paper.process_cycle(state, {"rows": [settled]}, "2026-07-30T01:00:00+00:00")

    report = paper.build_report(state)
    assert state["positions"][0]["status"] == "closed_official"
    assert report["summary"]["officially_closed"] == 1
    assert report["live_permission"] is False
    assert report["telegram_permission"] is False
    assert report["order_permission"] is False


def test_kuala_lumpur_low_entry_reaches_large_paper_exit() -> None:
    state = paper.initial_state({"rows": []}, "2026-07-29T00:00:00+00:00")
    early = row(
        "Kuala Lumpur",
        "32",
        "32",
        0.04545455,
        0.18,
        "2026-07-29T01:00:00+00:00",
        bid=0.02,
    )
    paper.process_cycle(state, {"rows": [early]}, "2026-07-29T01:05:00+00:00")
    moved = row(
        "Kuala Lumpur",
        "32",
        "32",
        0.56,
        0.18,
        "2026-07-29T01:00:00+00:00",
        bid=0.53,
    )
    moved["opportunity_id"] = early["opportunity_id"]
    paper.process_cycle(state, {"rows": [moved]}, "2026-07-29T05:45:00+00:00")

    lane = state["positions"][0]["exit_lanes"]["profit_75"]
    assert lane["status"] == "closed_simulated"
    assert lane["exit"]["pnl_usd"] > 9.9


def test_repeat_signal_for_same_token_does_not_replace_position() -> None:
    state = paper.initial_state({"rows": []}, "2026-07-29T00:00:00+00:00")
    first = row("City", "20", "20", 0.10, 0.30, "2026-07-29T01:00:00+00:00")
    paper.process_cycle(state, {"rows": [first]}, "2026-07-29T01:05:00+00:00")
    repeat = row("City", "20", "20", 0.09, 0.31, "2026-07-29T01:10:00+00:00")
    repeat["current_plus_1_plus_2_ladder"]["baskets"][0]["token_id"] = (
        first["current_plus_1_plus_2_ladder"]["baskets"][0]["token_id"]
    )
    paper.process_cycle(
        state,
        {"rows": [first, repeat]},
        "2026-07-29T01:15:00+00:00",
    )

    assert len(state["positions"]) == 1
    assert any(
        observation.get("event") == "same_bucket_repeat_observation"
        for observation in state["observations"]
    )


def test_calculated_replacement_uses_real_bid_ask_and_keeps_one_exposure() -> None:
    state = paper.initial_state({"rows": []}, "2026-07-29T00:00:00+00:00")
    first = row("City", "20", "20", 0.20, 0.40, "2026-07-29T01:00:00+00:00")
    paper.process_cycle(state, {"rows": [first]}, "2026-07-29T01:01:00+00:00")

    old_book = row(
        "City", "20", "21", 0.20, 0.40, "2026-07-29T01:10:00+00:00", bid=0.18
    )
    old_book["opportunity_id"] = first["opportunity_id"]
    challenger = row(
        "City", "21", "21", 0.05, 0.80, "2026-07-29T01:10:01+00:00", bid=0.04
    )
    paper.process_cycle(
        state,
        {"rows": [old_book, challenger]},
        "2026-07-29T01:11:00+00:00",
    )

    assert len([position for position in state["positions"] if position["status"] == "open"]) == 1
    assert state["positions"][0]["status"] == "closed_replaced"
    assert state["positions"][1]["bucket"] == 21.0
    decision = next(
        observation
        for observation in reversed(state["observations"])
        if observation.get("event") == "calculated_replacement_evaluated"
    )
    assert decision["accepted"] is True
    assert decision["old_real_bid"] == 0.18
    assert decision["new_real_ask"] == 0.05


def test_calculated_replacement_is_rejected_without_real_exit_bid() -> None:
    state = paper.initial_state({"rows": []}, "2026-07-29T00:00:00+00:00")
    first = row("City", "20", "20", 0.20, 0.40, "2026-07-29T01:00:00+00:00")
    paper.process_cycle(state, {"rows": [first]}, "2026-07-29T01:01:00+00:00")

    old_book = row("City", "20", "21", 0.20, 0.40, "2026-07-29T01:10:00+00:00")
    old_book["opportunity_id"] = first["opportunity_id"]
    old_book["current_plus_1_plus_2_ladder"]["baskets"][0]["latest_quote"]["best_bid"] = None
    challenger = row(
        "City", "21", "21", 0.05, 0.80, "2026-07-29T01:10:01+00:00", bid=0.04
    )
    paper.process_cycle(
        state,
        {"rows": [old_book, challenger]},
        "2026-07-29T01:11:00+00:00",
    )

    assert len(state["positions"]) == 1
    assert state["positions"][0]["status"] == "open"
    decision = next(
        observation
        for observation in reversed(state["observations"])
        if observation.get("event") == "calculated_replacement_evaluated"
    )
    assert decision["accepted"] is False
    assert decision["reason"] == "active_exit_missing_bid"


def test_provisional_weather_max_is_warning_not_replacement_order() -> None:
    state = paper.initial_state({"rows": []}, "2026-07-29T00:00:00+00:00")
    first = row("City", "20", "20", 0.20, 0.40, "2026-07-29T01:00:00+00:00")
    paper.process_cycle(state, {"rows": [first]}, "2026-07-29T01:01:00+00:00")

    old_book = row(
        "City", "20", "21", 0.20, 0.40, "2026-07-29T01:10:00+00:00", bid=0.18
    )
    old_book["opportunity_id"] = first["opportunity_id"]
    challenger = row(
        "City", "21", "21", 0.05, 0.80, "2026-07-29T01:10:01+00:00", bid=0.04
    )
    challenger["physical_confirmation"] = {
        "observed_max": 21.0,
        "confirmation_level": "provisional",
        "physically_confirmed": False,
    }
    paper.process_cycle(
        state,
        {"rows": [old_book, challenger]},
        "2026-07-29T01:11:00+00:00",
    )

    assert len(state["positions"]) == 1
    assert state["positions"][0]["status"] == "open"
    decision = next(
        observation
        for observation in reversed(state["observations"])
        if observation.get("event") == "calculated_replacement_evaluated"
    )
    assert decision["accepted"] is False
    assert decision["reason"] == "provisional_max_warning_only"


def test_baselined_opportunity_is_reconsidered_after_fresh_quote_transition() -> None:
    stale = row(
        "Jeddah", "40", "40", 0.065, 0.40, "2026-07-29T09:55:00+00:00"
    )
    stale["current_plus_1_plus_2_ladder"]["baskets"][0]["token_id"] = ""
    state = paper.initial_state(
        {"rows": [stale]}, "2026-07-29T10:00:00+00:00"
    )

    fresh = row(
        "Jeddah",
        "40",
        "40",
        0.065,
        0.40,
        "2026-07-29T09:55:00+00:00",
        bid=0.80,
        token="jeddah-40",
    )
    fresh["opportunity_id"] = stale["opportunity_id"]
    fresh_quote = fresh["current_plus_1_plus_2_ladder"]["baskets"][0]["latest_quote"]
    fresh_quote.update(
        {
            "captured_at_utc": "2026-07-29T10:00:37+00:00",
            "best_ask": 0.85,
            "ask_depth_usd": 100.0,
        }
    )

    paper.process_cycle(
        state, {"rows": [fresh]}, "2026-07-29T10:01:00+00:00"
    )

    assert len(state["positions"]) == 1
    assert state["positions"][0]["entry"]["entry_price"] == 0.85
    assert (
        state["positions"][0]["entry"]["book_evidence"]["quote_captured_at_utc"]
        == "2026-07-29T10:00:37+00:00"
    )
    transition = next(
        item
        for item in state["observations"]
        if item.get("event") == "early_value_state_transition"
    )
    assert transition["source_entry_ask"] == 0.065
    assert transition["entry_ask"] == 0.85
    assert transition["entry_price_source"] == "latest_verified_transition_quote"
    summary = paper.build_report(state)["summary"]
    assert summary["exact_entry_quote_time_positions"] == 1
    assert summary["legacy_positions_without_exact_quote_time"] == 0
    assert summary["clean_sample_officially_closed"] == 0


def test_identical_transition_snapshot_is_not_counted_twice() -> None:
    first = row("City", "20", "20", 0.10, 0.30, "2026-07-29T01:00:00+00:00")
    state = paper.initial_state({"rows": [first]}, "2026-07-29T01:05:00+00:00")
    changed = row("City", "20", "20", 0.10, 0.30, "2026-07-29T01:00:00+00:00")
    changed["opportunity_id"] = first["opportunity_id"]
    changed["current_plus_1_plus_2_ladder"]["baskets"][0]["latest_quote"][
        "captured_at_utc"
    ] = "2026-07-29T01:10:00+00:00"

    paper.process_cycle(state, {"rows": [changed]}, "2026-07-29T01:11:00+00:00")
    count_after_first = len(state["observations"])
    paper.process_cycle(state, {"rows": [changed]}, "2026-07-29T01:12:00+00:00")

    assert len(state["observations"]) == count_after_first


def test_old_state_migration_baselines_current_rows_without_mass_entries() -> None:
    existing = row(
        "Existing", "20", "20", 0.05, 0.30, "2026-07-29T01:00:00+00:00"
    )
    state = paper.initial_state({"rows": [existing]}, "2026-07-29T01:05:00+00:00")
    del state["seen_observation_fingerprints"]

    journal = paper.process_cycle(
        state, {"rows": [existing]}, "2026-07-29T01:10:00+00:00"
    )

    assert state["positions"] == []
    assert state["seen_observation_fingerprints"]
    assert journal[0]["event"] == "observation_fingerprint_baseline"


def test_settlement_transition_is_observed_but_never_reopened() -> None:
    existing = row(
        "Settled", "20", "20", 0.05, 0.30, "2026-07-29T01:00:00+00:00"
    )
    state = paper.initial_state({"rows": [existing]}, "2026-07-29T01:05:00+00:00")
    settled = dict(existing)
    settled["official_token_payout"] = 1.0

    paper.process_cycle(
        state, {"rows": [settled]}, "2026-07-30T01:00:00+00:00"
    )

    assert state["positions"] == []
    assert state["observations"][-1]["paper_entry_reason"] == (
        "official_market_already_settled"
    )


def test_closeout_only_projects_existing_exact_token_and_skips_new_entries() -> None:
    state = paper.initial_state({"rows": []}, "2026-07-29T00:00:00+00:00")
    early = row(
        "Closeout City",
        "20",
        "20",
        0.05,
        0.40,
        "2026-07-29T01:00:00+00:00",
        bid=0.01,
        token="closeout-20",
    )
    paper.process_cycle(state, {"rows": [early]}, "2026-07-29T01:01:00+00:00")
    observation_count = len(state["observations"])
    fingerprints = list(state["seen_observation_fingerprints"])

    moved = row(
        "Closeout City",
        "20",
        "20",
        0.80,
        0.40,
        "2026-07-29T01:00:00+00:00",
        bid=0.75,
        token="closeout-20",
    )
    moved["opportunity_id"] = early["opportunity_id"]
    unrelated = row(
        "New City",
        "30",
        "30",
        0.01,
        0.90,
        "2026-07-29T02:00:00+00:00",
        token="new-30",
    )

    journal = paper.process_closeout_cycle(
        state,
        {"rows": [moved, unrelated]},
        "2026-07-29T02:01:00+00:00",
    )

    assert state["entry_mode"] == paper.ENTRY_MODE_CLOSEOUT_ONLY
    assert len(state["positions"]) == 1
    assert state["positions"][0]["exit_lanes"]["profit_75"]["status"] == (
        "closed_simulated"
    )
    assert len(state["observations"]) == observation_count
    assert state["seen_observation_fingerprints"] == fingerprints
    assert state["new_observations_last_cycle"] == 0
    assert journal[-1] == {
        "event": "closeout_only_cycle_completed",
        "at_utc": "2026-07-29T02:01:00+00:00",
        "open_positions": 1,
        "new_entry_evaluations": 0,
        "entry_mutations": 0,
        "live_order_mutations": 0,
    }


def test_compact_closeout_report_does_not_duplicate_state_evidence() -> None:
    state = paper.initial_state(
        {"rows": []},
        "2026-07-29T00:00:00+00:00",
        new_entries_allowed=False,
    )
    state["positions"] = [{"status": "open", "entry": {}}]
    state["observations"] = [{"event": "preserved"}] * 100
    state["updated_at_utc"] = "2026-07-29T02:01:00+00:00"

    report = paper.build_report(state, compact_closeout=True)

    assert report["report_mode"] == paper.REPORT_MODE_COMPACT_CLOSEOUT
    assert "positions" not in report
    assert "observations" not in report
    assert report["summary"]["money_positions"] == 1
    assert report["summary"]["observations_retained"] == 100
    assert report["evidence_storage"] == {
        "positions": paper.STATE_FILENAME,
        "bounded_observations": paper.STATE_FILENAME,
        "immutable_events": paper.JOURNAL_FILENAME,
        "positions_inline": False,
        "observations_inline": False,
    }


def test_installed_weatherbuck_unit_keeps_closeout_only_boundary() -> None:
    unit = (
        Path(__file__).resolve().parents[1]
        / "deploy/systemd/weather-weatherbuck-early-paper.service"
    ).read_text(encoding="utf-8")
    assert "run_weatherbuck_early_paper.py --closeout-only" in unit
