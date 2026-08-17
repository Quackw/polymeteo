from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path

import pytest

import work.build_weather_reprice_strategy_lab_v1 as module


def test_json_io_preserves_canonical_pretty_bytes_without_materializing_text(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state.json"
    value = {"z": [1, {"city": "Київ"}], "a": {"safe": True}}

    module.atomic_json(path, value)

    assert module.read_json(path) == value
    assert not (tmp_path / ".state.json.incoming").exists()
    assert path.read_text(encoding="utf-8") == (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    )


def test_atomic_json_reuses_one_stale_incoming_file(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    incoming = tmp_path / ".state.json.incoming"
    incoming.write_text("partial prior timeout", encoding="utf-8")

    module.atomic_json(path, {"cycle": 2, "paper_only": True})

    assert module.read_json(path) == {"cycle": 2, "paper_only": True}
    assert not incoming.exists()


def test_hot_state_migration_archives_terminal_evaluations_and_preserves_report(
    tmp_path: Path,
) -> None:
    state, cfg, _ = initialized()
    state["pending_triggers"] = {"pending": {"trigger_id": "pending"}}
    state["evaluations_by_trigger_id"] = {
        "terminal": {
            "schema_version": module.EVALUATION_SCHEMA,
            "evaluation_id": "terminal",
            "status": "REJECTED_FINAL",
            "reasons": ["not_executable"],
            "evaluated_at_utc": "2026-08-10T00:01:00+00:00",
            **module.SAFETY,
        },
        "pending": {
            "schema_version": module.EVALUATION_SCHEMA,
            "evaluation_id": "pending",
            "status": "OBSERVATION_ONLY",
            "reasons": ["book_temporarily_missing"],
            "evaluated_at_utc": "2026-08-10T00:02:00+00:00",
            **module.SAFETY,
        },
    }
    # Reproduce a legacy state that predates bounded hot storage.
    for key in (
        "hot_state_epoch", "hot_state_migrated_at_utc",
        "evaluation_summary", "evaluation_archive_outbox",
        "evaluation_archive_committed_count",
    ):
        state.pop(key, None)
    before = module.build_report(state, cfg, reference=BASE)

    migrated, rows = module.migrate_hot_state(state, reference=BASE)
    after = module.build_report(migrated, cfg, reference=BASE)

    assert set(migrated["evaluations_by_trigger_id"]) == {"pending"}
    assert [row["evaluation_id"] for row in rows] == ["terminal"]
    assert migrated["evaluation_summary"] == {
        "archived_unique_triggers": 1,
        "status_counts": {"REJECTED_FINAL": 1},
        "rejection_counts": {"not_executable": 1},
    }
    assert after["summary"]["evaluated_triggers"] == before["summary"]["evaluated_triggers"]
    assert after["rejection_counts"] == before["rejection_counts"]

    archive = tmp_path / "evaluation_archive.sqlite3"
    assert module.commit_evaluation_archive(archive, rows) == 1
    assert module.commit_evaluation_archive(archive, rows) == 0
    assert module.evaluation_archive_count(archive) == 1
    assert module.read_archived_evaluation(archive, "terminal") == rows[0]["payload"]


def test_evaluation_archive_rejects_conflicting_same_id(tmp_path: Path) -> None:
    first = module._evaluation_archive_record("e1", {
        "evaluation_id": "e1",
        "status": "REJECTED_FINAL",
        "reasons": ["first"],
    })
    second = module._evaluation_archive_record("e1", {
        "evaluation_id": "e1",
        "status": "REJECTED_FINAL",
        "reasons": ["different"],
    })
    archive = tmp_path / "evaluation_archive.sqlite3"
    module.commit_evaluation_archive(archive, [first])

    with pytest.raises(ValueError, match="conflicting identity"):
        module.commit_evaluation_archive(archive, [second])


def test_explicit_archive_gap_accounts_for_missing_historical_payloads(tmp_path: Path) -> None:
    archive = tmp_path / "evaluation_archive.sqlite3"
    rows = [
        module._evaluation_archive_record(f"e{index}", {
            "evaluation_id": f"e{index}",
            "status": "REJECTED_FINAL",
            "reasons": ["historical"],
        })
        for index in range(2)
    ]
    module.commit_evaluation_archive(archive, rows)
    state = {
        "evaluation_summary": {
            "archived_unique_triggers": 5,
            "status_counts": {"REJECTED_FINAL": 5},
            "rejection_counts": {"historical": 5},
        },
        "evaluation_archive_outbox": [],
        "active_positions": {"active": {"pnl": 1}},
        "closed_positions": {"closed": {"pnl": 2}},
    }
    before_active = json.dumps(state["active_positions"], sort_keys=True)
    before_closed = json.dumps(state["closed_positions"], sort_keys=True)
    source = tmp_path / "recovered.sqlite3"
    source.write_bytes(archive.read_bytes())

    repaired = module.adopt_evaluation_archive_gap(
        state, archive, reference=BASE,
        reason="historical_sqlite_removed_during_runtime_cleanup",
        source_artifact=str(source), source_sha256=module.sha256_file(source),
    )

    assert module.validate_evaluation_archive_accounting(archive, repaired) == 2
    receipt = repaired["evaluation_archive_gap_receipt"]
    assert receipt["missing_payload_count"] == 3
    assert receipt["status"] == "NO_EVIDENCE_HISTORICAL_PAYLOAD_GAP"
    assert repaired["evaluation_archive_committed_count"] == 2
    assert json.dumps(repaired["active_positions"], sort_keys=True) == before_active
    assert json.dumps(repaired["closed_positions"], sort_keys=True) == before_closed


def test_archive_gap_never_hides_a_new_physical_count_mismatch(tmp_path: Path) -> None:
    archive = tmp_path / "evaluation_archive.sqlite3"
    row = module._evaluation_archive_record("e1", {
        "evaluation_id": "e1", "status": "REJECTED_FINAL", "reasons": [],
    })
    module.commit_evaluation_archive(archive, [row])
    source = tmp_path / "source.sqlite3"
    source.write_bytes(archive.read_bytes())
    state = module.adopt_evaluation_archive_gap(
        {"evaluation_summary": {"archived_unique_triggers": 2}, "evaluation_archive_outbox": []},
        archive, reference=BASE, reason="known_historical_gap",
        source_artifact=str(source), source_sha256=module.sha256_file(source),
    )
    state["evaluation_summary"]["archived_unique_triggers"] = 3

    with pytest.raises(ValueError, match="physical ids plus explicit gap"):
        module.validate_evaluation_archive_accounting(archive, state)


BASE = datetime(2026, 8, 10, 0, 0, tzinfo=timezone.utc)


def contract() -> tuple[dict, str]:
    value = json.loads(
        (module.ROOT / "config/weather_reprice_strategy_lab_v1.json").read_text()
    )
    return value, module.sha256_json(value)


def quote(
    label: str, probability: float, ask: float, *, bid: float | None = None,
    interval: tuple[float | None, float | None] | None = None,
    token: str | None = None, generation: str = "g0", captured: str = "2026-08-10T00:00:00+00:00",
) -> tuple[dict, dict]:
    bid = ask - 0.01 if bid is None else bid
    shares = 1.0 / ask
    interval = interval or (float(label) - 0.5, float(label) + 0.5)
    surface = {
        "bucket_label": label,
        "bucket_market_unit": float(label),
        "interval_c": {"low": interval[0], "high": interval[1]},
        "probability": probability,
    }
    book = {
        "present": True,
        "fetch_status": "ok",
        "capture_generation_id": generation,
        "captured_at_utc": captured,
        "side": "YES",
        "bucket_label": label,
        "bucket_market_unit": float(label),
        "bucket_interval_c": {"low": interval[0], "high": interval[1]},
        "token_id": token or f"yes-{label}",
        "book_hash": f"book-{label}-{generation}",
        "best_ask": ask,
        "best_bid": bid,
        "spread": ask - bid,
        "asks_top": [{"price": ask, "size": 1000.0}],
        "bids_top": [{"price": bid, "size": 1000.0}],
        "ask_depth_usd": 100.0,
        "bid_depth_usd": 100.0,
        "fill_1usd": {
            "fully_filled": True,
            "cost_usd": 1.0,
            "avg_price": ask,
            "shares": shares,
        },
        "order_min_size": 5.0,
    }
    return surface, book


def atomic(
    *, generation: str = "g0", captured: str = "2026-08-10T00:00:00+00:00",
    running_max: float = 30.0, cycle: str = "2026-08-09T18:00:00+00:00",
    mean: float = 31.0, probabilities: tuple[float, float, float] = (0.10, 0.30, 0.20),
    bids: dict[str, float] | None = None,
) -> dict:
    surfaces: list[dict] = []
    books: list[dict] = []
    for label, probability, ask in zip(("30", "31", "32"), probabilities, (0.10, 0.05, 0.10)):
        surface, book = quote(
            label, probability, ask, bid=(bids or {}).get(label),
            generation=generation, captured=captured,
        )
        surfaces.append(surface)
        books.append(book)
    return {
        "schema_version": "atomic_probability_passport_v1",
        "snapshot_status": "complete",
        "capture_generation_id": generation,
        "captured_at_utc": captured,
        "row_generation_mismatches": 0,
        "intraday_row_evidence_mismatches": 0,
        "safety": {
            "paper_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
        "events": [{
            "icao": "RPLL",
            "city": "Manila",
            "local_date": "2026-08-10",
            "event_slug": "manila-aug-10",
            "market_unit": "C",
            "bucket_rule": "nearest_integer",
            "capture_generation_id": generation,
            "captured_at_utc": captured,
            "source_status": "complete",
            "probability_formula_version": "market_interval_exact_run_calibrated_normal_v3",
            "model": {
                "values_c": [mean - 0.1, mean + 0.1],
                "forecast_mean_c": mean,
                "forecast_models": ["ifs", "aifs"],
                "forecast_run_provenance": {
                    "ifs": {"cycle_utc": cycle, "coverage_status": "full_day"},
                    "aifs": {"cycle_utc": cycle, "coverage_status": "full_day"},
                },
                "calibration_sample_size": 24,
                "calibration_compatibility": {"status": "PROVEN"},
            },
            "weather": {
                "date_aligned": True,
                "operational_running_daily_max_c": running_max,
                "source_observed_at_utc": captured,
            },
            "probability_surface": {"status": "available", "rows": surfaces},
            "market_ladder": books,
        }],
    }


def set_yes_book(snapshot: dict, label: str, ask: float, bid: float | None = None) -> None:
    bid = ask - 0.01 if bid is None else bid
    for row in snapshot["events"][0]["market_ladder"]:
        if row["side"] == "YES" and row["bucket_label"] == label:
            row.update({
                "best_ask": ask,
                "best_bid": bid,
                "spread": ask - bid,
                "asks_top": [{"price": ask, "size": 1000.0}],
                "bids_top": [{"price": bid, "size": 1000.0}],
                "fill_1usd": {
                    "fully_filled": True,
                    "cost_usd": 1.0,
                    "avg_price": ask,
                    "shares": 1.0 / ask,
                },
            })
            return
    raise AssertionError(f"missing YES book {label}")


def timing(
    *, generated: str = "2026-08-10T00:00:00+00:00",
    phase: str = "BEFORE_EXPECTED_WINDOW", verdict: str = "HEATING_CONTINUES",
) -> dict:
    return {
        "schema_version": "peak_timing_shadow_state_v2",
        "generated_at_utc": generated,
        "rows": [{
            "station": "RPLL",
            "local_date": "2026-08-10",
            "as_of_utc": generated,
            "phase": phase,
            "fifth_layer_verdict": verdict,
        }],
    }


def source_authority(snapshot: dict) -> dict:
    event = snapshot["events"][0]
    return {
        "schema_version": module.SOURCE_AUTHORITY_SCHEMA,
        "generated_at_utc": snapshot["captured_at_utc"],
        "capture_generation_id": snapshot["capture_generation_id"],
        "rows": [{
            "station": event["icao"],
            "local_date": event["local_date"],
            "event_slug": event["event_slug"],
            "capture_generation_id": snapshot["capture_generation_id"],
            "verdict": "GREEN",
            "new_positive_paper_entry_allowed": True,
            "source_authority": {
                "basis": "settlement_authorized_intraday_receipt",
                "authorized_max_c": event["weather"][
                    "operational_running_daily_max_c"
                ],
                "operational_max_c": event["weather"][
                    "operational_running_daily_max_c"
                ],
                "source_conflict": False,
                "potential_stale_source_conflict": False,
                "operational_only_source_controls_probability_surface": False,
            },
        }],
        "safety": dict(module.SAFETY),
    }


def initialized(
    snapshot: dict | None = None, timing_state: dict | None = None, *,
    enforce_family_dispositions: bool = False,
) -> tuple[dict, dict, str]:
    cfg, digest = contract()
    state = module.initialize_state(
        snapshot or atomic(), timing_state or timing(), digest, reference=BASE,
    )
    # Most tests below prove the pre-cycle-2 strategy mechanics in isolation.
    # Keep those fixtures in the legacy comparison cohort; dedicated tests
    # explicitly enable the prospective disposition boundary.
    if not enforce_family_dispositions:
        state["family_disposition_boundary_utc"] = "2099-01-01T00:00:00+00:00"
    return state, cfg, digest


def run(
    state: dict, snapshot: dict, timing_state: dict, reference: datetime,
    settlements: dict | None = None,
) -> tuple[dict, dict, list[dict], list[dict]]:
    cfg, digest = contract()
    return module.process_cycle(
        atomic=snapshot,
        timing=timing_state,
        source_authority=source_authority(snapshot),
        settlements=settlements or {},
        state=state,
        contract=cfg,
        contract_sha256=digest,
        reference=reference,
    )


def lanes(state: dict, family: str) -> list[dict]:
    return [row for row in state["active_positions"].values() if row["signal_family"] == family]


def evaluation_rows(state: dict) -> list[dict]:
    return [
        *state["evaluations_by_trigger_id"].values(),
        *(
            row["payload"]
            for row in state.get("evaluation_archive_outbox") or []
        ),
    ]


def test_contract_freezes_eleven_signals_crossed_with_five_exit_policies() -> None:
    cfg, _ = contract()
    assert tuple(sorted(cfg["signal_families"])) == module.SIGNAL_FAMILIES
    assert tuple(cfg["exit_policies"]) == module.EXIT_POLICIES
    assert len(module.SIGNAL_FAMILIES) * len(module.EXIT_POLICIES) == 55
    assert cfg["safety"] == module.SAFETY


def test_entry_integrity_migration_preserves_all_existing_paper_evidence() -> None:
    state, _, _ = initialized()
    state["active_positions"] = {"a": {"position_id": "a", "status": "ACTIVE"}}
    state["closed_positions"] = {"c": {"position_id": "c", "status": "CLOSED_OFFICIAL"}}
    for key in (
        "entry_integrity_epoch", "entry_integrity_boundary_utc",
        "source_authority_contract", "coherent_exposure_contract",
    ):
        state.pop(key, None)

    migrated = module.migrate_entry_integrity_state(state, reference=BASE)

    assert migrated["active_positions"] == state["active_positions"]
    assert migrated["closed_positions"] == state["closed_positions"]
    assert migrated["entry_integrity_epoch"] == module.ENTRY_INTEGRITY_EPOCH
    assert migrated["source_authority_contract"] == module.SOURCE_AUTHORITY_CONTRACT
    assert migrated["coherent_exposure_contract"] == module.COHERENT_EXPOSURE_CONTRACT


def test_cycle4_boundary_preserves_positions_and_supersedes_pending_without_replay() -> None:
    state, cfg, digest = initialized()
    active = {"a": {"position_id": "a", "status": "ACTIVE", "entry_total_cost_usd": 1.0}}
    closed = {"c": {"position_id": "c", "status": "CLOSED_OFFICIAL"}}
    state["active_positions"] = deepcopy(active)
    state["closed_positions"] = deepcopy(closed)
    state["pending_triggers"] = {
        "pending-1": {
            "trigger_id": "pending-1",
            "signal_family": "PEAK_TRANSITION",
            "station": "RPLL",
            "local_date": "2026-08-10",
            "event_slug": "weather-rpll-2026-08-10",
        },
    }
    state["evaluations_by_trigger_id"] = {
        "pending-1": {
            "schema_version": module.EVALUATION_SCHEMA,
            "evaluation_id": "pending-1",
            "status": "OBSERVATION_ONLY",
            "reasons": ["book_temporarily_missing"],
            "evaluated_at_utc": BASE.isoformat(),
            **module.SAFETY,
        },
    }
    boundary_at = datetime(2026, 8, 10, 1, 0, tzinfo=timezone.utc)
    boundary_atomic = atomic(
        generation="g-boundary", captured="2026-08-10T01:00:00+00:00",
    )
    next_state, receipt = module.migrate_cycle_boundary_state(
        state, boundary_atomic, timing(), digest, "cycle4", reference=boundary_at,
    )

    assert next_state["active_positions"] == active
    assert next_state["closed_positions"] == closed
    assert next_state["current_cycle_id"] == "cycle4"
    assert next_state["pending_triggers"] == {}
    assert next_state["evaluations_by_trigger_id"] == {}
    assert "pending-1" in next_state["seen_signal_trigger_ids"]
    assert next_state["evaluation_archive_outbox"][0]["payload"]["reasons"] == [
        "book_temporarily_missing", "superseded_by_cycle_boundary",
    ]
    module.validate_cycle_boundary_receipt(receipt)
    assert receipt["replay_allowed"] is False
    assert receipt["formulas_changed"] is False

    # The boundary generation is a baseline, not a new opportunity.
    replay_state = deepcopy(next_state)
    replay_state["active_positions"] = {}
    replay_state["closed_positions"] = {}
    clean_state, report, observations, actions = run(
        replay_state, boundary_atomic, timing(),
        datetime(2026, 8, 10, 1, 0, 30, tzinfo=timezone.utc),
    )
    assert clean_state["active_positions"] == {}
    assert observations == []
    assert actions == []
    assert report["current_cycle_id"] == "cycle4"
    assert report["summary"]["positions_by_cycle_id"] == {}


def test_cycle_boundary_receipt_is_sealed_and_cycle_id_cannot_be_reused() -> None:
    state, _, digest = initialized()
    migrated, receipt = module.migrate_cycle_boundary_state(
        state, atomic(), timing(), digest, "cycle4", reference=BASE,
    )
    tampered = dict(receipt)
    tampered["preserved_active_positions"] = 999
    with pytest.raises(ValueError, match="receipt hash mismatch"):
        module.validate_cycle_boundary_receipt(tampered)
    same, same_receipt = module.migrate_cycle_boundary_state(
        migrated, atomic(), timing(), digest, "cycle4", reference=BASE,
    )
    assert same == migrated
    assert same_receipt == receipt
    with pytest.raises(ValueError, match="cycle id already used"):
        module.migrate_cycle_boundary_state(
            migrated, atomic(), timing(), digest, "cycle3_legacy",
            reference=BASE,
        )


def test_non_green_source_authority_blocks_new_paper_entry_but_keeps_retry() -> None:
    state, cfg, digest = initialized()
    changed = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00",
        mean=31.2, probabilities=(0.10, 0.32, 0.20),
    )
    authority = source_authority(changed)
    authority["rows"][0]["verdict"] = "NO_EVIDENCE"
    authority["rows"][0]["new_positive_paper_entry_allowed"] = False
    authority["rows"][0]["source_authority"]["authorized_max_c"] = None

    next_state, _, _, actions = module.process_cycle(
        atomic=changed,
        timing=timing(generated="2026-08-10T00:04:00+00:00"),
        source_authority=authority,
        settlements={}, state=state, contract=cfg,
        contract_sha256=digest,
        reference=datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )

    assert next_state["active_positions"] == {}
    assert actions == []
    assert next_state["pending_triggers"]
    assert any(
        any(
            reason.startswith("source_authority_not_green")
            for reason in row["reasons"]
        )
        for row in next_state["evaluations_by_trigger_id"].values()
    )


def test_closeout_only_cycle5_cutoff_opens_no_new_positions_and_retires_pending() -> None:
    state, cfg, digest = initialized()
    changed = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00",
        mean=31.2, probabilities=(0.10, 0.32, 0.20),
    )
    next_state, report, _, actions = module.process_cycle(
        atomic=changed,
        timing=timing(generated="2026-08-10T00:04:00+00:00"),
        source_authority=source_authority(changed),
        settlements={}, state=state, contract=cfg,
        contract_sha256=digest,
        reference=datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
        new_entries_allowed=False,
    )
    assert next_state["active_positions"] == {}
    assert next_state["pending_triggers"] == {}
    assert actions == []
    assert next_state["entry_mode"] == "CLOSEOUT_ONLY_CYCLE5_CUTOFF"
    assert report["summary"]["entry_mode"] == "CLOSEOUT_ONLY_CYCLE5_CUTOFF"


def test_cycle2_family_disposition_migration_is_prospective_and_preserves_books() -> None:
    state, _, _ = initialized()
    for key in (
        "family_disposition_epoch", "family_disposition_boundary_utc",
        "family_dispositions_after_boundary",
        "legacy_disposition_pending_trigger_ids",
    ):
        state.pop(key, None)
    state["active_positions"] = {"a": {"position_id": "a", "status": "ACTIVE"}}
    state["closed_positions"] = {"c": {"position_id": "c", "status": "CLOSED_OFFICIAL"}}
    state["pending_triggers"] = {"p": {"trigger_id": "p"}}
    before_active = deepcopy(state["active_positions"])
    before_closed = deepcopy(state["closed_positions"])

    migrated = module.migrate_family_disposition_state(
        state, reference=datetime(2026, 8, 13, 8, 0, tzinfo=timezone.utc),
    )

    assert migrated["active_positions"] == before_active
    assert migrated["closed_positions"] == before_closed
    assert migrated["family_disposition_epoch"] == module.FAMILY_DISPOSITION_EPOCH
    assert migrated["family_disposition_boundary_utc"] == "2026-08-13T08:00:00+00:00"
    assert migrated["family_dispositions_after_boundary"] == module.FAMILY_DISPOSITIONS
    assert migrated["legacy_disposition_pending_trigger_ids"] == ["p"]


def test_quarantined_family_remains_visible_but_opens_no_new_positions() -> None:
    state, _, _ = initialized(enforce_family_dispositions=True)
    changed = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00",
        cycle="2026-08-10T00:00:00+00:00", mean=31.1,
        probabilities=(0.10, 0.31, 0.20),
    )

    next_state, report, _, actions = run(
        state, changed, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )

    assert lanes(next_state, "EARLY_RUN_MATCHED") == []
    rows = [
        row for row in evaluation_rows(next_state)
        if row.get("signal_family") == "EARLY_RUN_MATCHED"
    ]
    assert rows
    assert rows[0]["family_disposition"] == "QUARANTINE"
    assert rows[0]["status"] == "OBSERVATION_ONLY"
    assert "signal_family_quarantined_after_cycle2" in rows[0]["reasons"]
    assert not [
        row for row in actions
        if str(row.get("lane_id") or "").startswith("EARLY_RUN_MATCHED__")
    ]
    assert report["family_disposition_truth"]["EARLY_RUN_MATCHED"][
        "new_position_permission"
    ] == "BLOCKED_OBSERVATION_ONLY"


def test_primary_family_opens_only_paper_comparisons_after_boundary() -> None:
    state, _, _ = initialized(enforce_family_dispositions=True)
    state, _, _, _ = run(
        state,
        atomic(
            generation="g1", captured="2026-08-10T00:05:00+00:00",
            probabilities=(0.30, 0.30, 0.20),
        ),
        timing(
            generated="2026-08-10T00:04:00+00:00",
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    next_state, report, _, _ = run(
        state,
        atomic(
            generation="g2", captured="2026-08-10T00:10:00+00:00",
            probabilities=(0.30, 0.30, 0.20),
        ),
        timing(
            generated="2026-08-10T00:09:00+00:00",
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        datetime(2026, 8, 10, 0, 10, 30, tzinfo=timezone.utc),
    )
    rows = lanes(next_state, "PEAK_TRANSITION")
    assert len(rows) == len(module.EXIT_POLICIES)
    assert {row["family_disposition"] for row in rows} == {"PRIMARY_FORWARD"}
    assert {row["family_disposition_epoch"] for row in rows} == {
        module.FAMILY_DISPOSITION_EPOCH
    }
    operator = report["deduplicated_forward_hold_portfolio"]
    assert operator["unique_token_exposures"] == 1
    assert operator["raw_family_rows"] == 1
    assert operator["profit_proven"] is False


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("cross_bucket_price_move_minimum", 0.0, "cross-bucket move"),
        ("persistent_value_maximum_candidates", 3, "candidate limit"),
        ("persistent_value_minimum_probability", 0.0, "persistent-value floor"),
    ],
)
def test_new_architecture_thresholds_fail_closed(
    tmp_path: Path, field: str, value: float, message: str,
) -> None:
    cfg, _ = contract()
    cfg["entry"][field] = value
    path = tmp_path / "contract.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        module.read_contract(path)


def test_signal_family_migration_preserves_existing_evidence_and_sets_boundary() -> None:
    state, _, digest = initialized()
    state.pop("signal_family_epoch")
    state.pop("signal_family_expansion_boundary_utc")
    state.pop("price_recheck_expansion_boundary_utc")
    state.pop("persistent_value_expansion_boundary_utc")
    state.pop("entry_signal_set_after_boundary")
    state["contract_sha256"] = "legacy-five-family-contract"
    state["active_positions"] = {
        "old": {
            "position_id": "old",
            "signal_family": "HEATING_MOMENTUM",
            "exit_policy": "REPRICE_TP25",
            "status": "ACTIVE",
        }
    }
    before = deepcopy(state["active_positions"])
    migrated = module.migrate_signal_family_state(
        state, digest,
        reference=datetime(2026, 8, 10, 2, 0, tzinfo=timezone.utc),
    )
    assert migrated["active_positions"] == before
    assert migrated["contract_sha256"] == digest
    assert migrated["entry_signal_set_after_boundary"] == list(module.SIGNAL_FAMILIES)
    assert migrated["signal_family_expansion_boundary_utc"] == "2026-08-10T02:00:00+00:00"
    assert migrated["price_recheck_expansion_boundary_utc"] == "2026-08-10T02:00:00+00:00"
    assert migrated["persistent_value_expansion_boundary_utc"] == "2026-08-10T02:00:00+00:00"


def test_v3_signal_state_migrates_price_recheck_prospectively() -> None:
    state, _, digest = initialized()
    state["signal_family_epoch"] = "expanded_signal_families_v3"
    state["entry_signal_set_after_boundary"] = list(
        module.PRE_PRICE_RECHECK_SIGNAL_FAMILIES
    )
    state.pop("price_recheck_expansion_boundary_utc")
    state["contract_sha256"] = "v3-contract"
    migrated = module.migrate_signal_family_state(
        state, digest,
        reference=datetime(2026, 8, 10, 3, 0, tzinfo=timezone.utc),
    )
    assert migrated["signal_family_epoch"] == "persistent_value_signal_family_v5"
    assert migrated["entry_signal_set_after_boundary"] == list(module.SIGNAL_FAMILIES)
    assert migrated["price_recheck_expansion_boundary_utc"] == "2026-08-10T03:00:00+00:00"
    assert migrated["persistent_value_expansion_boundary_utc"] == "2026-08-10T03:00:00+00:00"


def test_v4_signal_state_migrates_persistent_value_without_reclassifying_old_books() -> None:
    state, _, digest = initialized()
    state["signal_family_epoch"] = "price_recheck_signal_family_v4"
    state["entry_signal_set_after_boundary"] = list(
        module.PRE_PERSISTENT_VALUE_SIGNAL_FAMILIES
    )
    state.pop("persistent_value_expansion_boundary_utc")
    state["contract_sha256"] = "v4-contract"
    old_price_boundary = state["price_recheck_expansion_boundary_utc"]
    migrated = module.migrate_signal_family_state(
        state, digest,
        reference=datetime(2026, 8, 10, 4, 0, tzinfo=timezone.utc),
    )
    assert migrated["signal_family_epoch"] == "persistent_value_signal_family_v5"
    assert migrated["price_recheck_expansion_boundary_utc"] == old_price_boundary
    assert migrated["persistent_value_expansion_boundary_utc"] == "2026-08-10T04:00:00+00:00"


def test_new_signal_families_do_not_backfill_preboundary_atomic_generation() -> None:
    state, _, digest = initialized()
    state.pop("signal_family_epoch")
    state.pop("signal_family_expansion_boundary_utc")
    state.pop("entry_signal_set_after_boundary")
    state["contract_sha256"] = "legacy-five-family-contract"
    state = module.migrate_signal_family_state(
        state, digest,
        reference=datetime(2026, 8, 10, 1, 0, tzinfo=timezone.utc),
    )
    state["known_timing_state"] = module._compact_timing_state(
        timing(generated="2026-08-10T00:59:00+00:00")
    )
    preboundary = atomic(
        generation="g1", captured="2026-08-10T00:59:30+00:00",
        cycle="2026-08-10T00:00:00+00:00", mean=31.1,
        probabilities=(0.10, 0.31, 0.20),
    )
    next_state, _, _, _ = run(
        state, preboundary,
        timing(generated="2026-08-10T00:59:00+00:00"),
        datetime(2026, 8, 10, 1, 0, 30, tzinfo=timezone.utc),
    )
    assert not {
        row["signal_family"] for row in next_state["active_positions"].values()
    }.intersection(set(module.SIGNAL_FAMILIES) - set(module.LEGACY_SIGNAL_FAMILIES))


def test_ten_dollar_capacity_is_measured_without_affecting_one_dollar_entry() -> None:
    event = atomic()["events"][0]
    candidate = module._probability_rows(event)[1]
    metrics = module._entry_metrics(event, candidate, contract()[0])
    assert metrics["entry_status"] == "PAPER_ENTRY"
    assert metrics["entry_total_cost_usd"] < 1.06
    assert metrics["scale_10usd_entry"]["fully_filled"] is True
    assert metrics["scale_10usd_entry"]["cost_usd"] == pytest.approx(10.0)
    assert metrics["scale_10usd_entry"]["entry_total_cost_usd"] > 10.0
    assert metrics["scale_10usd_entry"]["decision_influence"] is False

    quote = event["market_ladder"][1]
    quote["asks_top"] = [{"price": 0.05, "size": 100.0}]
    quote["ask_depth_usd"] = 5.0
    limited = module._entry_metrics(event, candidate, contract()[0])
    assert limited["entry_status"] == "PAPER_ENTRY"
    assert limited["scale_10usd_entry"]["fully_filled"] is False


def test_initialize_baselines_existing_generation_without_backfill() -> None:
    state, cfg, _ = initialized()
    assert state["all_preexisting_atomic_events_excluded"] is True
    assert state["baseline_capture_generation_id"] == "g0"
    next_state, report, observations, actions = run(
        state, atomic(), timing(), datetime(2026, 8, 10, 0, 1, tzinfo=timezone.utc),
    )
    assert next_state["active_positions"] == {}
    assert report["summary"]["paper_positions"] == 0
    assert observations == []
    assert actions == []


def test_price_only_book_improvement_rechecks_modal_bucket_without_weather_change() -> None:
    baseline = atomic()
    set_yes_book(baseline, "31", 0.40, 0.39)
    state, _, _ = initialized(snapshot=baseline)
    improved = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00",
    )
    state, report, _, actions = run(
        state, improved, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    rows = lanes(state, "PRICE_RECHECK_MODAL_NEXT")
    assert len(rows) == len(module.EXIT_POLICIES)
    assert {row["bucket_label"] for row in rows} == {"31"}
    assert report["lanes"]["PRICE_RECHECK_MODAL_NEXT__HOLD_OFFICIAL"]["entries"] == 1
    assert sum(
        action["action"] == "OPEN_PAPER"
        and str(action.get("lane_id") or "").startswith("PRICE_RECHECK_MODAL_NEXT__")
        for action in actions
    ) == len(module.EXIT_POLICIES)


def test_prepeak_price_recheck_does_not_choose_cheap_reached_nonmodal_bucket() -> None:
    snapshot = atomic(probabilities=(0.20, 0.45, 0.25))
    set_yes_book(snapshot, "30", 0.01, 0.005)
    choices = module._price_recheck_candidates(
        snapshot["events"][0],
        module._event_context(snapshot["events"][0], timing()["rows"][0]),
        contract()[0],
    )
    assert choices["PRICE_RECHECK_MODAL_NEXT"]["bucket_label"] == "31"


def test_prepeak_price_recheck_waits_until_modal_bucket_is_next_degree() -> None:
    snapshot = atomic(probabilities=(0.05, 0.10, 0.70), running_max=30.0)
    choices = module._price_recheck_candidates(
        snapshot["events"][0],
        module._event_context(snapshot["events"][0], timing()["rows"][0]),
        contract()[0],
    )
    assert choices == {}


def test_terminal_price_recheck_uses_reached_bucket_instead_of_hotter_modal() -> None:
    snapshot = atomic(probabilities=(0.10, 0.20, 0.55), running_max=31.0)
    snapshot["events"][0]["weather"]["official_history_running_daily_max_c"] = 31.0
    terminal = timing(phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED")
    choices = module._price_recheck_candidates(
        snapshot["events"][0],
        module._event_context(snapshot["events"][0], terminal["rows"][0]),
        contract()[0],
    )
    assert choices["PRICE_RECHECK_REACHED"]["bucket_label"] == "31"


def test_limited_heating_keeps_modal_next_and_source_reached_as_separate_hypotheses() -> None:
    snapshot = atomic(probabilities=(0.10, 0.20, 0.55), running_max=31.0)
    snapshot["events"][0]["weather"]["official_history_running_daily_max_c"] = 31.0
    limited = timing(phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_LIMITED")
    choices = module._price_recheck_candidates(
        snapshot["events"][0],
        module._event_context(snapshot["events"][0], limited["rows"][0]),
        contract()[0],
    )
    assert choices["PRICE_RECHECK_REACHED"]["bucket_label"] == "31"
    assert choices["PRICE_RECHECK_MODAL_NEXT"]["bucket_label"] == "32"


def test_later_distinct_token_never_duplicates_an_active_physical_bucket() -> None:
    baseline = atomic()
    set_yes_book(baseline, "31", 0.40, 0.39)
    state, _, _ = initialized(snapshot=baseline)
    first = atomic(generation="g1", captured="2026-08-10T00:05:00+00:00")
    state, _, _, _ = run(
        state, first, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    second = atomic(
        generation="g2", captured="2026-08-10T00:10:00+00:00",
        running_max=31.0, probabilities=(0.05, 0.20, 0.50),
    )
    set_yes_book(second, "32", 0.04, 0.03)
    state, _, _, _ = run(
        state, second, timing(generated="2026-08-10T00:09:00+00:00"),
        datetime(2026, 8, 10, 0, 10, 30, tzinfo=timezone.utc),
    )
    groups: dict[str, set[str]] = {}
    for position in state["active_positions"].values():
        groups.setdefault(
            module._coherent_bucket_exposure_key(position), set()
        ).add(position["entry_group_id"])
    assert all(len(entry_groups) == 1 for entry_groups in groups.values())


def test_new_generation_with_identical_book_economics_does_not_create_price_recheck() -> None:
    state, _, _ = initialized()
    unchanged = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00",
    )
    state, _, _, _ = run(
        state, unchanged, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    assert not any(
        lanes(state, family) for family in module.PRICE_RECHECK_SIGNAL_FAMILIES
    )
    assert not any(
        row.get("signal_family") in module.PRICE_RECHECK_SIGNAL_FAMILIES
        for row in evaluation_rows(state)
    )


def test_persistent_value_top2_prefers_calibrated_central_value_over_raw_tail() -> None:
    snapshot = atomic(probabilities=(0.45, 0.25, 0.05))
    set_yes_book(snapshot, "30", 0.30, 0.29)
    set_yes_book(snapshot, "31", 0.05, 0.04)
    set_yes_book(snapshot, "32", 0.001, 0.0005)
    choices = module._persistent_value_candidates(
        snapshot["events"][0], contract()[0],
    )
    assert [row["bucket_label"] for row in choices] == ["31"]
    assert choices[0]["weather_probability"] == pytest.approx(0.25)
    assert all(row["weather_probability"] >= 0.15 for row in choices)


def test_persistent_value_opens_at_most_two_exact_tokens_per_station_day() -> None:
    baseline = atomic(probabilities=(0.40, 0.30, 0.20))
    for label in ("30", "31", "32"):
        set_yes_book(baseline, label, 0.40, 0.39)
    state, _, _ = initialized(snapshot=baseline)
    first = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00",
        probabilities=(0.40, 0.30, 0.20),
    )
    for label in ("30", "31", "32"):
        set_yes_book(first, label, 0.05, 0.04)
    state, _, _, _ = run(
        state, first, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    rows = lanes(state, "PERSISTENT_VALUE_TOP2")
    assert len(rows) == 2 * len(module.EXIT_POLICIES)
    assert {row["bucket_label"] for row in rows} == {"30", "31"}

    second = atomic(
        generation="g2", captured="2026-08-10T00:10:00+00:00",
        probabilities=(0.10, 0.30, 0.40),
    )
    set_yes_book(second, "30", 0.05, 0.04)
    set_yes_book(second, "31", 0.05, 0.04)
    set_yes_book(second, "32", 0.04, 0.03)
    state, _, _, _ = run(
        state, second, timing(generated="2026-08-10T00:09:00+00:00"),
        datetime(2026, 8, 10, 0, 10, 30, tzinfo=timezone.utc),
    )
    assert {row["bucket_label"] for row in lanes(state, "PERSISTENT_VALUE_TOP2")} == {
        "30", "31",
    }
    assert any(
        row.get("signal_family") == "PERSISTENT_VALUE_TOP2"
        and row.get("candidate", {}).get("bucket_label") == "32"
        and "persistent_value_station_day_cap_reached" in row.get("reasons", [])
        for row in evaluation_rows(state)
    )


def test_cross_bucket_market_rotation_is_quarantined_without_source_confirmation() -> None:
    baseline = atomic(probabilities=(0.10, 0.45, 0.30))
    set_yes_book(baseline, "31", 0.76, 0.73)
    set_yes_book(baseline, "32", 0.13, 0.07)
    state, _, _ = initialized(snapshot=baseline)
    rotated = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00",
        running_max=30.0, probabilities=(0.10, 0.45, 0.30),
    )
    set_yes_book(rotated, "31", 0.002, 0.001)
    set_yes_book(rotated, "32", 0.94, 0.91)
    state, _, _, actions = run(
        state, rotated, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    protected = [
        row for row in state["evaluations_by_trigger_id"].values()
        if row.get("signal_family") in {
            "PRICE_RECHECK_MODAL_NEXT", "PERSISTENT_VALUE_TOP2",
        } and row.get("candidate", {}).get("bucket_label") == "31"
    ]
    assert protected
    assert all("cross_bucket_source_race_unresolved" in row["reasons"] for row in protected)
    assert lanes(state, "PRICE_RECHECK_MODAL_NEXT") == []
    assert not any(
        action.get("lane_id", "").startswith("PRICE_RECHECK_MODAL_NEXT__")
        for action in actions
    )


def test_source_confirmed_reached_bucket_does_not_duplicate_existing_exposure() -> None:
    baseline = atomic(probabilities=(0.10, 0.45, 0.30))
    set_yes_book(baseline, "31", 0.76, 0.73)
    set_yes_book(baseline, "32", 0.13, 0.07)
    state, _, _ = initialized(snapshot=baseline)
    rotated = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00",
        running_max=31.0, probabilities=(0.10, 0.45, 0.30),
    )
    rotated["events"][0]["weather"]["official_history_running_daily_max_c"] = 31.0
    set_yes_book(rotated, "31", 0.002, 0.001)
    set_yes_book(rotated, "32", 0.94, 0.91)
    state, _, _, _ = run(
        state, rotated,
        timing(
            generated="2026-08-10T00:04:00+00:00",
            phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_LIMITED",
        ),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    confirmed = atomic(
        generation="g2", captured="2026-08-10T00:08:00+00:00",
        running_max=31.0, probabilities=(0.10, 0.45, 0.30),
    )
    confirmed["events"][0]["weather"]["official_history_running_daily_max_c"] = 31.0
    set_yes_book(confirmed, "31", 0.003, 0.002)
    set_yes_book(confirmed, "32", 0.94, 0.91)
    state, _, _, _ = run(
        state, confirmed,
        timing(
            generated="2026-08-10T00:07:00+00:00",
            phase="EXPECTED_PEAK_WINDOW", verdict="HEATING_LIMITED",
        ),
        datetime(2026, 8, 10, 0, 8, 30, tzinfo=timezone.utc),
    )
    groups: dict[str, set[str]] = {}
    for position in state["active_positions"].values():
        groups.setdefault(
            module._coherent_bucket_exposure_key(position), set()
        ).add(position["entry_group_id"])
    assert all(len(entry_groups) == 1 for entry_groups in groups.values())
    assert all(
        "cross_bucket_source_race_unresolved" not in row.get("reasons", [])
        for row in state["evaluations_by_trigger_id"].values()
        if row.get("signal_family") == "PRICE_RECHECK_REACHED"
    )


def test_exit_policy_migration_preserves_old_positions_and_bounds_pending_triggers() -> None:
    state, _, digest = initialized()
    state.pop("exit_policy_epoch")
    state.pop("exit_policy_expansion_boundary_utc")
    state.pop("legacy_pending_trigger_ids")
    state.pop("entry_policy_set_after_boundary")
    state["contract_sha256"] = "legacy-contract"
    state["active_positions"] = {
        "old": {
            "position_id": "old",
            "exit_policy": "REPRICE_TP25",
            "status": "ACTIVE",
        }
    }
    state["pending_triggers"] = {"pending-old": {"trigger_id": "pending-old"}}
    migrated = module.migrate_exit_policy_state(
        state, digest,
        reference=datetime(2026, 8, 10, 1, 0, tzinfo=timezone.utc),
    )
    assert migrated["active_positions"] == state["active_positions"]
    assert migrated["legacy_pending_trigger_ids"] == ["pending-old"]
    assert migrated["entry_policy_set_after_boundary"] == list(module.EXIT_POLICIES)
    assert migrated["exit_policy_expansion_boundary_utc"] == "2026-08-10T01:00:00+00:00"
    assert migrated["contract_sha256"] == digest


def test_first_post_migration_cycle_keeps_preboundary_atomic_in_legacy_cohort() -> None:
    state, _, digest = initialized()
    state.pop("exit_policy_epoch")
    state.pop("exit_policy_expansion_boundary_utc")
    state.pop("legacy_pending_trigger_ids")
    state.pop("entry_policy_set_after_boundary")
    state["contract_sha256"] = "legacy-contract"
    state = module.migrate_exit_policy_state(
        state, digest,
        reference=datetime(2026, 8, 10, 1, 0, tzinfo=timezone.utc),
    )
    fresh_timing = timing(generated="2026-08-10T00:59:00+00:00")
    state["known_timing_state"] = module._compact_timing_state(fresh_timing)
    preboundary = atomic(
        generation="g1", captured="2026-08-10T00:59:30+00:00",
        cycle="2026-08-10T00:00:00+00:00", mean=31.1,
        probabilities=(0.10, 0.31, 0.20),
    )
    next_state, _, _, _ = run(
        state, preboundary,
        fresh_timing,
        datetime(2026, 8, 10, 1, 0, 30, tzinfo=timezone.utc),
    )
    policies = {
        row["exit_policy"] for row in next_state["active_positions"].values()
    }
    assert policies == set(module.LEGACY_EXIT_POLICIES)
    assert not policies.intersection(
        set(module.EXIT_POLICIES) - set(module.LEGACY_EXIT_POLICIES)
    )


def test_new_run_opens_early_reprice_and_hold_from_same_entry_group() -> None:
    state, _, _ = initialized()
    changed = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00",
        cycle="2026-08-10T00:00:00+00:00", mean=31.1,
        probabilities=(0.10, 0.31, 0.20),
    )
    next_state, report, _, actions = run(
        state, changed, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    rows = lanes(next_state, "EARLY_RUN_MATCHED")
    assert len(rows) == len(module.EXIT_POLICIES)
    assert {row["exit_policy"] for row in rows} == set(module.EXIT_POLICIES)
    assert len({row["entry_group_id"] for row in rows}) == 1
    assert all(row["bucket_label"] == "31" for row in rows)
    assert report["summary"]["raw_cross_lane_pnl_intentionally_not_reported"] is True
    assert sum(action["action"] == "OPEN_PAPER" for action in actions) >= 2


def test_expanded_entry_group_opens_all_five_or_none_when_legacy_lanes_occupied() -> None:
    state, _, _ = initialized()
    first = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00",
        cycle="2026-08-10T00:00:00+00:00", mean=31.1,
        probabilities=(0.10, 0.31, 0.20),
    )
    state, _, _, _ = run(
        state, first, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    state["active_positions"] = {
        key: row for key, row in state["active_positions"].items()
        if row["exit_policy"] in module.LEGACY_EXIT_POLICIES
    }
    second = atomic(
        generation="g2", captured="2026-08-10T00:10:00+00:00",
        cycle="2026-08-10T06:00:00+00:00", mean=31.8,
        probabilities=(0.05, 0.20, 0.40),
    )
    next_state, _, _, actions = run(
        state, second, timing(generated="2026-08-10T00:09:00+00:00"),
        datetime(2026, 8, 10, 0, 10, 30, tzinfo=timezone.utc),
    )
    assert {
        row["exit_policy"] for row in next_state["active_positions"].values()
        if row["signal_family"] == "EARLY_RUN_MATCHED"
    } == set(module.LEGACY_EXIT_POLICIES)
    assert not any(
        action["action"] == "OPEN_PAPER"
        and str(action.get("lane_id") or "").startswith("EARLY_RUN_MATCHED__")
        for action in actions
    )
    assert any(
        row.get("reasons") == ["paired_exit_policy_lane_occupied"]
        for row in evaluation_rows(next_state)
    )


def test_station_jump_and_heating_momentum_are_independent_signal_families() -> None:
    state, _, _ = initialized()
    jumped = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00", running_max=31.0,
    )
    next_state, _, _, _ = run(
        state, jumped, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    jump_rows = lanes(next_state, "STATION_JUMP_LAG")
    heating_rows = lanes(next_state, "HEATING_MOMENTUM")
    assert len(jump_rows) == len(module.EXIT_POLICIES)
    assert len(heating_rows) == len(module.EXIT_POLICIES)
    assert {row["bucket_label"] for row in jump_rows} == {"31"}
    assert {row["bucket_label"] for row in heating_rows} == {"32"}


def test_model_revision_requires_mean_and_probability_change() -> None:
    state, _, _ = initialized()
    changed = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00",
        cycle="2026-08-10T00:00:00+00:00", mean=31.5,
        probabilities=(0.05, 0.20, 0.35),
    )
    next_state, _, _, _ = run(
        state, changed, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    rows = lanes(next_state, "MODEL_REVISION")
    assert len(rows) == len(module.EXIT_POLICIES)
    assert {row["bucket_label"] for row in rows} == {"32"}


def test_run_consensus_cannot_duplicate_bucket_claimed_by_another_family() -> None:
    state, _, _ = initialized()
    changed = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00",
        cycle="2026-08-10T00:00:00+00:00", mean=31.2,
        probabilities=(0.10, 0.32, 0.20),
    )
    next_state, _, _, _ = run(
        state, changed, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    groups: dict[str, set[str]] = {}
    for position in next_state["active_positions"].values():
        groups.setdefault(
            module._coherent_bucket_exposure_key(position), set()
        ).add(position["entry_group_id"])
    assert all(len(entry_groups) == 1 for entry_groups in groups.values())

    state, _, _ = initialized()
    wide = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00",
        cycle="2026-08-10T00:00:00+00:00", mean=31.2,
        probabilities=(0.10, 0.32, 0.20),
    )
    wide["events"][0]["model"]["values_c"] = [30.0, 32.0]
    next_state, _, _, _ = run(
        state, wide, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    assert lanes(next_state, "RUN_CONSENSUS_PERSISTENCE") == []
    assert any(
        "run_consensus_model_spread_too_wide" in row.get("reasons", [])
        for row in next_state["evaluations_by_trigger_id"].values()
    )


def test_remaining_heat_budget_opens_next_bucket_only_while_heating_is_proven() -> None:
    state, _, _ = initialized()
    next_state, _, _, _ = run(
        state,
        atomic(generation="g1", captured="2026-08-10T00:05:00+00:00", mean=31.2),
        timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    rows = lanes(next_state, "REMAINING_HEAT_BUDGET")
    assert len(rows) == len(module.EXIT_POLICIES)
    assert {row["bucket_label"] for row in rows} == {"31"}

    state, _, _ = initialized()
    next_state, _, _, _ = run(
        state,
        atomic(generation="g1", captured="2026-08-10T00:05:00+00:00", mean=30.4),
        timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    assert lanes(next_state, "REMAINING_HEAT_BUDGET") == []


def test_new_adjacent_selection_uses_intervals_not_probability_row_order() -> None:
    snapshot = atomic()
    event = snapshot["events"][0]
    event["probability_surface"]["rows"] = [
        event["probability_surface"]["rows"][2],
        event["probability_surface"]["rows"][0],
        event["probability_surface"]["rows"][1],
    ]
    candidate = module._next_candidate_by_interval(
        event, module._event_context(event, timing()["rows"][0]),
    )
    assert candidate is not None
    assert candidate["bucket_label"] == "31"


def test_adjacent_exclusion_no_is_blocked_when_same_bucket_yes_is_active() -> None:
    state, _, _ = initialized()
    state, _, _, _ = run(
        state,
        atomic(
            generation="g1", captured="2026-08-10T00:05:00+00:00",
            probabilities=(0.30, 0.70, 0.0),
        ),
        timing(
            generated="2026-08-10T00:04:00+00:00",
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    cooled = atomic(
        generation="g2", captured="2026-08-10T00:10:00+00:00",
        probabilities=(0.30, 0.70, 0.0),
    )
    _, next_no = quote(
        "31", 0.30, 0.05, bid=0.04, token="no-31",
        generation="g2", captured="2026-08-10T00:10:00+00:00",
    )
    next_no["side"] = "NO"
    cooled["events"][0]["market_ladder"].append(next_no)
    cooled["events"][0]["strategy_roles"] = {"higher_step_1_no": deepcopy(next_no)}
    next_state, _, _, _ = run(
        state, cooled,
        timing(
            generated="2026-08-10T00:09:00+00:00",
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        datetime(2026, 8, 10, 0, 10, 30, tzinfo=timezone.utc),
    )
    assert lanes(next_state, "ADJACENT_EXCLUSION") == []
    assert any(
        "active_station_date_bucket_exposure_already_exists" in row["reasons"]
        for row in evaluation_rows(next_state)
    )


def test_adjacent_no_never_creates_contradictory_position_or_operator_row() -> None:
    state, _, _ = initialized()
    state, _, _, _ = run(
        state,
        atomic(
            generation="g1", captured="2026-08-10T00:05:00+00:00",
            probabilities=(0.30, 0.70, 0.0),
        ),
        timing(
            generated="2026-08-10T00:04:00+00:00",
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    opened = atomic(
        generation="g2", captured="2026-08-10T00:10:00+00:00",
        probabilities=(0.30, 0.70, 0.0),
    )
    _, no_book = quote(
        "31", 0.30, 0.05, bid=0.04, token="no-31",
        generation="g2", captured="2026-08-10T00:10:00+00:00",
    )
    no_book["side"] = "NO"
    opened["events"][0]["strategy_roles"] = {
        "higher_step_1_no": deepcopy(no_book),
    }
    state, _, _, _ = run(
        state, opened,
        timing(
            generated="2026-08-10T00:09:00+00:00",
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        datetime(2026, 8, 10, 0, 10, 30, tzinfo=timezone.utc),
    )
    report = module.build_report(
        state, contract()[0],
        reference=datetime(2026, 8, 10, 0, 15, 30, tzinfo=timezone.utc),
    )
    rendered = module.render_markdown(report)
    assert lanes(state, "ADJACENT_EXCLUSION") == []
    assert "ADJACENT_EXCLUSION__HOLD_OFFICIAL" in rendered
    assert "NO 31" not in rendered


def test_peak_transition_opens_current_bucket_control_pair() -> None:
    state, _, _ = initialized()
    state, _, _, _ = run(
        state,
        atomic(
            generation="g1", captured="2026-08-10T00:05:00+00:00",
            probabilities=(0.30, 0.30, 0.20),
        ),
        timing(
            generated="2026-08-10T00:04:00+00:00",
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    next_state, _, _, _ = run(
        state,
        atomic(
            generation="g2", captured="2026-08-10T00:10:00+00:00",
            probabilities=(0.30, 0.30, 0.20),
        ),
        timing(
            generated="2026-08-10T00:09:00+00:00",
            phase="AFTER_EXPECTED_WINDOW", verdict="COOLING_STARTED",
        ),
        datetime(2026, 8, 10, 0, 10, 30, tzinfo=timezone.utc),
    )
    rows = lanes(next_state, "PEAK_TRANSITION")
    assert len(rows) == len(module.EXIT_POLICIES)
    assert {row["bucket_label"] for row in rows} == {"30"}


def test_reprice_policy_closes_on_executable_bid_while_hold_stays_active() -> None:
    state, _, _ = initialized()
    jumped = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00", running_max=31.0,
    )
    state, _, _, _ = run(
        state, jumped, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    repriced = atomic(
        generation="g2", captured="2026-08-10T00:10:00+00:00", running_max=31.0,
        bids={"30": 0.20, "31": 0.20, "32": 0.20},
    )
    state, report, observations, actions = run(
        state, repriced, timing(generated="2026-08-10T00:09:00+00:00"),
        datetime(2026, 8, 10, 0, 10, 30, tzinfo=timezone.utc),
    )
    jump_active = [row for row in state["active_positions"].values() if row["signal_family"] == "STATION_JUMP_LAG"]
    jump_closed = [row for row in state["closed_positions"].values() if row["signal_family"] == "STATION_JUMP_LAG"]
    assert {row["exit_policy"] for row in jump_active} == {
        module.SPLIT_EXIT_POLICY, "HOLD_OFFICIAL",
    }
    assert {row["exit_policy"] for row in jump_closed} == set(
        module.FULL_REPRICE_POLICIES
    )
    assert all(row["paper_exit"]["pnl_after_all_costs_usd"] > 0.0 for row in jump_closed)
    split = next(row for row in jump_active if row["exit_policy"] == module.SPLIT_EXIT_POLICY)
    assert split["split_policy_completed_stages"] == ["TP25_PARTIAL", "TP90_PARTIAL"]
    assert split["remaining_shares"] == pytest.approx(split["shares"] * 0.25)
    assert any(row["status"] == "PROVEN" for row in observations)
    assert any(action["action"] == "CLOSED_REPRICE_TP25" for action in actions)
    assert any(action["action"] == "CLOSED_REPRICE_TP50" for action in actions)
    assert any(action["action"] == "CLOSED_REPRICE_TP90" for action in actions)
    assert any(action["action"] == "PAPER_PARTIAL_EXIT_TP25_PARTIAL" for action in actions)
    assert any(action["action"] == "PAPER_PARTIAL_EXIT_TP90_PARTIAL" for action in actions)
    assert report["lanes"]["STATION_JUMP_LAG__REPRICE_TP25"]["reprice_exits"] == 1
    reprice_truth = report["portfolio_truth_by_exit_policy"]["REPRICE_TP25"]
    hold_truth = report["portfolio_truth_by_exit_policy"]["HOLD_OFFICIAL"]
    assert reprice_truth["closed_cohort_winner_selection_warning"] is True
    assert reprice_truth["realized_pnl_usd"] > 0.0
    assert reprice_truth["portfolio_profitability_status"] == "NO_EVIDENCE"
    assert "frozen_acceptance_contract_not_reached" in reprice_truth[
        "portfolio_profitability_reasons"
    ]
    assert hold_truth["marked_active_count"] == hold_truth["active_positions"]
    assert hold_truth["unmarked_active_count"] == 0
    assert hold_truth["marked_open_pnl_usd"] != 0.0
    rendered = module.render_markdown(report)
    assert "winner-selected" in rendered
    assert "Missing marks are never counted as zero" in rendered
    assert "## Daily cycle truth" in rendered
    cycle = report["cycle_truth_by_local_date"]["2026-08-10"]
    assert cycle["unique_entry_groups"] > 0
    assert cycle["unique_token_exposures"] > 0
    assert cycle["cross_policy_not_additive"] is True
    assert cycle["portfolio_truth_by_exit_policy"]["REPRICE_TP25"][
        "closed_cohort_winner_selection_warning"
    ] is True


def test_split_policy_combines_partial_net_proceeds_with_official_remainder() -> None:
    state, _, _ = initialized()
    jumped = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00", running_max=31.0,
    )
    state, _, _, _ = run(
        state, jumped, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    repriced = atomic(
        generation="g2", captured="2026-08-10T00:10:00+00:00", running_max=31.0,
        bids={"30": 0.20, "31": 0.20, "32": 0.20},
    )
    state, _, _, _ = run(
        state, repriced, timing(generated="2026-08-10T00:09:00+00:00"),
        datetime(2026, 8, 10, 0, 10, 30, tzinfo=timezone.utc),
    )
    split = next(
        row for row in state["active_positions"].values()
        if row["signal_family"] == "STATION_JUMP_LAG"
        and row["exit_policy"] == module.SPLIT_EXIT_POLICY
    )
    token = split["token_id"]
    expected = round(
        split["partial_exit_net_proceeds_usd"]
        + split["remaining_shares"] - split["entry_total_cost_usd"], 8,
    )
    state, report, _, _ = run(
        state,
        atomic(generation="g3", captured="2026-08-10T00:15:00+00:00", running_max=31.0),
        timing(generated="2026-08-10T00:14:00+00:00"),
        datetime(2026, 8, 10, 0, 15, 30, tzinfo=timezone.utc),
        settlements={token: (1.0, "2026-08-10T00:15:10+00:00")},
    )
    closed = next(
        row for row in state["closed_positions"].values()
        if row["signal_family"] == "STATION_JUMP_LAG"
        and row["exit_policy"] == module.SPLIT_EXIT_POLICY
    )
    assert closed["official_settlement"]["hold_pnl_after_entry_costs_usd"] == pytest.approx(expected)
    lane = report["lanes"][f"STATION_JUMP_LAG__{module.SPLIT_EXIT_POLICY}"]
    assert lane["tp25_partial_exits"] == 1
    assert lane["tp90_partial_exits"] == 1
    assert lane["official_closes"] == 1


def test_missing_full_exit_bid_depth_is_no_evidence_and_never_crashes_cycle() -> None:
    state, _, _ = initialized()
    jumped = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00", running_max=31.0,
    )
    state, _, _, _ = run(
        state, jumped, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    no_exit_depth = atomic(
        generation="g2", captured="2026-08-10T00:10:00+00:00", running_max=31.0,
    )
    for book in no_exit_depth["events"][0]["market_ladder"]:
        book["bids_top"] = []
        book["best_bid"] = None
        book["spread"] = None
    state, report, observations, _ = run(
        state, no_exit_depth, timing(generated="2026-08-10T00:09:00+00:00"),
        datetime(2026, 8, 10, 0, 10, 30, tzinfo=timezone.utc),
    )
    jump_rows = [
        row for row in state["active_positions"].values()
        if row["signal_family"] == "STATION_JUMP_LAG"
    ]
    assert len(jump_rows) == len(module.EXIT_POLICIES)
    assert all(row["status"] == "ACTIVE" for row in jump_rows)
    assert observations
    assert all(row["status"] == "NO_EVIDENCE" for row in observations)
    assert all("exit_full_bid_depth_unavailable" in row["reasons"] for row in observations)
    assert all(row["exit_pnl_after_all_costs_usd"] is None for row in observations)
    for policy in module.EXIT_POLICIES:
        truth = report["portfolio_truth_by_exit_policy"][policy]
        assert truth["marked_active_count"] == 0
        assert truth["unmarked_active_count"] == truth["active_positions"]
        assert truth["marked_open_pnl_usd"] == 0.0
        assert truth["mark_coverage_status"] == "NO_EVIDENCE"
        assert len(truth["mark_gap_reason_counts"]) == 1
        gap_reason, gap_count = next(iter(truth["mark_gap_reason_counts"].items()))
        assert gap_count == truth["active_positions"]
        assert gap_reason.startswith("current_mark_blocked:")
        assert "exit_full_bid_depth_unavailable" in gap_reason
        assert truth["mark_gap_atomic_reason_counts"][
            "exit_full_bid_depth_unavailable"
        ] == truth["active_positions"]


def test_causal_invalidation_shadow_records_certain_loss_without_closing() -> None:
    state, _, _ = initialized()
    state["active_positions"] = {
        "position-30": {
            "schema_version": module.POSITION_SCHEMA,
            "position_id": "position-30",
            "entry_group_id": "entry-30",
            "lane_id": "PEAK_TRANSITION__HOLD_OFFICIAL",
            "signal_family": "PEAK_TRANSITION",
            "exit_policy": "HOLD_OFFICIAL",
            "cycle_id": "cycle4",
            "status": "ACTIVE",
            "station": "RPLL",
            "local_date": "2026-08-10",
            "event_slug": "manila-aug-10",
            "market_unit": "C",
            "side": "YES",
            "bucket_label": "30",
            "bucket_market_unit": 30.0,
            "bucket_interval_c": {"low": 29.5, "high": 30.5},
            "token_id": "yes-30",
            "entry_at_utc": "2026-08-10T00:01:00+00:00",
            "entry_total_cost_usd": 1.05,
            "shares": 10.0,
            "official_settlement": None,
            "paper_exit": None,
            **module.SAFETY,
        }
    }
    snapshot = atomic(
        generation="g1",
        captured="2026-08-10T00:05:00+00:00",
        running_max=31.0,
    )

    state, report, _, actions = run(
        state,
        snapshot,
        timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )

    row = state["active_positions"]["position-30"]
    assert row["status"] == "ACTIVE"
    assert row["paper_exit"] is None
    receipt = row["causal_invalidation_shadow"]
    assert receipt["first_trigger"]["status"] == "TRIGGERED"
    assert receipt["first_trigger"]["authorized_max_c"] == 31.0
    assert receipt["first_trigger"]["bucket_upper_c"] == 30.5
    assert receipt["first_executable_exit"]["exit_mark_status"] == "PROVEN"
    assert not [action for action in actions if action.get("position_id") == "position-30"]
    truth = report["causal_invalidation_shadow"]
    assert truth["triggered_entry_groups"] == 1
    assert truth["executable_exit_entry_groups"] == 1
    assert truth["positions_were_not_closed_or_rewritten"] is True
    assert truth["profit_proven"] is False


def test_causal_invalidation_migration_baselines_old_impossible_positions() -> None:
    state, _, _ = initialized()
    state.pop("causal_invalidation_shadow_epoch")
    state.pop("causal_invalidation_shadow_activation_boundary_utc")
    state["active_positions"] = {
        "old-position": {
            "position_id": "old-position",
            "entry_group_id": "old-entry",
            "lane_id": "PEAK_TRANSITION__HOLD_OFFICIAL",
            "signal_family": "PEAK_TRANSITION",
            "exit_policy": "HOLD_OFFICIAL",
            "status": "ACTIVE",
            "station": "RPLL",
            "local_date": "2026-08-10",
            "event_slug": "manila-aug-10",
            "side": "YES",
            "bucket_label": "30",
            "bucket_interval_c": {"low": 29.5, "high": 30.5},
            "token_id": "yes-30",
            "entry_at_utc": "2026-08-09T23:00:00+00:00",
            "entry_total_cost_usd": 1.05,
            "shares": 10.0,
            "causal_invalidation_shadow": {
                "first_trigger": {"status": "TRIGGERED"},
            },
            **module.SAFETY,
        }
    }
    snapshot = atomic(
        generation="g1",
        captured="2026-08-10T00:05:00+00:00",
        running_max=31.0,
    )

    state, report, _, _ = run(
        state,
        snapshot,
        timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )

    row = state["active_positions"]["old-position"]
    assert row.get("causal_invalidation_shadow") is None
    assert row["causal_invalidation_shadow_last_check"]["baseline_only"] is True
    assert report["causal_invalidation_shadow"]["triggered_entry_groups"] == 0
    assert report["causal_invalidation_shadow"]["forward_only_no_backfill"] is True


def test_stale_mark_is_not_reported_and_missing_mark_is_not_zero_pnl() -> None:
    state, cfg, _ = initialized()
    state["active_positions"] = {
        "position-1": {
            "position_id": "position-1",
            "lane_id": "EARLY_RUN_MATCHED__HOLD_OFFICIAL",
            "signal_family": "EARLY_RUN_MATCHED",
            "exit_policy": "HOLD_OFFICIAL",
            "status": "ACTIVE",
            "station": "RPLL",
            "local_date": "2026-08-10",
            "token_id": "yes-31",
            "entry_total_cost_usd": 1.05,
            "last_proven_observation": {
                "status": "PROVEN",
                "reasons": [],
                "position_id": "position-1",
                "captured_at_utc": "2026-08-10T00:01:00+00:00",
                "exit_pnl_after_all_costs_usd": 9.0,
            },
        }
    }
    report = module.build_report(
        state, cfg,
        reference=datetime(2026, 8, 10, 0, 20, tzinfo=timezone.utc),
    )
    truth = report["portfolio_truth_by_exit_policy"]["HOLD_OFFICIAL"]
    assert truth["marked_active_count"] == 0
    assert truth["unmarked_active_count"] == 1
    assert truth["marked_open_pnl_usd"] == 0.0
    assert report["active_positions"][0]["fresh_executable_mark_status"] == (
        "NO_EVIDENCE"
    )
    assert report["active_positions"][0]["fresh_executable_mark_reason"] == "mark_stale"
    assert report["active_positions"][0]["fresh_executable_mark_age_seconds"] == 1140.0
    assert report["active_positions"][0]["fresh_executable_mark_pnl_usd"] is None
    assert truth["mark_gap_reason_counts"] == {"mark_stale": 1}


def test_fresh_failed_mark_attempt_uses_attempt_time_when_event_time_is_missing() -> None:
    state, cfg, _ = initialized()
    state["active_positions"] = {
        "position-1": {
            "position_id": "position-1",
            "lane_id": "EARLY_RUN_MATCHED__HOLD_OFFICIAL",
            "signal_family": "EARLY_RUN_MATCHED",
            "exit_policy": "HOLD_OFFICIAL",
            "status": "ACTIVE",
            "local_date": "2026-08-10",
            "token_id": "yes-31",
            "entry_total_cost_usd": 1.05,
            "last_mark_attempt": {
                "status": "NO_EVIDENCE",
                "reasons": ["exit_event_missing_or_duplicate"],
                "position_id": "position-1",
                "attempted_at_utc": "2026-08-10T00:19:30+00:00",
                "captured_at_utc": None,
            },
        }
    }
    report = module.build_report(
        state, cfg,
        reference=datetime(2026, 8, 10, 0, 20, tzinfo=timezone.utc),
    )
    row = report["active_positions"][0]
    assert row["fresh_executable_mark_status"] == "NO_EVIDENCE"
    assert row["fresh_executable_mark_reason"] == (
        "current_mark_blocked:exit_event_missing_or_duplicate"
    )
    assert row["fresh_executable_mark_age_seconds"] == 30.0


def test_daily_cycle_truth_never_adds_exit_policy_copies() -> None:
    state, cfg, _ = initialized()
    base = {
        "entry_group_id": "same-entry",
        "token_id": "same-token",
        "local_date": "2026-08-10",
        "entry_total_cost_usd": 1.05,
        "status": "ACTIVE",
    }
    state["active_positions"] = {
        "hold": {
            **base,
            "position_id": "hold",
            "lane_id": "EARLY_RUN_MATCHED__HOLD_OFFICIAL",
            "signal_family": "EARLY_RUN_MATCHED",
            "exit_policy": "HOLD_OFFICIAL",
        },
        "tp90": {
            **base,
            "position_id": "tp90",
            "lane_id": "EARLY_RUN_MATCHED__REPRICE_TP90",
            "signal_family": "EARLY_RUN_MATCHED",
            "exit_policy": "REPRICE_TP90",
        },
    }
    report = module.build_report(
        state, cfg,
        reference=datetime(2026, 8, 10, 0, 20, tzinfo=timezone.utc),
    )
    cycle = report["cycle_truth_by_local_date"]["2026-08-10"]
    assert cycle["unique_entry_groups"] == 1
    assert cycle["unique_token_exposures"] == 1
    assert cycle["policy_position_rows"] == 2
    assert cycle["official_hold_entries"] == 1
    assert cycle["official_hold_closed"] == 0
    assert cycle["official_hold_pending"] == 1
    assert cycle["official_settlement_coverage_status"] == "NO_EVIDENCE"
    assert cycle["profit_proven"] is False


def test_daily_cycle_reports_uncensored_official_hold_and_ex_best_case() -> None:
    state, cfg, _ = initialized()
    state["closed_positions"] = {
        "winner": {
            "position_id": "winner",
            "entry_group_id": "g-winner",
            "token_id": "yes-winner",
            "local_date": "2026-08-10",
            "signal_family": "PEAK_TRANSITION",
            "exit_policy": "HOLD_OFFICIAL",
            "status": "CLOSED_OFFICIAL",
            "entry_total_cost_usd": 1.0,
            "official_settlement": {
                "status": "PROVEN",
                "hold_pnl_after_entry_costs_usd": 2.0,
            },
        },
        "loss": {
            "position_id": "loss",
            "entry_group_id": "g-loss",
            "token_id": "yes-loss",
            "local_date": "2026-08-10",
            "signal_family": "PEAK_TRANSITION",
            "exit_policy": "HOLD_OFFICIAL",
            "status": "CLOSED_OFFICIAL",
            "entry_total_cost_usd": 1.0,
            "official_settlement": {
                "status": "PROVEN",
                "hold_pnl_after_entry_costs_usd": -1.0,
            },
        },
    }
    report = module.build_report(state, cfg, reference=BASE)
    cycle = report["cycle_truth_by_local_date"]["2026-08-10"]

    assert cycle["official_hold_closed"] == 2
    assert cycle["official_hold_pending"] == 0
    assert cycle["official_hold_wins"] == 1
    assert cycle["official_hold_losses"] == 1
    assert cycle["official_hold_pnl_usd"] == 1.0
    assert cycle["official_hold_pnl_without_largest_positive_case_usd"] == -1.0
    assert cycle["official_settlement_coverage_status"] == "PROVEN"
    assert cycle["official_hold_by_signal_family"]["PEAK_TRANSITION"][
        "pnl_without_largest_positive_case_usd"
    ] == -1.0
    rendered = module.render_markdown(report)
    assert "Official HOLD is the non-censored" in rendered


def test_without_largest_positive_never_drops_a_loss() -> None:
    truth = module._portfolio_truth(
        [{
            "status": "CLOSED_OFFICIAL",
            "entry_total_cost_usd": 1.0,
            "official_settlement": {"hold_pnl_after_entry_costs_usd": -1.0},
        }],
        policy="HOLD_OFFICIAL",
        reference=datetime(2026, 8, 10, 0, 20, tzinfo=timezone.utc),
        max_mark_age_seconds=300.0,
        acceptance_reached=True,
    )
    assert truth["largest_positive_case_usd"] == 0.0
    assert truth["realized_plus_marked_subset_pnl_usd"] == -1.0
    assert truth["pnl_without_largest_positive_case_usd"] == -1.0


def test_official_token_payout_closes_hold_and_is_separate_from_reprice() -> None:
    state, _, _ = initialized()
    jumped = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00", running_max=31.0,
    )
    state, _, _, _ = run(
        state, jumped, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    token = next(
        row["token_id"] for row in state["active_positions"].values()
        if row["signal_family"] == "STATION_JUMP_LAG"
    )
    state, report, _, _ = run(
        state,
        atomic(generation="g2", captured="2026-08-10T00:10:00+00:00", running_max=31.0),
        timing(generated="2026-08-10T00:09:00+00:00"),
        datetime(2026, 8, 10, 0, 10, 30, tzinfo=timezone.utc),
        settlements={token: (1.0, "2026-08-10T00:10:10+00:00")},
    )
    rows = [row for row in state["closed_positions"].values() if row["signal_family"] == "STATION_JUMP_LAG"]
    assert len(rows) == len(module.EXIT_POLICIES)
    assert all(row["official_settlement"]["status"] == "PROVEN" for row in rows)
    assert report["lanes"]["STATION_JUMP_LAG__HOLD_OFFICIAL"]["official_closes"] == 1


def test_transient_book_failure_remains_pending_and_recovers_inside_window() -> None:
    state, _, _ = initialized()
    broken = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00",
        cycle="2026-08-10T00:00:00+00:00", mean=31.1,
    )
    for row in broken["events"][0]["market_ladder"]:
        row["fill_1usd"]["fully_filled"] = False
    state, report, _, _ = run(
        state, broken, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    assert report["summary"]["pending_triggers"] >= 1
    assert lanes(state, "EARLY_RUN_MATCHED") == []
    repaired = atomic(
        generation="g2", captured="2026-08-10T00:08:00+00:00",
        cycle="2026-08-10T00:00:00+00:00", mean=31.1,
    )
    state, _, _, _ = run(
        state, repaired, timing(generated="2026-08-10T00:07:00+00:00"),
        datetime(2026, 8, 10, 0, 8, 30, tzinfo=timezone.utc),
    )
    assert len(lanes(state, "EARLY_RUN_MATCHED")) == len(module.EXIT_POLICIES)


def test_fahrenheit_bucket_identity_uses_celsius_intervals_without_unit_confusion() -> None:
    event = atomic()["events"][0]
    event["market_unit"] = "F"
    event["probability_surface"]["rows"] = []
    event["market_ladder"] = []
    for label, interval, probability in (
        ("84", (28.611111, 29.722222), 0.1),
        ("86", (29.722222, 30.833333), 0.4),
        ("88", (30.833333, 31.944444), 0.2),
    ):
        surface, book = quote(label, probability, 0.05, interval=interval)
        event["probability_surface"]["rows"].append(surface)
        event["market_ladder"].append(book)
    context = {"running_max_c": 30.0}
    assert module._current_candidate(event, context)["bucket_label"] == "86"
    assert module._next_candidate(event, context)["bucket_label"] == "88"


def test_hko_one_decimal_floor_bucket_contract_can_open_dynamic_signal() -> None:
    baseline = atomic()
    event = baseline["events"][0]
    event.update({
        "icao": "HKO",
        "city": "Hong Kong",
        "event_slug": "hong-kong-aug-10",
        "bucket_rule": "one_decimal_floor",
    })
    for surface, book in zip(
        event["probability_surface"]["rows"], event["market_ladder"], strict=True,
    ):
        bucket = float(surface["bucket_market_unit"])
        interval = {"low": bucket, "high": bucket + 1.0}
        surface["interval_c"] = interval
        book["bucket_interval_c"] = interval
    hko_timing = timing()
    hko_timing["rows"][0]["station"] = "HKO"
    state, _, _ = initialized(baseline, hko_timing)

    jumped = deepcopy(baseline)
    jumped["capture_generation_id"] = "g1"
    jumped["captured_at_utc"] = "2026-08-10T00:05:00+00:00"
    jumped["events"][0]["capture_generation_id"] = "g1"
    jumped["events"][0]["captured_at_utc"] = "2026-08-10T00:05:00+00:00"
    jumped["events"][0]["weather"]["operational_running_daily_max_c"] = 31.0
    jumped["events"][0]["weather"]["source_observed_at_utc"] = (
        "2026-08-10T00:05:00+00:00"
    )
    for book in jumped["events"][0]["market_ladder"]:
        book["capture_generation_id"] = "g1"
        book["captured_at_utc"] = "2026-08-10T00:05:00+00:00"
    hko_timing = timing(generated="2026-08-10T00:04:00+00:00")
    hko_timing["rows"][0]["station"] = "HKO"

    state, _, _, _ = run(
        state, jumped, hko_timing,
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    assert len(lanes(state, "STATION_JUMP_LAG")) == len(module.EXIT_POLICIES)
    assert len(lanes(state, "HEATING_MOMENTUM")) == len(module.EXIT_POLICIES)
    assert all(
        "event_bucket_rule_mismatch" not in row["reasons"]
        for row in state["evaluations_by_trigger_id"].values()
    )


def test_invalid_atomic_fails_closed_and_safety_never_grants_money() -> None:
    state, _, _ = initialized()
    broken = atomic(generation="g1", captured="2026-08-10T00:05:00+00:00")
    broken["row_generation_mismatches"] = 1
    with pytest.raises(ValueError, match="atomic input not proven"):
        run(
            state, broken, timing(generated="2026-08-10T00:04:00+00:00"),
            datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
        )
    assert module.SAFETY["orders_sent"] is False
    assert module.SAFETY["telegram_sent"] is False
    assert module.SAFETY["live_changed"] is False
    assert module.SAFETY["risk_changed"] is False


@pytest.mark.parametrize(
    ("mutation", "expected_reason"),
    [
        (lambda event: event.update(capture_generation_id="wrong"), "event_generation_mismatch"),
        (lambda event: event.update(market_unit="K"), "event_market_unit_invalid"),
        (lambda event: event.update(bucket_rule="floor"), "event_bucket_rule_mismatch"),
    ],
)
def test_event_contract_mismatch_never_opens_dynamic_weather_signal(
    mutation, expected_reason: str,
) -> None:
    state, _, _ = initialized()
    jumped = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00", running_max=31.0,
    )
    mutation(jumped["events"][0])
    state, _, _, _ = run(
        state, jumped, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    assert lanes(state, "STATION_JUMP_LAG") == []
    evaluations = list(state["evaluations_by_trigger_id"].values())
    assert any(expected_reason in row["reasons"] for row in evaluations)


@pytest.mark.parametrize(
    ("mutation", "expected_reason"),
    [
        (lambda event: event.update(source_status="missing"), "event_source_status_incomplete"),
        (
            lambda event: event["weather"].update(date_aligned=False),
            "weather_source_date_not_aligned",
        ),
        (
            lambda event: event["weather"].update(
                source_observed_at_utc="2026-08-10T00:05:01+00:00"
            ),
            "weather_source_clock_noncausal",
        ),
        (
            lambda event: event["weather"].update(
                source_observed_at_utc="2026-08-09T22:00:00+00:00"
            ),
            "weather_source_stale_at_atomic",
        ),
    ],
)
def test_dynamic_weather_signal_requires_causal_fresh_date_aligned_source(
    mutation, expected_reason: str,
) -> None:
    state, _, _ = initialized()
    jumped = atomic(
        generation="g1", captured="2026-08-10T00:05:00+00:00", running_max=31.0,
    )
    mutation(jumped["events"][0])
    state, _, _, _ = run(
        state, jumped, timing(generated="2026-08-10T00:04:00+00:00"),
        datetime(2026, 8, 10, 0, 5, 30, tzinfo=timezone.utc),
    )
    assert lanes(state, "STATION_JUMP_LAG") == []
    evaluations = list(state["evaluations_by_trigger_id"].values())
    assert any(expected_reason in row["reasons"] for row in evaluations)


def test_settlement_source_conflict_blocks_only_hotter_yes_bucket() -> None:
    event = atomic(running_max=32.0)["events"][0]
    event["weather"].update({
        "source_status": "operational_fast_available_history_conflict",
        "official_history_running_daily_max_c": 31.0,
    })
    rows = {row["bucket_label"]: row for row in module._probability_rows(event)}
    reached = module._entry_metrics(event, rows["31"], contract()[0])
    hotter = module._entry_metrics(event, rows["32"], contract()[0])
    assert reached["entry_status"] == "PAPER_ENTRY"
    assert "candidate_above_settlement_source_cap" not in reached["entry_reasons"]
    assert hotter["entry_status"] == "OBSERVATION_ONLY"
    assert "candidate_above_settlement_source_cap" in hotter["entry_reasons"]


def test_normal_pending_hourly_lag_does_not_become_a_synthetic_conflict() -> None:
    event = atomic(running_max=32.0)["events"][0]
    event["weather"].update({
        "source_status": "operational_fast_available_history_pending",
        "official_history_running_daily_max_c": 31.0,
    })
    candidate = {
        row["bucket_label"]: row for row in module._probability_rows(event)
    }["32"]
    metrics = module._entry_metrics(event, candidate, contract()[0])
    assert "candidate_above_settlement_source_cap" not in metrics["entry_reasons"]
    assert metrics["entry_status"] == "PAPER_ENTRY"


def test_settlement_source_advancement_releases_same_hotter_bucket() -> None:
    event = atomic(running_max=32.0)["events"][0]
    event["weather"].update({
        "source_status": "operational_fast_available_history_conflict",
        "official_history_running_daily_max_c": 32.0,
    })
    candidate = {
        row["bucket_label"]: row for row in module._probability_rows(event)
    }["32"]
    metrics = module._entry_metrics(event, candidate, contract()[0])
    assert "candidate_above_settlement_source_cap" not in metrics["entry_reasons"]
    assert metrics["entry_status"] == "PAPER_ENTRY"


def test_bucket_below_proven_settlement_high_water_is_irreversibly_excluded() -> None:
    event = atomic(running_max=31.0)["events"][0]
    event["weather"].update({
        "source_status": "operational_fast_available_history_confirmed",
        "official_history_running_daily_max_c": 31.0,
    })
    candidate = {
        row["bucket_label"]: row for row in module._probability_rows(event)
    }["30"]
    metrics = module._entry_metrics(event, candidate, contract()[0])
    assert metrics["entry_status"] == "OBSERVATION_ONLY"
    assert (
        "candidate_already_excluded_by_settlement_source_high_water"
        in metrics["entry_reasons"]
    )


def test_same_station_aviation_high_water_supports_non_wu_markets() -> None:
    event = atomic(running_max=31.0)["events"][0]
    event["weather"]["aviation_context"] = {
        "station_day_high_water_evidence": {
            "status": "PROVEN",
            "all_observations_retained": True,
            "station": "RPLL",
            "market_station": "RPLL",
            "settlement_station": "RPLL",
            "local_date": "2026-08-10",
            "high_water_observation_utc": "2026-08-09T23:55:00+00:00",
            "capture_utc": "2026-08-10T00:00:00+00:00",
            "retained_station_day_high_water_c": 31.0,
        },
    }
    assert module._settlement_source_high_water_c(event) == pytest.approx(31.0)
    event["weather"]["aviation_context"]["station_day_high_water_evidence"][
        "settlement_station"
    ] = "WRONG"
    assert module._settlement_source_high_water_c(event) is None


def test_wu_settlement_high_water_outranks_hotter_aviation_context() -> None:
    event = atomic(running_max=32.0)["events"][0]
    event["weather"].update({
        "source_status": "operational_fast_available_history_conflict",
        "aviation_context": {
            "station_day_high_water_evidence": {
                "status": "PROVEN",
                "all_observations_retained": True,
                "station": "RPLL",
                "market_station": "RPLL",
                "settlement_station": "RPLL",
                "local_date": "2026-08-10",
                "high_water_observation_utc": "2026-08-09T23:55:00+00:00",
                "capture_utc": "2026-08-10T00:00:00+00:00",
                "retained_station_day_high_water_c": 32.0,
            },
        },
        "wu_intraday_settlement_station_observation": {
            "station": "RPLL",
            "local_date": "2026-08-10",
            "settlement_source_identity_status": "PROVEN",
            "all_observations_retained": True,
            "station_day_max_native": 31.0,
            "station_day_max_observed_at_utc": "2026-08-09T23:50:00+00:00",
            "station_day_max_first_seen_at_utc": "2026-08-10T00:00:00+00:00",
            "station_day_high_water_evidence": {
                "station": "RPLL",
                "local_date": "2026-08-10",
                "native_unit": "C",
                "settlement_source_identity_status": "PROVEN",
            },
        },
    })
    assert module._settlement_source_high_water_c(event) == pytest.approx(31.0)
    candidate = {
        row["bucket_label"]: row for row in module._probability_rows(event)
    }["32"]
    metrics = module._entry_metrics(event, candidate, contract()[0])
    assert "candidate_above_settlement_source_cap" in metrics["entry_reasons"]


def test_invalid_intraday_identity_cannot_create_a_settlement_cap() -> None:
    event = atomic(running_max=32.0)["events"][0]
    event["weather"].update({
        "source_status": "operational_fast_available_history_conflict",
        "wu_intraday_settlement_station_observation": {
            "station": "WRONG",
            "local_date": "2026-08-10",
            "settlement_source_identity_status": "PROVEN",
            "all_observations_retained": True,
            "station_day_max_native": 31.0,
            "station_day_max_observed_at_utc": "2026-08-10T00:00:00+00:00",
            "station_day_max_first_seen_at_utc": "2026-08-10T00:00:00+00:00",
            "station_day_high_water_evidence": {
                "station": "WRONG",
                "local_date": "2026-08-10",
                "native_unit": "C",
                "settlement_source_identity_status": "PROVEN",
            },
        },
    })
    assert module._settlement_source_high_water_c(event) is None
    candidate = {
        row["bucket_label"]: row for row in module._probability_rows(event)
    }["32"]
    metrics = module._entry_metrics(event, candidate, contract()[0])
    assert "settlement_source_conflict_cap_missing" in metrics["entry_reasons"]
    assert metrics["entry_status"] == "OBSERVATION_ONLY"
