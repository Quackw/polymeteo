from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

import pytest

import work.build_station_jump_transition_lifecycle_v1 as module


BASE = datetime(2026, 8, 10, 0, 0, tzinfo=timezone.utc)


def contract() -> tuple[dict, str]:
    value = json.loads(
        (module.ROOT / "config/station_jump_transition_lifecycle_v1.json").read_text()
    )
    return value, module.sha256_json(value)


def receipt(
    observation_id: str = "source-1", *, phase: str = "BEFORE_EXPECTED_WINDOW",
    verdict: str = "HEATING_CONTINUES", bid: float | None = 0.04,
) -> dict:
    row = {
        "schema_version": module.SOURCE_RECEIPT_SCHEMA,
        "observation_id": observation_id,
        "request_id": "a" * 64,
        "strategy_id": "JUMP_PLUS_1_YES",
        "role": "higher_step_1_yes",
        "station": "RPLL",
        "city": "Manila",
        "local_date": "2026-08-10",
        "event_slug": "manila-aug-10",
        "market_unit": "C",
        "side": "YES",
        "bucket_label": "32",
        "bucket_market_unit": 32.0,
        "token_id": "yes-32",
        "quote_captured_at_utc": "2026-08-10T00:01:00+00:00",
        "trigger_observed_at_utc": "2026-08-10T00:00:20+00:00",
        "trigger_captured_at_utc": "2026-08-10T00:00:30+00:00",
        "new_max_native": 31.0,
        "entry_status": "PAPER_ENTRY",
        "entry_reasons": [],
        "entry_average_ask": 0.08,
        "entry_best_bid": bid,
        "entry_total_cost_usd": 1.0432,
        "shares": 12.5,
        "order_min_size": 5.0,
        "transition_context": {
            "schema_version": "station_jump_transition_context_v1",
            "status": "PROVEN",
            "reasons": [],
            "phase": phase,
            "fifth_layer_verdict": verdict,
            "minutes_to_peak": {"p10": 30, "p50": 90, "p90": 150},
            "forecast_run_identity_sha256": "b" * 64,
            "terminal_probability_must_not_be_used_as_transition_probability": True,
            "decision_influence": False,
        },
        "transition_probability": None,
        "transition_probability_status": "NO_EVIDENCE",
        **module.SAFETY,
    }
    row["receipt_sha256"] = module.sha256_json(row)
    return row


def source_state(*rows: dict, settlements: dict | None = None) -> dict:
    return {
        "schema_version": module.SOURCE_STATE_SCHEMA,
        "observations_by_id": {row["observation_id"]: row for row in rows},
        "settlements_by_observation_id": settlements or {},
    }


def reached_receipt() -> dict:
    row = receipt("source-hit")
    row.update({
        "request_id": "c" * 64,
        "new_max_native": 32.0,
        "trigger_observed_at_utc": "2026-08-10T00:09:00+00:00",
        "trigger_captured_at_utc": "2026-08-10T00:09:30+00:00",
        "quote_captured_at_utc": "2026-08-10T00:09:40+00:00",
    })
    row["receipt_sha256"] = module.sha256_json({
        key: value for key, value in row.items() if key != "receipt_sha256"
    })
    return row


def test_source_hit_index_verifies_each_receipt_once_per_cycle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entry = receipt("entry-source")
    hit = reached_receipt()
    unrelated = receipt("unrelated-source")
    unrelated["station"] = "RJTT"
    unrelated["receipt_sha256"] = module.sha256_json({
        key: value for key, value in unrelated.items() if key != "receipt_sha256"
    })
    source = source_state(entry, hit, unrelated)
    calls = 0
    original = module._receipt_valid

    def counted(row: dict) -> bool:
        nonlocal calls
        calls += 1
        return original(row)

    monkeypatch.setattr(module, "_receipt_valid", counted)
    index = module._build_source_hit_index(source)
    position = module._position(entry, {"transition_context": entry["transition_context"]})

    first = module._source_hit(source, position, receipt_index=index)
    second = module._source_hit(source, position, receipt_index=index)

    assert calls == 3
    assert first == second
    assert first is not None
    assert first["known_at_utc"] == "2026-08-10T00:09:30+00:00"


def atomic(
    *, captured: str = "2026-08-10T00:05:00+00:00", running_max: float = 31.0,
    bid: float = 0.04, bid_size: float = 100.0,
) -> dict:
    generation = "generation-1"
    return {
        "capture_generation_id": generation,
        "events": [{
            "icao": "RPLL",
            "local_date": "2026-08-10",
            "capture_generation_id": generation,
            "captured_at_utc": captured,
            "source_status": "complete",
            "weather": {
                "operational_running_daily_max_c": running_max,
                "source_observed_at_utc": captured,
            },
            "market_ladder": [{
                "present": True,
                "capture_generation_id": generation,
                "captured_at_utc": captured,
                "side": "YES",
                "bucket_label": "32",
                "token_id": "yes-32",
                "best_bid": bid,
                "bids_top": [{"price": bid, "size": bid_size}],
            }],
        }],
    }


def initialized(source: dict | None = None) -> tuple[dict, dict, str]:
    cfg, digest = contract()
    state = module.initialize_state(
        source or source_state(), digest, reference=BASE,
    )
    return state, cfg, digest


def run(
    state: dict, source: dict, snapshot: dict, reference: datetime,
) -> tuple[dict, dict, list[dict], list[dict]]:
    cfg, digest = contract()
    return module.process_cycle(
        source_state=source,
        atomic=snapshot,
        state=state,
        contract=cfg,
        contract_sha256=digest,
        reference=reference,
    )


def test_initialize_excludes_all_preexisting_receipts() -> None:
    row = receipt()
    state, _, _ = initialized(source_state(row))
    assert state["preexisting_source_observation_count"] == 1
    assert state["seen_source_observation_ids"] == [row["observation_id"]]
    assert state["all_preexisting_sources_excluded"] is True


def test_proven_heating_next_degree_opens_visible_paper_position() -> None:
    row = receipt()
    state, _, _ = initialized()
    next_state, report, observations, actions = run(
        state, source_state(row), atomic(),
        datetime(2026, 8, 10, 0, 5, tzinfo=timezone.utc),
    )

    assert report["summary"]["active_paper_positions"] == 1
    assert report["summary"]["closed_paper_positions"] == 0
    assert len(observations) == 1
    assert actions[0]["action"] == "OPEN_PAPER"
    position = next(iter(next_state["active_positions"].values()))
    assert position["bucket_label"] == "32"
    assert position["transition_context"]["phase"] == "BEFORE_EXPECTED_WINDOW"
    assert report["research_contract"]["terminal_probability_used_for_entry_permission"] is False
    assert report["decision_influence"] is False
    assert report["orders_sent"] is False
    assert report["telegram_sent"] is False


def test_heating_limited_opens_separate_forward_paper_variant() -> None:
    row = receipt(verdict="HEATING_LIMITED")
    state, _, _ = initialized()
    next_state, report, _, actions = run(
        state, source_state(row), atomic(),
        datetime(2026, 8, 10, 0, 5, tzinfo=timezone.utc),
    )

    assert report["summary"]["active_paper_positions"] == 1
    assert actions[0]["action"] == "OPEN_PAPER"
    assert report["heating_variant_scorecards"]["HEATING_LIMITED"][
        "active_positions"
    ] == 1
    position = next(iter(next_state["active_positions"].values()))
    assert position["transition_context"]["fifth_layer_verdict"] == (
        "HEATING_LIMITED"
    )


def test_contract_migration_is_prospective_and_never_replays_receipts() -> None:
    old_row = receipt("old-source", verdict="HEATING_LIMITED")
    state, _, _ = initialized()
    state["contract_sha256"] = "old-contract"
    _, digest = contract()
    migrated = module.migrate_contract_prospectively(
        state,
        source_state(old_row),
        digest,
        reference=datetime(2026, 8, 10, 0, 6, tzinfo=timezone.utc),
    )

    assert migrated["contract_sha256"] == digest
    assert migrated["seen_source_observation_ids"] == ["old-source"]
    assert migrated["prospective_contract_migration_no_backfill"] is True
    assert migrated["evaluations_by_observation_id"] == {}
    assert migrated["contract_migrations"][-1]["decision_influence"] is False


def test_delayed_preboundary_receipt_is_quarantined_not_scored() -> None:
    state, _, _ = initialized()
    state["forward_scoring_boundary_utc"] = "2026-08-10T00:06:00+00:00"
    delayed = receipt("delayed-old-source")
    next_state, report, observations, actions = run(
        state,
        source_state(delayed),
        atomic(captured="2026-08-10T00:07:00+00:00"),
        datetime(2026, 8, 10, 0, 7, tzinfo=timezone.utc),
    )

    assert next_state["evaluations_by_observation_id"] == {}
    assert next_state["active_positions"] == {}
    assert next_state["quarantined_preboundary_source_observation_ids"] == [
        "delayed-old-source"
    ]
    assert report["summary"]["source_evaluations"] == 0
    assert report["summary"]["preboundary_sources_quarantined"] == 1
    assert observations == []
    assert actions == []


def test_existing_preboundary_rejection_is_removed_from_forward_scorecard() -> None:
    old = receipt("old-rejection", verdict="COOLING_STARTED")
    state, cfg, _ = initialized()
    state["forward_scoring_boundary_utc"] = "2026-08-10T00:06:00+00:00"
    state["seen_source_observation_ids"] = [old["observation_id"]]
    state["evaluations_by_observation_id"] = {
        old["observation_id"]: module._entry_evaluation(old, cfg, BASE)
    }
    next_state, report, _, actions = run(
        state,
        source_state(old),
        atomic(captured="2026-08-10T00:07:00+00:00"),
        datetime(2026, 8, 10, 0, 7, tzinfo=timezone.utc),
    )

    assert next_state["evaluations_by_observation_id"] == {}
    assert report["summary"]["entry_rejections"] == 0
    assert report["summary"]["preboundary_sources_quarantined"] == 1
    assert actions == []


def test_fahrenheit_adjacent_bucket_uses_market_native_identity() -> None:
    row = receipt()
    row.update({
        "market_unit": "F",
        "bucket_label": "90",
        "bucket_market_unit": 90.0,
        "new_max_native": 89.0,
    })
    row["receipt_sha256"] = module.sha256_json({
        key: value for key, value in row.items() if key != "receipt_sha256"
    })
    state, _, _ = initialized()
    next_state, report, _, actions = run(
        state, source_state(row), atomic(),
        datetime(2026, 8, 10, 0, 5, tzinfo=timezone.utc),
    )
    assert report["summary"]["active_paper_positions"] == 1
    position = next(iter(next_state["active_positions"].values()))
    assert position["market_unit"] == "F"
    assert position["bucket_market_unit"] == 90.0
    assert actions[0]["action"] == "OPEN_PAPER"


def test_fahrenheit_exact_degree_survives_source_rounding() -> None:
    row = receipt()
    row.update({
        "market_unit": "F",
        "bucket_label": "90",
        "bucket_market_unit": 90.0,
        "new_max_native": 89.0,
    })
    row["receipt_sha256"] = module.sha256_json({
        key: value for key, value in row.items() if key != "receipt_sha256"
    })
    state, _, _ = initialized()
    next_state, _, _, _ = run(
        state, source_state(row), atomic(),
        datetime(2026, 8, 10, 0, 5, tzinfo=timezone.utc),
    )
    position = next(iter(next_state["active_positions"].values()))
    snapshot = atomic(captured="2026-08-10T00:06:00+00:00", running_max=32.2222)
    snapshot["events"][0]["market_ladder"][0]["bucket_label"] = "90"

    observation = module._observe(
        snapshot, position, contract()[0],
        reference=datetime(2026, 8, 10, 0, 6, tzinfo=timezone.utc),
    )

    assert observation["status"] == "PROVEN"
    assert observation["running_station_max_market_unit"] == pytest.approx(89.99996)
    assert observation["candidate_degree_reached"] is True


@pytest.mark.parametrize(
    ("row", "reason"),
    [
        (receipt(phase="AFTER_EXPECTED_WINDOW"), "transition_phase_not_allowed"),
        (receipt(verdict="COOLING_STARTED"), "transition_heating_not_confirmed"),
        (receipt(bid=None), "transition_entry_bid_missing"),
    ],
)
def test_hidden_entry_filters_are_explicit_and_do_not_open(row: dict, reason: str) -> None:
    state, _, _ = initialized()
    next_state, report, _, actions = run(
        state, source_state(row), atomic(),
        datetime(2026, 8, 10, 0, 5, tzinfo=timezone.utc),
    )
    assert report["summary"]["active_paper_positions"] == 0
    assert report["entry_rejection_counts"][reason] == 1
    assert next_state["evaluations_by_observation_id"][row["observation_id"]]["reasons"]
    assert actions == []


def test_panama_incomplete_envelope_is_retained_as_non_pnl_shadow_lifecycle() -> None:
    row = receipt("panama-shadow")
    row.update({
        "station": "MPMG",
        "city": "Panama City",
        "entry_status": "OBSERVATION_ONLY",
        "entry_reasons": [
            "producer_validation_not_proven",
            "producer_validation:atomic_event_source_incomplete",
            "one_dollar_ask_not_fully_filled",
            "order_minimum_not_met",
        ],
        "entry_best_ask": 0.22,
        "entry_asks_top": [{"price": 0.22, "size": 100.0}],
        "entry_total_cost_usd": None,
        "shares": None,
        "order_min_size": 5.0,
        "book_hash": "d" * 64,
    })
    row["receipt_sha256"] = module.sha256_json({
        key: value for key, value in row.items() if key != "receipt_sha256"
    })
    state, _, _ = initialized()
    next_state, report, _, actions = run(
        state, source_state(row), atomic(),
        datetime(2026, 8, 10, 0, 5, tzinfo=timezone.utc),
    )

    assert report["summary"]["active_paper_positions"] == 0
    assert report["summary"]["active_shadow_learning_positions"] == 1
    assert actions == []
    shadow = next(iter(next_state["shadow_learning_positions"].values()))
    assert shadow["adaptive_minimum_order_used"] is True
    assert shadow["shares"] == pytest.approx(5.0)
    assert shadow["entry_total_cost_usd"] > 1.0
    assert shadow["paper_pnl_eligible"] is False
    assert shadow["official_pnl_eligible"] is False
    assert shadow["monetary_permission"] is False
    assert shadow["last_observation"]["status"] == "NO_EVIDENCE"


def test_upstream_rejection_reason_is_visible_in_lifecycle() -> None:
    row = receipt()
    row["entry_status"] = "OBSERVATION_ONLY"
    row["entry_reasons"] = [
        "consumer_atomic:atomic_weather_does_not_include_trigger_max"
    ]
    row["receipt_sha256"] = module.sha256_json({
        key: value for key, value in row.items() if key != "receipt_sha256"
    })
    state, _, _ = initialized()
    next_state, report, _, actions = run(
        state, source_state(row), atomic(),
        datetime(2026, 8, 10, 0, 5, tzinfo=timezone.utc),
    )

    reasons = next_state["evaluations_by_observation_id"][row["observation_id"]][
        "reasons"
    ]
    assert report["summary"]["active_paper_positions"] == 0
    assert (
        "source:consumer_atomic:atomic_weather_does_not_include_trigger_max"
        in reasons
    )
    assert actions == []


def test_profitable_bid_does_not_exit_before_candidate_degree_is_reached() -> None:
    row = receipt()
    state, _, _ = initialized()
    state, report, _, actions = run(
        state, source_state(row), atomic(running_max=31.0, bid=0.50),
        datetime(2026, 8, 10, 0, 5, tzinfo=timezone.utc),
    )
    assert report["summary"]["active_paper_positions"] == 1
    assert report["summary"]["tp25_causal_exits"] == 0
    assert [action["action"] for action in actions] == ["OPEN_PAPER"]


def test_first_causal_hit_with_real_depth_closes_tp25_after_all_costs() -> None:
    row = receipt()
    state, _, _ = initialized()
    state, _, _, _ = run(
        state, source_state(row), atomic(running_max=31.0, bid=0.04),
        datetime(2026, 8, 10, 0, 5, tzinfo=timezone.utc),
    )
    next_state, report, observations, actions = run(
        state, source_state(row, reached_receipt()),
        atomic(captured="2026-08-10T00:10:00+00:00", running_max=32.0, bid=0.50),
        datetime(2026, 8, 10, 0, 10, tzinfo=timezone.utc),
    )

    assert report["summary"]["active_paper_positions"] == 0
    assert report["summary"]["closed_paper_positions"] == 1
    assert report["summary"]["causal_degree_hits"] == 1
    assert report["summary"]["tp25_causal_exits"] == 1
    assert report["summary"]["paper_exit_realized_pnl_usd"] > 0
    assert observations[0]["candidate_degree_reached"] is True
    assert actions[0]["action"] == "CLOSED_TP25_AFTER_CAUSAL_HIT"
    closed = next(iter(next_state["closed_positions"].values()))
    assert closed["paper_exit"]["average_bid"] == pytest.approx(0.5)
    assert closed["paper_exit"]["pnl_after_all_costs_usd"] > 0
    assert closed["first_hit_source_observed_at_utc"] == (
        "2026-08-10T00:09:00+00:00"
    )
    assert closed["first_hit_known_at_utc"] == "2026-08-10T00:09:30+00:00"


def test_horizon_outcome_needs_proven_observation_after_deadline() -> None:
    row = receipt()
    state, _, _ = initialized()
    state, _, _, _ = run(
        state, source_state(row), atomic(),
        datetime(2026, 8, 10, 0, 5, tzinfo=timezone.utc),
    )
    state, report, _, _ = run(
        state, source_state(row),
        atomic(captured="2026-08-10T00:31:00+00:00", running_max=31.0),
        datetime(2026, 8, 10, 0, 31, tzinfo=timezone.utc),
    )
    position = next(iter(state["active_positions"].values()))
    assert position["horizon_outcomes"]["15"]["status"] == "PROVEN"
    assert position["horizon_outcomes"]["15"]["candidate_degree_reached"] is False
    assert position["horizon_outcomes"]["30"]["status"] == "PROVEN"
    assert report["intraday_hit_scorecards"]["15"]["misses"] == 1


def test_official_settlement_is_fallback_when_tp_not_proven() -> None:
    row = receipt()
    state, _, _ = initialized()
    settlement = {
        row["observation_id"]: {
            "status": "PROVEN",
            "hold_pnl_after_entry_costs_usd": -1.0432,
            "won": False,
        }
    }
    next_state, report, _, actions = run(
        state, source_state(row, settlements=settlement), atomic(running_max=31.0),
        datetime(2026, 8, 10, 0, 5, tzinfo=timezone.utc),
    )
    assert report["summary"]["closed_paper_positions"] == 1
    assert report["summary"]["official_hold_closes"] == 1
    assert report["summary"]["official_hold_realized_pnl_usd"] == pytest.approx(-1.0432)
    assert actions[-1]["action"] == "CLOSED_OFFICIAL_FALLBACK"
    assert not next_state["active_positions"]


def test_receipt_bitflip_fails_closed() -> None:
    row = receipt()
    row["entry_average_ask"] = 0.01
    state, _, _ = initialized()
    _, report, _, actions = run(
        state, source_state(row), atomic(),
        datetime(2026, 8, 10, 0, 5, tzinfo=timezone.utc),
    )
    assert report["entry_rejection_counts"]["source_receipt_integrity_not_proven"] == 1
    assert actions == []


def test_preentry_atomic_and_inconsistent_bid_ladder_cannot_mark_or_exit() -> None:
    row = receipt()
    state, _, _ = initialized()
    snapshot = atomic(
        captured="2026-08-10T00:00:30+00:00", running_max=32.0, bid=0.50
    )
    snapshot["events"][0]["market_ladder"][0]["best_bid"] = 0.60
    next_state, report, observations, _ = run(
        state, source_state(row, reached_receipt()), snapshot,
        datetime(2026, 8, 10, 0, 5, tzinfo=timezone.utc),
    )
    observation = observations[0]
    assert observation["status"] == "NO_EVIDENCE"
    assert "atomic_event_precedes_transition_entry" in observation["reasons"]
    assert "bid_ladder_inconsistent" in observation["reasons"]
    assert report["summary"]["closed_paper_positions"] == 0
    assert report["summary"]["active_paper_positions"] == 1
    assert next_state["active_positions"]
