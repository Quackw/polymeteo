from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import gzip
import importlib.util
import json
from pathlib import Path
import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "weather_architecture_repair_shadow_v1",
    ROOT / "work/build_weather_architecture_repair_shadow_v1.py",
)
module = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(module)

NOW = datetime(2026, 8, 12, 10, 6, tzinfo=timezone.utc)


def test_generation_bound_atomic_uses_immutable_archive_after_latest_advances(tmp_path: Path) -> None:
    latest_path = tmp_path / "latest.json"
    archive_dir = tmp_path / "archive"
    archive_dir.mkdir()
    latest_path.write_text(json.dumps(atomic(generation="g2")), encoding="utf-8")
    with gzip.open(archive_dir / "g1.json.gz", "wt", encoding="utf-8") as stream:
        json.dump(atomic(generation="g1"), stream)
    selected = module.generation_bound_atomic(
        latest_path, archive_dir, authority_report(generation="g1"),
    )
    assert selected["capture_generation_id"] == "g1"


def test_generation_bound_atomic_fails_closed_without_exact_archive(tmp_path: Path) -> None:
    latest_path = tmp_path / "latest.json"
    latest_path.write_text(json.dumps(atomic(generation="g2")), encoding="utf-8")
    with pytest.raises(ValueError, match="generation-bound atomic archive unavailable"):
        module.generation_bound_atomic(
            latest_path, tmp_path / "archive", authority_report(generation="g1"),
        )


def atomic(*, generation: str = "g1", captured: str = "2026-08-12T10:05:00+00:00") -> dict:
    surfaces = []
    books = []
    for label, low, high, probability, ask in (
        ("31", 30.5, 31.5, 0.55, 0.42),
        ("32", 31.5, 32.5, 0.30, 0.08),
        ("33", 32.5, 33.5, 0.15, 0.02),
    ):
        interval = {"low": low, "high": high}
        surfaces.append({
            "bucket_label": label,
            "bucket_market_unit": int(label),
            "interval_c": interval,
            "exact_bucket_probability": probability,
        })
        shares = 1.0 / ask
        books.append({
            "side": "YES",
            "bucket_label": label,
            "bucket_market_unit": int(label),
            "bucket_interval_c": interval,
            "capture_generation_id": generation,
            "captured_at_utc": captured,
            "token_id": f"yes-{label}",
            "book_hash": f"book-{label}-{generation}",
            "best_bid": max(ask - 0.01, 0.001),
            "best_ask": ask,
            "order_min_size": 5.0,
            "asks_top": [{"price": ask, "size": 100.0}],
            "fill_1usd": {
                "fully_filled": True,
                "cost_usd": 1.0,
                "shares": shares,
                "avg_price": ask,
            },
        })
    return {
        "schema_version": "atomic_probability_passport_v1",
        "snapshot_status": "complete",
        "capture_generation_id": generation,
        "captured_at_utc": captured,
        "row_generation_mismatches": 0,
        "intraday_row_evidence_mismatches": 0,
        "safety": {
            "decision_influence": False,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
        "events": [{
            "icao": "TEST",
            "local_date": "2026-08-12",
            "event_slug": "test-aug-12",
            "market_unit": "C",
            "bucket_rule": "nearest_integer",
            "capture_generation_id": generation,
            "captured_at_utc": captured,
            "weather": {
                "source_status": "complete",
                "settlement_station": "TEST",
                "source_observed_at_utc": "2026-08-12T10:04:00+00:00",
                "official_history_running_daily_max_c": 31.0,
                "operational_running_daily_max_c": 31.0,
            },
            "probability_surface": {"status": "available", "rows": surfaces},
            "market_ladder": books,
        }],
    }


def timing(*, phase: str, verdict: str) -> dict:
    return {
        "rows": [{
            "station": "TEST",
            "local_date": "2026-08-12",
            "phase": phase,
            "fifth_layer_verdict": verdict,
            "as_of_utc": "2026-08-12T10:04:30+00:00",
        }]
    }


def authority_row(
    *, generation: str = "g1", authorized: float = 31.0,
    operational: float = 31.0, verdict: str = "GREEN",
) -> dict:
    return {
        "station": "TEST",
        "local_date": "2026-08-12",
        "event_slug": "test-aug-12",
        "capture_generation_id": generation,
        "verdict": verdict,
        "new_positive_paper_entry_allowed": verdict == "GREEN",
        "source_authority": {
            "basis": "wu_intraday_settlement_station",
            "authorized_max_c": authorized,
            "operational_max_c": operational,
            "intraday_status": "PROVEN" if verdict == "GREEN" else "NO_EVIDENCE",
            "intraday_reason": "intraday_settlement_station_observation_causal_and_fresh",
            "source_conflict": False,
            "potential_stale_source_conflict": False,
            "operational_only_source_controls_probability_surface": False,
        },
    }


def authority_report(
    *, generation: str = "g1", row: dict | None = None,
    generated: str = "2026-08-12T10:05:30+00:00",
) -> dict:
    return {
        "schema_version": module.SOURCE_AUTHORITY_SCHEMA,
        "capture_generation_id": generation,
        "generated_at_utc": generated,
        "rows": [row or authority_row(generation=generation)],
        "safety": dict(module.SAFETY),
    }


def test_initialize_excludes_current_snapshot_and_first_cycle_does_not_backfill() -> None:
    baseline = atomic(generation="g0", captured="2026-08-12T10:00:00+00:00")
    state = module.initialize_state(baseline, datetime(2026, 8, 12, 10, 1, tzinfo=timezone.utc))
    next_state, report, rows = module.process_cycle(
        baseline, timing(phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_CONTINUES"),
        authority_report(
            generation="g0", row=authority_row(generation="g0"),
            generated="2026-08-12T10:00:30+00:00",
        ),
        state, reference=datetime(2026, 8, 12, 10, 1, 30, tzinfo=timezone.utc),
    )
    assert rows == []
    assert report["new_observation_count"] == 0
    assert next_state["safety"] == module.SAFETY


def test_v2_state_cannot_silently_mix_with_reached_receiver_v3() -> None:
    state = module.initialize_state(
        atomic(generation="g0", captured="2026-08-12T09:59:00+00:00"),
        datetime(2026, 8, 12, 10, 0, tzinfo=timezone.utc),
    )
    assert state["receiver_contract"] == "reached_bucket_is_separate_from_next_degree_v1"
    old_state = deepcopy(state)
    old_state["schema_version"] = "weather_architecture_repair_shadow_state_v2"
    old_state.pop("receiver_contract")
    with pytest.raises(ValueError, match="architecture repair shadow state mismatch"):
        module.process_cycle(
            atomic(), timing(phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_CONTINUES"),
            authority_report(), old_state, reference=NOW,
        )


def test_terminal_central_receiver_uses_reached_bucket_not_cheap_upper_tail() -> None:
    rows = module.event_observations(
        atomic()["events"][0],
        timing(phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"),
        "g1", reference=NOW, authority_row=authority_row(),
    )
    receiver = next(row for row in rows if row["family"] == "CENTRAL_RECEIVER")
    assert receiver["candidate"]["bucket_label"] == "31"
    assert receiver["candidate"]["bucket_label"] != "33"
    assert receiver["monetary_permission"] is False


def test_manila_like_reached_receiver_is_not_replaced_by_higher_ranked_next_degree() -> None:
    snapshot = atomic()
    event = snapshot["events"][0]
    event["probability_surface"]["rows"][0]["exact_bucket_probability"] = 0.20
    event["probability_surface"]["rows"][1]["exact_bucket_probability"] = 0.60
    reached_book = event["market_ladder"][0]
    reached_book.update({
        "best_bid": 0.05,
        "best_ask": 0.06,
        "asks_top": [{"price": 0.06, "size": 100.0}],
        "fill_1usd": {
            "fully_filled": True,
            "cost_usd": 1.0,
            "shares": 1.0 / 0.06,
            "avg_price": 0.06,
        },
    })
    rows = module.event_observations(
        event,
        timing(phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_LIMITED"),
        "g1", reference=NOW, authority_row=authority_row(),
    )
    legacy_receiver = next(row for row in rows if row["family"] == "CENTRAL_RECEIVER")
    reached = next(row for row in rows if row["family"] == "REACHED_BUCKET_RECEIVER")
    overshoot = next(row for row in rows if row["family"] == "CONDITIONAL_OVERSHOOT")

    assert legacy_receiver["candidate"]["bucket_label"] == "32"
    assert legacy_receiver["status"] == "NO_EVIDENCE"
    assert "receiver_timing_direction_not_proven" in legacy_receiver["reasons"]
    assert reached["candidate"]["bucket_label"] == "31"
    assert reached["candidate"]["bucket_label"] != legacy_receiver["candidate"]["bucket_label"]
    assert reached["execution_receipt"]["average_ask"] == pytest.approx(0.06)
    assert reached["status"] == "PROVEN"
    assert "receiver_timing_direction_not_proven" not in reached["reasons"]
    assert reached["timing_direction_is_diagnostic_only"] is True
    assert reached["next_native_bucket"]["bucket_label"] == "32"
    assert reached["reached_bucket_probability_given_snapshot"] == pytest.approx(0.20)
    assert reached["one_more_or_hotter_probability_given_snapshot"] == pytest.approx(0.75)
    assert reached["monetary_permission"] is False
    assert overshoot["candidate"]["bucket_label"] == "32"
    assert overshoot["status"] == "NO_EVIDENCE"
    assert "causal_heating_not_proven" in overshoot["reasons"]


def test_conditional_overshoot_requires_causal_heating_and_reports_tail_probability() -> None:
    heating_rows = module.event_observations(
        atomic()["events"][0],
        timing(phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_CONTINUES"),
        "g1", reference=NOW, authority_row=authority_row(),
    )
    overshoot = next(row for row in heating_rows if row["family"] == "CONDITIONAL_OVERSHOOT")
    assert overshoot["candidate"]["bucket_label"] == "32"
    assert overshoot["one_more_or_hotter_probability_given_snapshot"] == pytest.approx(0.45)
    assert "causal_heating_not_proven" not in overshoot["reasons"]

    cooling_rows = module.event_observations(
        atomic()["events"][0],
        timing(phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"),
        "g1", reference=NOW, authority_row=authority_row(),
    )
    cooling = next(row for row in cooling_rows if row["family"] == "CONDITIONAL_OVERSHOOT")
    assert cooling["status"] == "NO_EVIDENCE"
    assert "causal_heating_not_proven" in cooling["reasons"]


def test_adaptive_minimum_is_separate_from_failed_one_dollar_control() -> None:
    snapshot = atomic()
    receiver_book = snapshot["events"][0]["market_ladder"][0]
    assert receiver_book["fill_1usd"]["shares"] < receiver_book["order_min_size"]
    rows = module.event_observations(
        snapshot["events"][0],
        timing(phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"),
        "g1", reference=NOW, authority_row=authority_row(),
    )
    fixed = next(row for row in rows if row["family"] == "CENTRAL_RECEIVER")
    adaptive = next(row for row in rows if row["family"] == "ADAPTIVE_MINIMUM_RECEIVER")
    assert "fixed_one_dollar_order_minimum_not_met" in fixed["reasons"]
    assert adaptive["execution_receipt"]["requested_shares"] == 5.0
    assert adaptive["execution_receipt"]["entry_total_cost_usd"] < 5.0
    assert adaptive["status"] == "PROVEN"
    assert adaptive["fixed_one_dollar_control_unchanged"] is True


def test_station_substitution_fails_closed_while_fast_clock_is_diagnostic_only() -> None:
    snapshot = atomic()
    event = snapshot["events"][0]
    event["weather"]["settlement_station"] = "FAKE"
    event["weather"]["source_observed_at_utc"] = "2026-08-12T10:05:30+00:00"
    rows = module.event_observations(
        event, timing(phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_CONTINUES"),
        "g1", reference=NOW, authority_row=authority_row(),
    )
    assert all(row["status"] == "NO_EVIDENCE" for row in rows)
    assert all(any(reason.startswith("settlement_station_mismatch") for reason in row["reasons"]) for row in rows)
    assert all("source_clock_noncausal" not in row["reasons"] for row in rows)
    assert all(row["fast_source_decision_influence"] is False for row in rows)


def test_same_generation_is_idempotent_and_five_families_are_non_monetary() -> None:
    state = module.initialize_state(
        atomic(generation="g0", captured="2026-08-12T09:59:00+00:00"),
        datetime(2026, 8, 12, 10, 0, tzinfo=timezone.utc),
    )
    state, report, first = module.process_cycle(
        atomic(), timing(phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_CONTINUES"),
        authority_report(), state, reference=NOW,
    )
    assert len(first) == 5
    assert {row["family"] for row in first} == set(module.FAMILIES)
    assert all(row["decision_influence"] is False and row["orders_sent"] is False for row in first)
    _, second_report, second = module.process_cycle(
        deepcopy(atomic()), timing(phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_CONTINUES"),
        authority_report(), state, reference=datetime(2026, 8, 12, 10, 7, tzinfo=timezone.utc),
    )
    assert second == []
    assert second_report["new_observation_count"] == 0
    assert report["safety"] == module.SAFETY


def test_operational_reached_bucket_is_visible_executable_but_never_proven() -> None:
    snapshot = atomic()
    snapshot["events"][0]["market_ladder"][0]["order_min_size"] = 2.0
    rows = module.event_observations(
        snapshot["events"][0],
        timing(phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_CONTINUES"),
        "g1", reference=NOW, authority_row=authority_row(),
    )
    diagnostic = next(
        row for row in rows
        if row["family"] == "OPERATIONAL_REACHED_BUCKET_DIAGNOSTIC"
    )

    assert diagnostic["diagnostic_status"] == "OBSERVED_EXECUTABLE"
    assert diagnostic["priority_hint_for_next_settlement_receipt"] is True
    assert diagnostic["status"] == "NO_EVIDENCE"
    assert diagnostic["probability_authority"] is False
    assert diagnostic["monetary_permission"] is False
    assert diagnostic["decision_influence"] is False


def test_v3_to_v4_migration_preserves_boundary_and_seen_evidence() -> None:
    old = module.initialize_state(
        atomic(generation="g0", captured="2026-08-12T09:59:00+00:00"),
        datetime(2026, 8, 12, 10, 0, tzinfo=timezone.utc),
    )
    old["schema_version"] = "weather_architecture_repair_shadow_state_v3"
    old.pop("operational_diagnostic_contract")
    old["seen_observation_ids"] = ["old-a", "old-b"]
    boundary = old["activation_boundary_utc"]

    migrated = module.migrate_operational_diagnostic_state(
        old, reference=NOW,
    )

    assert migrated["schema_version"] == module.STATE_SCHEMA
    assert migrated["activation_boundary_utc"] == boundary
    assert migrated["seen_observation_ids"] == ["old-a", "old-b"]
    assert migrated["operational_diagnostic_boundary_utc"] == NOW.isoformat()


def test_hot_observation_id_index_is_bounded_without_losing_new_generation_ids() -> None:
    state = module.initialize_state(
        atomic(generation="g0", captured="2026-08-12T09:59:00+00:00"),
        datetime(2026, 8, 12, 10, 0, tzinfo=timezone.utc),
    )
    state["seen_observation_ids"] = [
        f"historical-{index:05d}"
        for index in range(module.MAX_HOT_OBSERVATION_IDS + 10)
    ]
    next_state, _, rows = module.process_cycle(
        atomic(), timing(phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_CONTINUES"),
        authority_report(), state, reference=NOW,
    )
    assert len(rows) == 5
    assert len(next_state["seen_observation_ids"]) == module.MAX_HOT_OBSERVATION_IDS
    assert all(row["observation_id"] in next_state["seen_observation_ids"] for row in rows)
    assert "historical-00000" not in next_state["seen_observation_ids"]


def test_invalid_seen_observation_index_fails_closed() -> None:
    state = module.initialize_state(
        atomic(generation="g0", captured="2026-08-12T09:59:00+00:00"),
        datetime(2026, 8, 12, 10, 0, tzinfo=timezone.utc),
    )
    state["seen_observation_ids"] = ["valid", 7]
    with pytest.raises(ValueError, match="seen observation ids mismatch"):
        module.process_cycle(
            atomic(), timing(phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_CONTINUES"),
            authority_report(), state, reference=NOW,
        )


def test_missing_timing_blocks_authoritative_hypotheses_and_keeps_fast_diagnostic_non_monetary() -> None:
    rows = module.event_observations(
        atomic()["events"][0], {"rows": []}, "g1", reference=NOW,
        authority_row=authority_row(),
    )
    assert len(rows) == 5
    assert all(row["status"] == "NO_EVIDENCE" for row in rows)
    assert all(
        "exact_station_date_timing_missing_or_duplicate" in row["reasons"]
        for row in rows
        if row["family"] != "OPERATIONAL_REACHED_BUCKET_DIAGNOSTIC"
    )
    diagnostic = next(
        row for row in rows
        if row["family"] == "OPERATIONAL_REACHED_BUCKET_DIAGNOSTIC"
    )
    assert "operational_indicator_not_authorized_for_bucket_selection" in diagnostic["reasons"]


def test_missing_settlement_station_evidence_and_invalid_unit_fail_closed() -> None:
    event = atomic()["events"][0]
    event["weather"].pop("settlement_station")
    event["market_unit"] = "K"
    rows = module.event_observations(
        event, timing(phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"),
        "g1", reference=NOW, authority_row=authority_row(),
    )
    assert all("settlement_station_evidence_missing" in row["reasons"] for row in rows)
    assert all("market_unit_missing_or_invalid" in row["reasons"] for row in rows)


def test_stale_atomic_and_generation_mismatch_are_rejected_before_state_write() -> None:
    baseline = atomic(generation="g0", captured="2026-08-12T09:59:00+00:00")
    state = module.initialize_state(baseline, datetime(2026, 8, 12, 10, 0, tzinfo=timezone.utc))
    stale = atomic(captured="2026-08-12T09:40:00+00:00")
    with pytest.raises(ValueError, match="atomic snapshot stale"):
        module.process_cycle(
            stale, timing(phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_CONTINUES"),
            authority_report(), state, reference=NOW,
        )
    mismatch = atomic()
    mismatch["row_generation_mismatches"] = 1
    with pytest.raises(ValueError, match="row generation mismatch"):
        module.process_cycle(
            mismatch, timing(phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_CONTINUES"),
            authority_report(), state, reference=NOW,
        )


def test_adaptive_minimum_above_five_dollars_never_becomes_proven() -> None:
    snapshot = atomic()
    receiver_book = snapshot["events"][0]["market_ladder"][0]
    receiver_book["order_min_size"] = 20.0
    rows = module.event_observations(
        snapshot["events"][0],
        timing(phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"),
        "g1", reference=NOW, authority_row=authority_row(),
    )
    adaptive = next(row for row in rows if row["family"] == "ADAPTIVE_MINIMUM_RECEIVER")
    assert adaptive["status"] == "NO_EVIDENCE"
    assert "adaptive_cash_above_cap" in adaptive["reasons"]
    assert adaptive["monetary_permission"] is False


def test_settlement_authority_selects_bucket_and_fast_high_is_diagnostic_only() -> None:
    snapshot = atomic()
    snapshot["events"][0]["weather"]["official_history_running_daily_max_c"] = 32.0
    snapshot["events"][0]["weather"]["operational_running_daily_max_c"] = 32.0
    rows = module.event_observations(
        snapshot["events"][0],
        timing(phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"),
        "g1", reference=NOW,
        authority_row=authority_row(authorized=31.0, operational=32.0),
    )
    receiver = next(row for row in rows if row["family"] == "CENTRAL_RECEIVER")
    assert receiver["candidate"]["bucket_label"] == "31"
    assert receiver["settlement_authorized_max_c"] == 31.0
    assert receiver["operational_indicator_max_c"] == 32.0
    assert receiver["fast_source_decision_influence"] is False


def test_warsaw_like_conflict_never_becomes_proven_even_with_a_book() -> None:
    row = authority_row(authorized=31.0, operational=32.0, verdict="BROKEN")
    row["source_authority"]["source_conflict"] = True
    row["source_authority"]["operational_only_source_controls_probability_surface"] = True
    rows = module.event_observations(
        atomic()["events"][0],
        timing(phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED"),
        "g1", reference=NOW, authority_row=row,
    )
    assert all(item["status"] == "NO_EVIDENCE" for item in rows)
    assert all("source_authority_not_green:BROKEN" in item["reasons"] for item in rows)
    assert all("settlement_operational_source_conflict" in item["reasons"] for item in rows)
    assert all(
        "operational_only_source_controls_probability_surface" in item["reasons"]
        for item in rows
    )


def test_stale_settlement_receipt_blocks_probability_proof() -> None:
    row = authority_row(authorized=31.0, operational=32.0, verdict="NO_EVIDENCE")
    row["source_authority"]["authorized_max_c"] = None
    row["source_authority"]["potential_stale_source_conflict"] = True
    rows = module.event_observations(
        atomic()["events"][0],
        timing(phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_CONTINUES"),
        "g1", reference=NOW, authority_row=row,
    )
    assert all(item["status"] == "NO_EVIDENCE" for item in rows)
    assert all(
        item["candidate"] == {}
        for item in rows
        if item["family"] != "OPERATIONAL_REACHED_BUCKET_DIAGNOSTIC"
    )
    diagnostic = next(
        item for item in rows
        if item["family"] == "OPERATIONAL_REACHED_BUCKET_DIAGNOSTIC"
    )
    assert diagnostic["status"] == "NO_EVIDENCE"
    assert diagnostic["operational_indicator_only"] is True
    assert diagnostic["probability_authority"] is False
    assert diagnostic["monetary_permission"] is False
    assert all("settlement_authorized_max_missing" in item["reasons"] for item in rows)
    assert all("settlement_receipt_stale_conflict" in item["reasons"] for item in rows)


def test_process_cycle_rejects_stale_or_cross_generation_authority_report() -> None:
    state = module.initialize_state(
        atomic(generation="g0", captured="2026-08-12T09:59:00+00:00"),
        datetime(2026, 8, 12, 10, 0, tzinfo=timezone.utc),
    )
    wrong = authority_report(generation="other")
    with pytest.raises(ValueError, match="source authority generation mismatch"):
        module.process_cycle(
            atomic(), timing(phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_CONTINUES"),
            wrong, state, reference=NOW,
        )
    stale = authority_report(generated="2026-08-12T09:54:00+00:00")
    with pytest.raises(ValueError, match="source authority clock invalid"):
        module.process_cycle(
            atomic(), timing(phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_CONTINUES"),
            stale, state, reference=NOW,
        )
