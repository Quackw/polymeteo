from __future__ import annotations

import json
import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

from work.build_paper_evidence_health import build, latest_screenshot18_replay


ROOT = Path(__file__).resolve().parents[1]


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_missing_proof_is_explicit_not_green(tmp_path: Path) -> None:
    # Isolate proof absence from the CI runner's unrelated disk utilization.
    report = build(tmp_path, disk_usage=SimpleNamespace(total=1000, used=500, free=500))
    assert report["overall_status"] == "BROKEN"  # missing safety boundary is unsafe
    checks = {row["invariant"]: row for row in report["checks"]}
    assert checks["executor_runtime_health"]["state"] == "NO_EVIDENCE"
    assert checks["weather_to_book_generation"]["state"] == "NO_EVIDENCE"
    assert checks["storage_capacity"]["state"] == "PROVEN"
    assert checks["journal_archive_freshness"]["state"] == "NO_EVIDENCE"
    assert checks["health_input_snapshot"]["state"] == "NO_EVIDENCE"
    assert checks["runtime_code_identity"]["state"] == "NO_EVIDENCE"
    assert checks["city_station_day_contracts"]["state"] == "NO_EVIDENCE"
    assert checks[
        "current_day_operational_official_source_crosscheck"
    ]["state"] == "NO_EVIDENCE"
    assert checks["book_to_entry"]["state"] == "NO_EVIDENCE"
    assert checks["book_to_entry"]["evidence"]["missing_entry_execution_proof"] == 0
    assert checks["v12_four_way_shadow"]["state"] == "NO_EVIDENCE"
    assert checks["v12_frozen_position_book_continuity"]["state"] == "NO_EVIDENCE"
    assert checks["v12_promotion_gate"]["state"] == "NO_EVIDENCE"
    assert checks["screenshot18_causal_replay"]["state"] == "NO_EVIDENCE"
    assert checks["v12_decision_journal"]["state"] == "NO_EVIDENCE"
    assert checks["v11_master_accounting"]["state"] == "NO_EVIDENCE"
    assert checks["official_weather_closeout_passports"]["state"] == "NO_EVIDENCE"
    assert checks["official_weather_contract_freeze"]["state"] == "NO_EVIDENCE"
    assert checks["official_weather_market_settlement_alignment"]["state"] == "NO_EVIDENCE"
    assert checks["official_weather_settlement_source_identity"]["state"] == "NO_EVIDENCE"
    assert checks["v11_v12_causal_comparison"]["state"] == "NO_EVIDENCE"
    assert checks["airport_transition_runtime_contract"]["state"] == "NO_EVIDENCE"
    assert checks["airport_transition_current_contract_replay"]["state"] == "NO_EVIDENCE"
    assert checks["airport_transition_active_entry_quality"]["state"] == "NO_EVIDENCE"
    assert checks["airport_transition_indexed_journal"]["state"] == "NO_EVIDENCE"
    assert checks["airport_transition_master_accounting"]["state"] == "NO_EVIDENCE"
    assert checks["airport_transition_official_settlement_pnl"]["state"] == "NO_EVIDENCE"
    assert checks[
        "airport_transition_strategy_loss_attribution"
    ]["state"] == "NO_EVIDENCE"
    assert checks["airport_transition_entry_execution_receipts"]["state"] == "NO_EVIDENCE"


def test_operational_edge_missing_divergence_input_is_broken(tmp_path: Path) -> None:
    write_json(tmp_path / "operational_edge_shadow_v1/latest.json", {
        "schema_version": "operational_edge_shadow_report_v1",
        "generated_at_utc": "2026-08-25T14:04:00+00:00",
        "status": "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE",
        "health": {
            "state_integrity": "PROVEN", "contract_active": True,
            "forward_only": True, "main_owner_mutations": 0,
            "main_position_mutations": 0, "main_pnl_mutations": 0,
            "owner_blocked_shadow_mutations": 0, "live_order_mutations": 0,
            "telegram_mutations": 0,
        },
        "input_coverage": {
            "status": "BROKEN", "divergence_state_present": False,
            "card_journal_present": True,
            "legacy_canary_fast_input_disabled": True,
            "fast_input_policy": "PROOF_ELIGIBLE_SOURCE_DIVERGENCE_FAST_OPEN_EXACT_BOOK",
        },
    })
    report = build(tmp_path, now=datetime(2026, 8, 25, 14, 5, tzinfo=timezone.utc))
    checks = {row["invariant"]: row for row in report["checks"]}
    assert checks["operational_edge_shadow_v1"]["state"] == "BROKEN"
    assert checks["operational_edge_shadow_v1"]["evidence"]["input_coverage"][
        "divergence_state_present"
    ] is False


def test_source_divergence_shadow_is_separate_safe_health_layer(tmp_path: Path) -> None:
    write_json(tmp_path / "source_divergence_shadow_v1/latest.json", {
        "schema_version": "source_divergence_shadow_report_v1",
        "generated_at_utc": "2026-08-25T15:04:00+00:00",
        "status": "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE",
        "event_count": 1, "independent_station_days": 1,
        "counts": {"SOURCE_DIVERGENCE_PENDING": 1},
        "trading_mutations": 0, "main_strategy_influence": False,
        "shadow_economics_label": "SHADOW ONLY",
        "input_coverage": {"status": "PROVEN"},
    })
    report = build(tmp_path, now=datetime(2026, 8, 25, 15, 5, tzinfo=timezone.utc))
    checks = {row["invariant"]: row for row in report["checks"]}
    assert checks["source_divergence_shadow_v1"]["state"] == "PROVEN"
    assert checks["source_divergence_shadow_v1"]["evidence"]["trading_mutations"] == 0


def test_executor_alert_cannot_be_hidden_by_fresh_sync(tmp_path: Path) -> None:
    now = datetime(2026, 8, 9, 12, 30, tzinfo=timezone.utc)
    executor_root = tmp_path / "executor"
    write_json(
        tmp_path / "executor_state_sync_status.json",
        {
            "status": "ok",
            "synced_at_utc": "2026-08-09T12:29:30+00:00",
        },
    )
    write_json(
        executor_root / "runtime/polymeteo_minute_state.json",
        {
            "generated_at": "2026-08-09T12:29:00+00:00",
            "overall_status": "alert",
            "cycle": {
                "cycle_status": "running",
                "cycle_running_age_seconds": 12796,
            },
            "issues": {"cycle_missing": True, "memory_pressure": True},
            "resources": {
                "memory": {
                    "status": "alert",
                    "current_bytes": 3_000_000_000,
                    "high_bytes": 2_500_000_000,
                    "swap_current_bytes": 536_000_000,
                    "swap_max_bytes": 536_000_000,
                }
            },
        },
    )

    report = build(tmp_path, now=now, executor_root=executor_root)
    row = next(
        check_row
        for check_row in report["checks"]
        if check_row["invariant"] == "executor_runtime_health"
    )

    assert row["state"] == "BROKEN"
    assert row["reason"] == "executor_reports_cycle_or_memory_alert"
    assert row["evidence"]["cycle_running_age_seconds"] == 12796
    assert row["evidence"]["memory_status"] == "alert"


def test_executor_is_proven_only_when_sync_cycle_and_memory_are_fresh(
    tmp_path: Path,
) -> None:
    now = datetime(2026, 8, 9, 12, 30, tzinfo=timezone.utc)
    executor_root = tmp_path / "executor"
    write_json(
        tmp_path / "executor_state_sync_status.json",
        {
            "status": "ok",
            "synced_at_utc": "2026-08-09T12:29:30+00:00",
        },
    )
    write_json(
        executor_root / "runtime/polymeteo_minute_state.json",
        {
            "generated_at": "2026-08-09T12:29:00+00:00",
            "overall_status": "healthy",
            "cycle": {"cycle_status": "success", "cycle_running_age_seconds": None},
            "issues": {"cycle_missing": False, "memory_pressure": False},
            "resources": {"memory": {"status": "healthy"}},
        },
    )

    report = build(tmp_path, now=now, executor_root=executor_root)
    row = next(
        check_row
        for check_row in report["checks"]
        if check_row["invariant"] == "executor_runtime_health"
    )

    assert row["state"] == "PROVEN"
    assert row["reason"] == "executor_cycle_sources_and_memory_are_fresh"


def test_airport_transition_losses_are_classified_without_changing_formula(
    tmp_path: Path,
) -> None:
    write_json(tmp_path / "airport_degree_transition_shadow_v1/state.json", {
        "active_positions": {},
        "closed_positions": {
            "CYYZ|2026-08-07": {
                "strategy": "CONFIRMED_FACT_LAG_YES",
                "side": "YES",
                "bucket_label": "27",
                "official_result_confirmed": True,
                "final_value_per_share": 0.0,
                "position_pnl_after_costs_usd": -1.045,
                "official_weather_final_c": 26.0,
                "entry_timing_evidence": {
                    "phase": "AFTER_EXPECTED_WINDOW",
                    "minutes_to_peak": {"p90": -40},
                },
                "entry_monetary_shadow_contract": {
                    "settlement_source_candidate_confirmation": {
                        "official_history_confirm_status": (
                            "current_day_summary_open"
                        ),
                        "running_daily_max_c": 27.0,
                    },
                },
            },
            "NZWN|2026-08-07": {
                "strategy": "POST_PEAK_UPPER_NO",
                "side": "NO",
                "bucket_label": "12",
                "official_result_confirmed": True,
                "final_value_per_share": 0.0,
                "position_pnl_after_costs_usd": -1.04143,
                "official_weather_final_c": 12.0,
                "entry_timing_evidence": {
                    "phase": "AFTER_EXPECTED_WINDOW",
                    "minutes_to_peak": {"p90": -181},
                },
                "entry_monetary_shadow_contract": {
                    "settlement_source_candidate_confirmation": {
                        "official_history_confirm_status": "row_missing",
                        "running_daily_max_c": None,
                    },
                },
            },
        },
    })

    check_row = {
        row["invariant"]: row for row in build(tmp_path)["checks"]
    }["airport_transition_strategy_loss_attribution"]
    assert check_row["state"] == "PROVEN"
    assert check_row["reason"] == (
        "all_official_losses_classified_without_changing_strategy"
    )
    evidence = check_row["evidence"]
    assert evidence["official_losses"] == 2
    assert evidence["classified_losses"] == 2
    assert evidence["unclassified_losses"] == 0
    assert evidence["loss_class_counts"] == {
        "OPEN_DAY_RUNNING_MAX_REVISED_DOWN": 1,
        "POST_PEAK_CANDIDATE_LATER_REACHED": 1,
    }
    assert evidence["decision_influence"] is False
    assert evidence["formula_changed"] is False
    assert evidence["all_observations_retained"] is True


def test_observation_only_selection_is_not_reported_as_missing_entry_proof(
    tmp_path: Path,
) -> None:
    write_json(tmp_path / "degree_transition_v10_shadow/latest.json", {
        "cases": [{
            "single_monetary_paper_selection": {
                "selection_status": "best_executable_shadow_observation",
                "comparison_role": "current_yes",
            },
        }],
    })

    check_row = next(
        row for row in build(tmp_path)["checks"]
        if row["invariant"] == "book_to_entry"
    )
    assert check_row["state"] == "NO_EVIDENCE"
    assert check_row["evidence"]["selections"] == 1
    assert check_row["evidence"]["observation_only_selections"] == 1
    assert check_row["evidence"]["entry_decision_selections"] == 0
    assert check_row["evidence"]["missing_entry_execution_proof"] == 0


def test_current_source_conflict_is_visible_without_blocking_observations(
    tmp_path: Path,
) -> None:
    generation = "source-conflict-generation"
    quote = {"present": True, "capture_generation_id": generation}
    write_json(tmp_path / "atomic_probability_passport/latest.json", {
        "capture_generation_id": generation,
        "captured_at_utc": "2026-08-07T08:30:00Z",
        "events": [{
            "icao": "NZWN",
            "city": "Wellington",
            "local_date": "2026-08-07",
            "capture_local_date": "2026-08-07",
            "event_slug": "wellington-aug-7",
            "bucket_rule": "nearest_integer",
            "all_observations_retained": True,
            "weather": {
                "market_station": "NZWN",
                "settlement_station": "NZWN",
                "source_status": "operational_fast_available_history_conflict",
                "date_aligned": True,
                "source_observed_at_utc": "2026-08-07T08:20:00Z",
                "source_snapshot_utc": "2026-08-07T08:29:00Z",
                "observation_age_minutes": 10.0,
                "fetch_age_minutes": 1.0,
                "operational_running_daily_max_c": 12.0,
                "official_history_running_daily_max_c": 11.0,
            },
            "model": {"calibration_sample_size": 12},
            "probability_surface": {
                "status": "available",
                "total_probability_mass": 1.0,
                "rows": [{"bucket_label": "12", "probability": 1.0}],
            },
            "ladder_roles": {
                "current_yes": quote,
                "current_no": quote,
                "higher_step_1_yes": quote,
                "higher_step_2_yes": quote,
            },
        }],
    })

    check_row = next(
        row for row in build(tmp_path)["checks"]
        if row["invariant"]
        == "current_day_operational_official_source_crosscheck"
    )

    assert check_row["state"] == "NO_EVIDENCE"
    assert check_row["evidence"]["operational_official_conflicts"] == 1
    assert check_row["evidence"]["operational_official_confirmed"] == 0
    assert check_row["evidence"]["observations_retained"] is True
    assert check_row["evidence"]["decision_influence"] is False
    assert check_row["evidence"]["conflict_station_dates"] == [{
        "station": "NZWN",
        "local_date": "2026-08-07",
        "source_status": "operational_fast_available_history_conflict",
        "operational_running_daily_max_c": 12.0,
        "official_history_running_daily_max_c": 11.0,
        "decision_influence": False,
    }]

    passport_path = tmp_path / "atomic_probability_passport/latest.json"
    payload = json.loads(passport_path.read_text(encoding="utf-8"))
    payload["events"][0]["weather"]["source_status"] = (
        "operational_fast_available_history_pending"
    )
    payload["events"][0]["weather"][
        "official_history_running_daily_max_c"
    ] = None
    write_json(passport_path, payload)

    pending_row = next(
        row for row in build(tmp_path)["checks"]
        if row["invariant"]
        == "current_day_operational_official_source_crosscheck"
    )
    assert pending_row["state"] == "NO_EVIDENCE"
    assert pending_row["evidence"]["official_crosscheck_pending"] == 1
    assert pending_row["evidence"]["operational_official_conflicts"] == 0
    assert pending_row["evidence"]["pending_station_dates"] == [{
        "station": "NZWN",
        "local_date": "2026-08-07",
        "source_status": "operational_fast_available_history_pending",
        "decision_influence": False,
    }]

    payload["events"][0]["weather"]["source_status"] = (
        "metar_running_max_available"
    )
    write_json(passport_path, payload)
    single_source_row = next(
        row for row in build(tmp_path)["checks"]
        if row["invariant"]
        == "current_day_operational_official_source_crosscheck"
    )
    assert single_source_row["state"] == "NO_EVIDENCE"
    assert single_source_row["evidence"]["single_source_or_unverified"] == 1


def test_official_outcome_pnl_is_not_green_before_three_days(
    tmp_path: Path,
) -> None:
    write_json(tmp_path / "degree_transition_v10_forward/report.json", {
        "evidence_gate": {
            "eligible_officially_closed": 46,
            "independent_days": 2,
            "required_closed": 20,
            "required_days": 3,
            "met": False,
        },
    })

    check_row = next(
        row for row in build(tmp_path)["checks"]
        if row["invariant"] == "official_outcome_to_pnl"
    )
    assert check_row["state"] == "NO_EVIDENCE"
    assert check_row["reason"] == (
        "official_outcome_pnl_sample_below_closed_or_day_requirement"
    )
    assert check_row["evidence"]["recomputed_gate_met"] is False


def test_official_outcome_pnl_requires_consistent_reported_gate(
    tmp_path: Path,
) -> None:
    report_path = tmp_path / "degree_transition_v10_forward/report.json"
    write_json(report_path, {
        "evidence_gate": {
            "eligible_officially_closed": 20,
            "independent_days": 3,
            "required_closed": 20,
            "required_days": 3,
            "met": True,
        },
    })
    check_row = next(
        row for row in build(tmp_path)["checks"]
        if row["invariant"] == "official_outcome_to_pnl"
    )
    assert check_row["state"] == "PROVEN"

    payload = json.loads(report_path.read_text(encoding="utf-8"))
    payload["evidence_gate"]["met"] = False
    write_json(report_path, payload)
    check_row = next(
        row for row in build(tmp_path)["checks"]
        if row["invariant"] == "official_outcome_to_pnl"
    )
    assert check_row["state"] == "BROKEN"
    assert check_row["reason"] == "reported_evidence_gate_disagrees_with_counts"


def test_replacement_observer_is_not_green_without_proven_transition(
    tmp_path: Path,
) -> None:
    safety = {
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "telegram_sent": False,
        "orders_sent": False,
        "live_changed": False,
        "risk_changed": False,
    }
    path = tmp_path / "v12_replacement_economics_observer/latest.json"
    write_json(path, {
        "status": "PROVEN",
        "evidence_status": "NO_EVIDENCE",
        "epoch_id": "test",
        "summary": {
            "source_records": 1,
            "selected_events": 2,
            "selection_transitions": 0,
            "proven_replacements": 0,
        },
        "safety": safety,
    })
    check_row = next(
        row for row in build(tmp_path)["checks"]
        if row["invariant"] == "v12_counterfactual_replacement_economics"
    )
    assert check_row["state"] == "NO_EVIDENCE"

    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["evidence_status"] = "PROVEN"
    payload["summary"]["selection_transitions"] = 1
    payload["summary"]["proven_replacements"] = 1
    write_json(path, payload)
    check_row = next(
        row for row in build(tmp_path)["checks"]
        if row["invariant"] == "v12_counterfactual_replacement_economics"
    )
    assert check_row["state"] == "PROVEN"

    payload["safety"]["orders_sent"] = True
    write_json(path, payload)
    check_row = next(
        row for row in build(tmp_path)["checks"]
        if row["invariant"] == "v12_counterfactual_replacement_economics"
    )
    assert check_row["state"] == "BROKEN"


def test_frozen_position_book_continuity_is_generation_linked_and_role_isolated(
    tmp_path: Path,
) -> None:
    generation = "generation-1"
    retained = {
        "token_id": "frozen-token",
        "tracked_shadow_position": True,
        "market_roster_target": False,
        "decision_influence": False,
        "capture_generation_id": generation,
    }
    alternatives = {
        role: {"quote": {"token_id": f"{role}-token"}}
        for role in (
            "current_yes", "current_no",
            "higher_step_1_yes", "higher_step_2_yes",
        )
    }
    write_json(tmp_path / "temperature_ladder_books/status.json", {
        "capture_generation_id": generation,
        "captured_at_utc": "2026-08-08T12:00:00Z",
        "tracked_shadow_position_targets": 1,
        "tracked_shadow_position_books_ok": 1,
        "tracked_shadow_position_books_missing": 0,
    })
    write_json(tmp_path / "atomic_probability_passport/latest.json", {
        "capture_generation_id": generation,
        "generated_at_utc": "2026-08-08T12:00:00Z",
        "events": [{
            "capture_generation_id": generation,
            "station": "CYYZ",
            "local_date": "2026-08-08",
            "retained_position_quotes": [retained],
        }],
    })
    write_json(tmp_path / "source_aligned_v12_shadow/latest.json", {
        "capture_generation_id": generation,
        "generated_at_utc": "2026-08-08T12:00:00Z",
        "events": [{
            "capture_generation_id": generation,
            "station": "CYYZ",
            "local_date": "2026-08-08",
            "alternatives": alternatives,
            "retained_position_quotes": [retained],
        }],
    })

    now = datetime(2026, 8, 8, 12, 1, tzinfo=timezone.utc)
    checks = {
        row["invariant"]: row
        for row in build(tmp_path, now=now)["checks"]
    }
    continuity = checks["v12_frozen_position_book_continuity"]
    assert continuity["state"] == "PROVEN"
    assert continuity["evidence"]["tracked_books_ok"] == 1
    assert continuity["evidence"]["atomic_contract_violations"] == []

    payload = json.loads(
        (tmp_path / "source_aligned_v12_shadow/latest.json").read_text()
    )
    payload["events"][0]["alternatives"]["current_yes"]["quote"][
        "token_id"
    ] = "frozen-token"
    write_json(tmp_path / "source_aligned_v12_shadow/latest.json", payload)
    # The v12 presentation layer must independently keep the retained token
    # outside its four monetary alternatives.
    checks = {
        row["invariant"]: row
        for row in build(tmp_path, now=now)["checks"]
    }
    assert checks["v12_frozen_position_book_continuity"]["state"] == "BROKEN"

    # Atomic uses ladder_roles rather than v12 alternatives.  Its independent
    # role boundary must reject the same evidence-only token too.
    atomic_payload = json.loads(
        (tmp_path / "atomic_probability_passport/latest.json").read_text()
    )
    atomic_payload["events"][0]["ladder_roles"] = {
        "current_yes": {"token_id": "frozen-token"},
    }
    write_json(tmp_path / "atomic_probability_passport/latest.json", atomic_payload)
    checks = {
        row["invariant"]: row
        for row in build(tmp_path, now=now)["checks"]
    }
    assert checks["v12_frozen_position_book_continuity"]["state"] == "BROKEN"


def test_frozen_book_aligned_future_timestamps_are_broken(
    tmp_path: Path,
) -> None:
    generation = "generation-1"
    retained = {
        "token_id": "frozen-token",
        "tracked_shadow_position": True,
        "market_roster_target": False,
        "decision_influence": False,
        "capture_generation_id": generation,
    }
    write_json(tmp_path / "temperature_ladder_books/status.json", {
        "capture_generation_id": generation,
        "captured_at_utc": "2026-08-09T12:00:00Z",
        "tracked_shadow_position_targets": 1,
        "tracked_shadow_position_books_ok": 1,
        "tracked_shadow_position_books_missing": 0,
    })
    for path in (
        "atomic_probability_passport/latest.json",
        "source_aligned_v12_shadow/latest.json",
    ):
        write_json(tmp_path / path, {
            "capture_generation_id": generation,
            "generated_at_utc": "2026-08-09T12:00:00Z",
            "events": [{
                "capture_generation_id": generation,
                "station": "CYYZ",
                "local_date": "2026-08-08",
                "retained_position_quotes": [retained],
            }],
        })
    now = datetime(2026, 8, 8, 12, 0, tzinfo=timezone.utc)
    check = next(
        row for row in build(tmp_path, now=now)["checks"]
        if row["invariant"] == "v12_frozen_position_book_continuity"
    )
    assert check["state"] == "BROKEN"
    assert check["evidence"]["timestamps_not_future"] is False
    assert check["evidence"]["timestamp_future"] is True


def test_frozen_position_book_continuity_requires_exact_cross_layer_identity(
    tmp_path: Path,
) -> None:
    generation = "generation-1"
    write_json(tmp_path / "temperature_ladder_books/status.json", {
        "capture_generation_id": generation,
        "captured_at_utc": "2026-08-05T12:00:00Z",
        "tracked_shadow_position_targets": 1,
        "tracked_shadow_position_books_ok": 1,
        "tracked_shadow_position_books_missing": 0,
    })
    for path, token in (
        ("atomic_probability_passport/latest.json", "token-a"),
        ("source_aligned_v12_shadow/latest.json", "token-b"),
    ):
        write_json(tmp_path / path, {
            "capture_generation_id": generation,
            "events": [{
                "capture_generation_id": generation,
                "station": "CYYZ",
                "local_date": "2026-08-08",
                "retained_position_quotes": [{
                    "token_id": token,
                    "tracked_shadow_position": True,
                    "market_roster_target": False,
                    "decision_influence": False,
                    "capture_generation_id": generation,
                }],
            }],
        })
    check = next(
        row for row in build(tmp_path)["checks"]
        if row["invariant"] == "v12_frozen_position_book_continuity"
    )
    assert check["state"] == "BROKEN"
    assert check["evidence"]["atomic_tracked_identities"] != check["evidence"][
        "v12_tracked_identities"
    ]


def test_frozen_position_books_without_capture_targets_are_broken(
    tmp_path: Path,
) -> None:
    generation = "generation-1"
    retained = {
        "token_id": "orphan-token",
        "tracked_shadow_position": True,
        "market_roster_target": False,
        "decision_influence": False,
        "capture_generation_id": generation,
    }
    write_json(tmp_path / "temperature_ladder_books/status.json", {
        "capture_generation_id": generation,
        "tracked_shadow_position_targets": 0,
        "tracked_shadow_position_books_ok": 0,
        "tracked_shadow_position_books_missing": 0,
    })
    for path in (
        "atomic_probability_passport/latest.json",
        "source_aligned_v12_shadow/latest.json",
    ):
        write_json(tmp_path / path, {
            "capture_generation_id": generation,
            "events": [{
                "capture_generation_id": generation,
                "station": "CYYZ",
                "local_date": "2026-08-08",
                "retained_position_quotes": [retained],
            }],
        })
    check = next(
        row for row in build(tmp_path)["checks"]
        if row["invariant"] == "v12_frozen_position_book_continuity"
    )
    assert check["state"] == "BROKEN"


def test_frozen_book_writer_transition_is_no_evidence_not_broken(
    tmp_path: Path,
) -> None:
    retained = {
        "token_id": "frozen-token",
        "tracked_shadow_position": True,
        "market_roster_target": False,
        "decision_influence": False,
        "capture_generation_id": "old-generation",
    }
    write_json(tmp_path / "temperature_ladder_books/status.json", {
        "capture_generation_id": "new-generation",
        "captured_at_utc": "2026-08-08T12:00:30Z",
        "tracked_shadow_position_targets": 1,
        "tracked_shadow_position_books_ok": 1,
        "tracked_shadow_position_books_missing": 0,
    })
    for path in (
        "atomic_probability_passport/latest.json",
        "source_aligned_v12_shadow/latest.json",
    ):
        write_json(tmp_path / path, {
            "capture_generation_id": "old-generation",
            "generated_at_utc": "2026-08-08T12:00:00Z",
            "events": [{
                "capture_generation_id": "old-generation",
                "station": "CYYZ",
                "local_date": "2026-08-08",
                "retained_position_quotes": [retained],
            }],
        })
    now = datetime(2026, 8, 8, 12, 1, tzinfo=timezone.utc)
    check = next(
        row for row in build(tmp_path, now=now)["checks"]
        if row["invariant"] == "v12_frozen_position_book_continuity"
    )
    assert check["state"] == "NO_EVIDENCE"
    assert check["reason"] == (
        "tracked_frozen_position_book_generation_transition_pending"
    )
    assert check["evidence"]["transition_pending"] is True
    assert check["evidence"]["transition_grace_minutes"] == 6.0


def test_frozen_book_persistent_generation_mismatch_is_broken(
    tmp_path: Path,
) -> None:
    retained = {
        "token_id": "frozen-token",
        "tracked_shadow_position": True,
        "market_roster_target": False,
        "decision_influence": False,
        "capture_generation_id": "old-generation",
    }
    write_json(tmp_path / "temperature_ladder_books/status.json", {
        "capture_generation_id": "new-generation",
        "captured_at_utc": "2026-08-08T11:52:00Z",
        "tracked_shadow_position_targets": 1,
        "tracked_shadow_position_books_ok": 1,
        "tracked_shadow_position_books_missing": 0,
    })
    for path in (
        "atomic_probability_passport/latest.json",
        "source_aligned_v12_shadow/latest.json",
    ):
        write_json(tmp_path / path, {
            "capture_generation_id": "old-generation",
            "generated_at_utc": "2026-08-08T11:52:30Z",
            "events": [{
                "capture_generation_id": "old-generation",
                "station": "CYYZ",
                "local_date": "2026-08-08",
                "retained_position_quotes": [retained],
            }],
        })
    now = datetime(2026, 8, 8, 12, 1, tzinfo=timezone.utc)
    check = next(
        row for row in build(tmp_path, now=now)["checks"]
        if row["invariant"] == "v12_frozen_position_book_continuity"
    )
    assert check["state"] == "BROKEN"
    assert check["evidence"]["transition_pending"] is False


def test_frozen_book_future_generation_timestamps_are_broken(
    tmp_path: Path,
) -> None:
    retained = {
        "token_id": "frozen-token",
        "tracked_shadow_position": True,
        "market_roster_target": False,
        "decision_influence": False,
        "capture_generation_id": "old-generation",
    }
    write_json(tmp_path / "temperature_ladder_books/status.json", {
        "capture_generation_id": "new-generation",
        "captured_at_utc": "2026-08-09T12:00:00Z",
        "tracked_shadow_position_targets": 1,
        "tracked_shadow_position_books_ok": 1,
        "tracked_shadow_position_books_missing": 0,
    })
    for path in (
        "atomic_probability_passport/latest.json",
        "source_aligned_v12_shadow/latest.json",
    ):
        write_json(tmp_path / path, {
            "capture_generation_id": "old-generation",
            "generated_at_utc": "2026-08-09T12:00:00Z",
            "events": [{
                "capture_generation_id": "old-generation",
                "station": "CYYZ",
                "local_date": "2026-08-08",
                "retained_position_quotes": [retained],
            }],
        })
    now = datetime(2026, 8, 8, 12, 0, tzinfo=timezone.utc)
    check = next(
        row for row in build(tmp_path, now=now)["checks"]
        if row["invariant"] == "v12_frozen_position_book_continuity"
    )
    assert check["state"] == "BROKEN"
    assert check["evidence"]["transition_pending"] is False
    assert check["evidence"]["timestamps_not_future"] is False


def test_frozen_position_missing_bid_book_is_no_evidence_not_green(
    tmp_path: Path,
) -> None:
    write_json(tmp_path / "temperature_ladder_books/status.json", {
        "capture_generation_id": "generation-1",
        "tracked_shadow_position_targets": 1,
        "tracked_shadow_position_books_ok": 0,
        "tracked_shadow_position_books_missing": 1,
    })
    check_row = next(
        row for row in build(tmp_path)["checks"]
        if row["invariant"] == "v12_frozen_position_book_continuity"
    )
    assert check_row["state"] == "NO_EVIDENCE"
    assert check_row["evidence"]["tracked_books_missing"] == 1


def test_current_contract_replay_with_live_side_effect_is_broken(
    tmp_path: Path,
) -> None:
    write_json(
        tmp_path / "airport_degree_transition_shadow_v1/state.json",
        {"accounting_contract_version": "airport_transition_money_contract_v5"},
    )
    write_json(
        tmp_path / "airport_degree_transition_shadow_v1/replays/latest.json",
        {
            "snapshot_count": 1,
            "negative_set_preserved": True,
            "winner_only_selection": False,
            "health_counts": {"BROKEN": 0},
            "final_shadow_state": {
                "accounting_contract_version": "airport_transition_money_contract_v5",
            },
            "input_provenance": {
                "atomic_snapshot_set": {"status": "PROVEN"},
                "timing": {"status": "PROVEN"},
            },
            "safety": {
                "paper_only": True,
                "shadow_only": True,
                "orders_sent": False,
                "telegram_sent": False,
                "live_changed": True,
                "risk_changed": False,
            },
        },
    )
    checks = {row["invariant"]: row for row in build(tmp_path)["checks"]}
    replay = checks["airport_transition_current_contract_replay"]
    assert replay["state"] == "BROKEN"
    assert replay["evidence"]["safety_status"] == "BROKEN"


def test_current_contract_replay_retains_rejected_calibration_inputs(
    tmp_path: Path,
) -> None:
    write_json(
        tmp_path / "airport_degree_transition_shadow_v1/state.json",
        {"accounting_contract_version": "airport_transition_money_contract_v5"},
    )
    write_json(
        tmp_path / "airport_degree_transition_shadow_v1/replays/latest.json",
        {
            "snapshot_count": 20,
            "negative_set_preserved": True,
            "winner_only_selection": False,
            "health_counts": {"BROKEN": 3, "NO_EVIDENCE": 17, "PROVEN": 0},
            "broken_invariant_counts": {
                "station_specific_calibration_compatibility": 3,
            },
            "final_shadow_state": {
                "accounting_contract_version": "airport_transition_money_contract_v5",
            },
            "input_provenance": {
                "atomic_snapshot_set": {"status": "PROVEN"},
                "timing": {"status": "PROVEN"},
            },
            "safety": {
                "paper_only": True,
                "shadow_only": True,
                "orders_sent": False,
                "telegram_sent": False,
                "live_changed": False,
                "risk_changed": False,
            },
        },
    )
    replay = {
        row["invariant"]: row for row in build(tmp_path)["checks"]
    }["airport_transition_current_contract_replay"]
    assert replay["state"] == "PROVEN"
    assert replay["evidence"]["retained_negative_input_broken_invariants"] == {
        "station_specific_calibration_compatibility": 3,
    }
    assert replay["evidence"]["unexpected_broken_invariants"] == {}


def test_screenshot18_replay_remains_no_evidence_until_all_inputs_are_causal(
    tmp_path: Path,
) -> None:
    write_json(tmp_path / "screenshot18_causal_replay_v33.json", {
        "case_count": 18,
        "snapshot_count": 770,
        "negative_set_preserved": True,
        "winner_only_selection": False,
        "money_movement_count": 0,
        "officially_scored_cases": 0,
        "safety": {
            "live_changed": False,
            "orders_sent": False,
            "paper_only": True,
            "risk_changed": False,
            "shadow_only": True,
            "telegram_sent": False,
        },
        "case_results": [
            {
                "causal_replay_input_status": "PROVEN" if index < 5 else "NO_EVIDENCE",
                "icao": f"TEST{index:02d}",
                "local_date": "2026-07-31",
                "missing_input_evidence": (
                    [] if index < 5 else ["same_generation_weather_model_books"]
                ),
                "official_weather_final_status": "PROVEN",
                "official_market_settlement_status": "PROVEN",
            }
            for index in range(18)
        ],
    })

    report = build(tmp_path)
    row = next(
        item for item in report["checks"]
        if item["invariant"] == "screenshot18_causal_replay"
    )

    assert row["state"] == "NO_EVIDENCE"
    assert row["reason"] == "replay_completed_but_historical_causal_inputs_incomplete"
    assert row["evidence"]["cases"] == 18
    assert row["evidence"]["causal_input_proven"] == 5
    assert row["evidence"]["causal_input_no_evidence"] == 13
    assert row["evidence"]["official_weather_proven"] == 18
    assert row["evidence"]["official_market_settlement_proven"] == 18
    assert row["evidence"]["paper_pnl_status"] == "NO_EVIDENCE"
    assert row["evidence"]["missing_input_counts"] == {
        "same_generation_weather_model_books": 13,
    }
    assert len(row["evidence"]["no_evidence_station_dates"]) == 13
    assert row["evidence"]["no_evidence_station_dates"][0] == {
        "station": "TEST05",
        "local_date": "2026-07-31",
        "missing_input_evidence": ["same_generation_weather_model_books"],
    }


def test_screenshot18_replay_uses_highest_version_not_refreshed_old_mtime(
    tmp_path: Path,
) -> None:
    guarded = tmp_path / "screenshot18_causal_replay_v39_station_day_guard.json"
    stale_false_positive = (
        tmp_path / "screenshot18_causal_replay_v10_opkc_raw.json"
    )
    write_json(guarded, {
        "generated_at_utc": "2026-08-07T10:42:41+00:00",
        "marker": "five_of_eighteen_station_day_guard",
    })
    write_json(stale_false_positive, {
        "generated_at_utc": "2026-08-07T09:36:37+00:00",
        "marker": "obsolete_six_of_eighteen",
    })
    newer_mtime = guarded.stat().st_mtime + 3600
    os.utime(stale_false_positive, (newer_mtime, newer_mtime))

    selected_path, selected = latest_screenshot18_replay(tmp_path)

    assert selected_path == guarded
    assert selected["marker"] == "five_of_eighteen_station_day_guard"


def test_critical_storage_pressure_is_broken_before_writes_fail(
    tmp_path: Path,
) -> None:
    report = build(
        tmp_path,
        disk_usage=SimpleNamespace(total=1000, used=960, free=40),
    )
    row = next(
        item for item in report["checks"]
        if item["invariant"] == "storage_capacity"
    )
    assert row["state"] == "BROKEN"
    assert row["reason"] == "output_filesystem_at_or_above_critical_capacity"
    assert row["evidence"]["used_percent"] == 96.0
    assert row["evidence"]["decision_influence"] is False


def test_storage_warning_starts_before_server_reaches_old_85_percent_boundary(
    tmp_path: Path,
) -> None:
    report = build(
        tmp_path,
        disk_usage=SimpleNamespace(total=1000, used=830, free=170),
    )
    row = next(
        item for item in report["checks"]
        if item["invariant"] == "storage_capacity"
    )
    assert row["state"] == "NO_EVIDENCE"
    assert row["reason"] == "output_filesystem_capacity_warning"
    assert row["evidence"]["warning_percent"] == 80.0
    assert row["evidence"]["critical_percent"] == 92.0


def test_fresh_verified_archive_cycle_is_proven_and_errors_are_broken(
    tmp_path: Path,
) -> None:
    write_json(tmp_path / "JOURNAL_ARCHIVE_REPORT.json", {
        "generated_at_utc": "2026-08-08T02:45:00+00:00",
        "mode": "apply",
        "error_count": 0,
        "archived_count": 4,
        "deferred_count": 0,
        "saved_bytes": 9_000_000_000,
    })
    now = datetime(2026, 8, 8, 18, 0, tzinfo=timezone.utc)
    row = next(
        item for item in build(tmp_path, now=now)["checks"]
        if item["invariant"] == "journal_archive_freshness"
    )
    assert row["state"] == "PROVEN"
    assert row["evidence"]["archived_count"] == 4

    write_json(tmp_path / "JOURNAL_ARCHIVE_REPORT.json", {
        "generated_at_utc": "2026-08-08T02:45:00+00:00",
        "mode": "apply",
        "error_count": 1,
    })
    row = next(
        item for item in build(tmp_path, now=now)["checks"]
        if item["invariant"] == "journal_archive_freshness"
    )
    assert row["state"] == "BROKEN"
    assert row["reason"] == "journal_archive_report_contains_errors"


def test_fresh_archive_with_retryable_open_source_is_not_false_green(
    tmp_path: Path,
) -> None:
    write_json(tmp_path / "JOURNAL_ARCHIVE_REPORT.json", {
        "generated_at_utc": "2026-08-08T17:55:00+00:00",
        "mode": "apply",
        "error_count": 0,
        "archived_count": 0,
        "retryable_count": 1,
        "retryable_bytes": 5_588_435_730,
        "rows": [{
            "status": "skipped_open",
            "retryable": True,
            "source_bytes": 5_588_435_730,
        }],
    })
    now = datetime(2026, 8, 8, 18, 0, tzinfo=timezone.utc)

    row = next(
        item for item in build(tmp_path, now=now)["checks"]
        if item["invariant"] == "journal_archive_freshness"
    )

    assert row["state"] == "NO_EVIDENCE"
    assert row["reason"] == (
        "journal_archive_retry_required_for_open_or_changed_sources"
    )
    assert row["evidence"]["retryable_count"] == 1
    assert row["evidence"]["retryable_bytes"] == 5_588_435_730


def test_partial_official_closeout_coverage_is_not_green(tmp_path: Path) -> None:
    write_json(tmp_path / "official_weather_closeouts/latest.json", {
        "passports": {
            "KSFO|2026-07-30": {
                "status": "PROVEN",
                "source_finalized": True,
                "date_aligned": True,
                "station_aligned": True,
                "official_daily_max_c": 22.0,
            },
            "ZBAA|2026-07-31": {
                "status": "NO_EVIDENCE",
                "source_finalized": False,
                "date_aligned": False,
                "station_aligned": True,
                "official_daily_max_c": None,
            },
        }
    })

    report = build(tmp_path)
    check_row = next(
        row for row in report["checks"]
        if row["invariant"] == "official_weather_closeout_passports"
    )
    assert check_row["state"] == "NO_EVIDENCE"
    assert check_row["reason"] == (
        "one_or_more_station_date_official_weather_closeouts_lack_evidence"
    )
    assert check_row["evidence"] == {
        "total_passports": 2,
        "requested_this_refresh": None,
        "retained_unrequested": None,
        "proven_total": 1,
        "no_evidence_total": 1,
        "expected_pending": 0,
        "observation_only_without_market_contract": 0,
        "unexpected_missing": 1,
    }
    checks = {row["invariant"]: row for row in report["checks"]}
    assert checks["official_weather_contract_freeze"]["state"] == "BROKEN"


def test_not_due_official_closeouts_are_explicit_pending_not_missing(
    tmp_path: Path,
) -> None:
    write_json(tmp_path / "official_weather_closeouts/latest.json", {
        "summary": {"requested": 2, "retained_unrequested": 1},
        "passports": {
            "EPWA|2026-08-06": {
                "status": "NO_EVIDENCE",
                "reason": "station_day_registered_closeout_not_due",
            },
            "HKO|2026-08-06": {
                "status": "NO_EVIDENCE",
                "reason": "hko_final_not_published",
            },
        },
    })

    report = build(tmp_path)
    check_row = next(
        row for row in report["checks"]
        if row["invariant"] == "official_weather_closeout_passports"
    )
    assert check_row["state"] == "NO_EVIDENCE"
    assert check_row["reason"] == (
        "registered_closeouts_pending_or_observation_only_no_overdue_gap"
    )
    assert check_row["evidence"] == {
        "total_passports": 2,
        "requested_this_refresh": 2,
        "retained_unrequested": 1,
        "proven_total": 0,
        "no_evidence_total": 2,
        "expected_pending": 2,
        "observation_only_without_market_contract": 0,
        "unexpected_missing": 0,
    }


def test_preliminary_noaa_closeout_is_expected_pending_not_missing(
    tmp_path: Path,
) -> None:
    write_json(tmp_path / "official_weather_closeouts/latest.json", {
        "summary": {"requested": 1, "retained_unrequested": 0},
        "passports": {
            "LTFM|2026-08-06": {
                "status": "PARTIAL",
                "reason": "noaa_wrh_daily_max_preliminary_not_finalized",
                "source_finalized": False,
                "date_aligned": True,
                "station_aligned": True,
                "official_daily_max_c": 31.0,
            },
        },
    })

    check_row = next(
        row for row in build(tmp_path)["checks"]
        if row["invariant"] == "official_weather_closeout_passports"
    )
    assert check_row["state"] == "NO_EVIDENCE"
    assert check_row["reason"] == (
        "registered_closeouts_pending_or_observation_only_no_overdue_gap"
    )
    assert check_row["evidence"]["expected_pending"] == 1
    assert check_row["evidence"]["unexpected_missing"] == 0


def test_observation_only_station_day_is_not_an_unexpected_closeout_gap(
    tmp_path: Path,
) -> None:
    write_json(tmp_path / "official_weather_closeouts/latest.json", {
        "summary": {"requested": 1, "retained_unrequested": 0},
        "passports": {
            "ZGGG|2026-08-08": {
                "status": "NO_EVIDENCE",
                "reason": (
                    "observation_only_station_day_without_market_contract"
                ),
                "request_origins": ["observation_board"],
                "observed_event_slugs": [],
                "source_finalized": False,
            },
        },
    })
    check_row = next(
        row for row in build(tmp_path)["checks"]
        if row["invariant"] == "official_weather_closeout_passports"
    )
    assert check_row["state"] == "NO_EVIDENCE"
    assert check_row["reason"] == (
        "registered_closeouts_pending_or_observation_only_no_overdue_gap"
    )
    assert check_row["evidence"][
        "observation_only_without_market_contract"
    ] == 1
    assert check_row["evidence"]["expected_pending"] == 0
    assert check_row["evidence"]["unexpected_missing"] == 0


def test_midnight_rollover_is_explicit_expected_pending_not_generic_gap(
    tmp_path: Path,
) -> None:
    generation = "rollover-generation"
    quote = {"present": True, "capture_generation_id": generation}
    write_json(tmp_path / "atomic_probability_passport/latest.json", {
        "capture_generation_id": generation,
        "captured_at_utc": "2026-08-06T21:15:00Z",
        "events": [{
            "icao": "EFHK",
            "station": "EFHK",
            "city": "Helsinki",
            "local_date": "2026-08-07",
            "capture_local_date": "2026-08-07",
            "event_slug": "highest-temperature-in-helsinki-on-august-7-2026",
            "bucket_rule": "nearest_integer",
            "all_observations_retained": True,
            "weather": {
                "market_station": "EFHK",
                "settlement_station": "EFHK",
                "source_status": "source_missing",
                "date_aligned": True,
                "observation_age_minutes": None,
                "fetch_age_minutes": 0.0,
            },
            "model": {
                "calibration_method": "station_error_calibration_v1",
                "calibration_sample_size": 12,
            },
            "probability_surface": {
                "status": "available",
                "total_probability_mass": 1.0,
                "rows": [{"bucket_label": "20", "probability": 1.0}],
            },
            "ladder_roles": {
                "current_yes": quote,
                "current_no": quote,
                "higher_step_1_yes": quote,
                "higher_step_2_yes": quote,
            },
        }],
    })

    check_row = next(
        row for row in build(tmp_path)["checks"]
        if row["invariant"] == "city_station_day_contracts"
    )
    assert check_row["state"] == "NO_EVIDENCE"
    assert check_row["reason"] == (
        "station_day_sources_pending_first_local_observation_no_contradiction"
    )
    assert check_row["evidence"]["expected_source_day_rollover_pending"] == 1


def test_contract_freeze_is_visible_without_false_initial_publication_proof(
    tmp_path: Path,
) -> None:
    write_json(tmp_path / "official_weather_closeouts/latest.json", {
        "passports": {
            "HKO|2026-08-03": {
                "status": "PROVEN",
                "source_finalized": True,
                "date_aligned": True,
                "station_aligned": True,
                "official_daily_max_c": 28.4,
                "market_contract_freeze_policy": (
                    "first_published_value_no_later_revisions"
                ),
                "market_contract_freeze_evidence_basis": (
                    "first_proven_provider_value_observed_by_collector"
                ),
                "market_contract_frozen_at_utc": "2026-08-04T01:00:00Z",
                "market_contract_frozen_official_daily_max_c": 28.4,
                "market_contract_initial_publication_status": "NO_EVIDENCE",
                "official_source_revision_observations": [{
                    "official_daily_max_c": 28.6,
                    "decision_influence": False,
                }],
            },
        },
    })

    report = build(tmp_path)
    row = next(
        item for item in report["checks"]
        if item["invariant"] == "official_weather_contract_freeze"
    )
    assert row["state"] == "NO_EVIDENCE"
    assert row["reason"] == (
        "contract_freeze_present_but_initial_publication_not_causally_proven"
    )
    assert row["evidence"] == {
        "proven_finals": 1,
        "freeze_valid": 1,
        "freeze_invalid": 0,
        "initial_publication_proven": 0,
        "initial_publication_no_evidence": 1,
        "retained_revision_observations": 1,
    }


def test_invalid_collector_first_seen_transition_is_broken(tmp_path: Path) -> None:
    write_json(tmp_path / "official_weather_closeouts/latest.json", {
        "passports": {
            "LIMC|2026-08-03": {
                "status": "PROVEN",
                "source_finalized": True,
                "date_aligned": True,
                "station_aligned": True,
                "official_daily_max_c": 31.0,
                "market_contract_freeze_policy": (
                    "first_published_value_no_later_revisions"
                ),
                "market_contract_freeze_evidence_basis": (
                    "first_proven_provider_value_observed_by_collector"
                ),
                "market_contract_frozen_at_utc": "2026-08-04T01:00:00Z",
                "market_contract_frozen_official_daily_max_c": 31.0,
                "market_contract_initial_publication_status": "NO_EVIDENCE",
                "collector_first_seen_final_transition_status": "PROVEN",
                "collector_first_seen_final_transition": {
                    "polling_gap_minutes": 31.0,
                    "provider_exact_publication_time_proven": False,
                },
            },
        },
    })
    report = build(tmp_path)
    row = next(
        item for item in report["checks"]
        if item["invariant"] == "official_weather_collector_first_seen_final"
    )
    assert row["state"] == "BROKEN"
    assert row["reason"] == "collector_first_seen_transition_evidence_invalid"


def test_weather_to_official_market_payout_mismatch_breaks_health(
    tmp_path: Path,
) -> None:
    write_json(tmp_path / "official_weather_closeouts/latest.json", {
        "passports": {
            "WSSS|2026-08-04": {
                "status": "PROVEN",
                "source_finalized": True,
                "date_aligned": True,
                "station_aligned": True,
                "official_daily_max_c": 33.0,
                "control_case_ids": ["SINGAPORE_CONTROL"],
                "market_settlement_reconciliation": {
                    "status": "BROKEN",
                    "official_source_bucket": "33",
                    "official_market_bucket": "32",
                },
            },
        },
    })

    report = build(tmp_path)
    checks = {row["invariant"]: row for row in report["checks"]}
    assert report["overall_status"] == "BROKEN"
    assert checks["official_weather_market_settlement_alignment"]["state"] == "BROKEN"
    assert checks["official_weather_market_settlement_alignment"]["evidence"] == {
        "controls": 1, "proven": 0, "broken": 1, "no_evidence": 0,
    }


def test_declared_wu_url_station_identity_conflict_is_not_false_green(
    tmp_path: Path,
) -> None:
    write_json(tmp_path / "official_weather_closeouts/latest.json", {
        "passports": {
            "ZGSZ|2026-08-04": {
                "station": "ZGSZ",
                "market_date": "2026-08-04",
                "status": "PROVEN",
                "source_finalized": True,
                "date_aligned": True,
                "station_aligned": True,
                "official_daily_max_c": 31.0,
                "official_source_family": (
                    "wu_web_history_station_observations"
                ),
                "settlement_source_identity_status": "BROKEN",
                "settlement_source_identity_reason": (
                    "declared_wu_history_page_resolves_to_"
                    "non_airport_observation"
                ),
            },
        },
    })

    report = build(tmp_path)
    checks = {row["invariant"]: row for row in report["checks"]}
    row = checks["official_weather_settlement_source_identity"]
    assert report["overall_status"] == "BROKEN"
    assert row["state"] == "BROKEN"
    assert row["reason"] == (
        "declared_settlement_url_resolves_to_non_airport_observation"
    )
    assert row["evidence"] == {
        "assessed": 1,
        "proven": 0,
        "broken": 1,
        "no_evidence": 0,
        "conflict_station_dates": ["ZGSZ|2026-08-04"],
    }


def test_shenzhen_dual_source_requires_explicit_role_separation(
    tmp_path: Path,
) -> None:
    passport = {
        "station": "ZGSZ",
        "market_date": "2026-08-04",
        "status": "PROVEN",
        "source_finalized": True,
        "date_aligned": True,
        "station_aligned": True,
        "official_daily_max_c": 31.0,
        "official_source_family": "wu_web_history_station_observations",
        "settlement_source_identity_status": "PROVEN",
        "physical_station_identity_status": "PROVEN",
    }
    write_json(tmp_path / "official_weather_closeouts/latest.json", {
        "passports": {"ZGSZ|2026-08-04": passport},
    })

    report = build(tmp_path)
    checks = {row["invariant"]: row for row in report["checks"]}
    separation = checks[
        "official_weather_physical_settlement_role_separation"
    ]
    assert separation["state"] == "NO_EVIDENCE"
    assert separation["evidence"]["no_evidence"] == 1

    passport["physical_settlement_role_separation_status"] = "PROVEN"
    write_json(tmp_path / "official_weather_closeouts/latest.json", {
        "passports": {"ZGSZ|2026-08-04": passport},
    })
    proven = {
        row["invariant"]: row for row in build(tmp_path)["checks"]
    }["official_weather_physical_settlement_role_separation"]
    assert proven["state"] == "PROVEN"
    assert proven["evidence"] == {
        "assessed": 1,
        "proven": 1,
        "broken": 0,
        "no_evidence": 0,
        "stations": ["ZGSZ"],
    }


def test_legacy_replacement_does_not_prove_current_airport_contract(
    tmp_path: Path,
) -> None:
    write_json(tmp_path / "degree_transition_v10_forward/state.json", {
        "positions": {
            "legacy": {"replacement_history": [{"real_bid": 0.2}]},
        }
    })
    write_json(tmp_path / "airport_degree_transition_shadow_v1/state.json", {
        "accounting_contract_version": "airport_transition_money_contract_v3",
        "active_positions": {"KSEA|2026-08-05": {}},
        "closed_positions": {},
    })

    report = build(tmp_path)
    check_row = next(
        row for row in report["checks"]
        if row["invariant"] == "replacement_economics"
    )
    assert check_row["state"] == "NO_EVIDENCE"
    assert check_row["evidence"] == {
        "contract_version": "airport_transition_money_contract_v3",
        "positions": 1,
        "completed_replacements": 0,
        "missing_bid_positions": 0,
        "legacy_v10_replacement_positions_excluded": 1,
    }


def test_complete_paper_chain_is_proven_without_live_permission(tmp_path: Path) -> None:
    write_json(tmp_path / "runtime_code_identity/latest.json", {
        "status": "PROVEN",
        "manifest_id": "test-runtime",
        "canonical_base_commit": "abc123",
        "entry_count": 1,
        "proven_entry_count": 1,
    })
    write_json(tmp_path / "runtime_topology_audit/latest.json", {
        "status": "PROVEN",
        "summary": {
            "active_timers": 1,
            "money_capable_units": 1,
            "master_ledger_executor_units": 1,
            "isolated_counterfactual_executors": 0,
            "shared_write_targets": 0,
            "external_side_effect_units": 0,
            "states": {"PROVEN": 1},
        },
    })
    generation = "generation-1"
    quote = {"present": True, "capture_generation_id": generation}
    retained_quote = {
        "token_id": "frozen-token",
        "tracked_shadow_position": True,
        "market_roster_target": False,
        "decision_influence": False,
        "capture_generation_id": generation,
    }
    write_json(tmp_path / "temperature_ladder_books/status.json", {
        "capture_generation_id": generation,
        "captured_at_utc": "2026-08-05T12:00:00Z",
        "tracked_shadow_position_targets": 1,
        "tracked_shadow_position_books_ok": 1,
        "tracked_shadow_position_books_missing": 0,
    })
    write_json(tmp_path / "atomic_probability_passport/latest.json", {
        "summary": {"complete_events": 1},
        "capture_generation_id": generation,
        "captured_at_utc": "2026-08-05T12:00:00Z",
        "events": [{
            "capture_generation_id": generation,
            "icao": "EHAM",
            "city": "Amsterdam",
            "local_date": "2026-08-05",
            "capture_local_date": "2026-08-05",
            "event_slug": "highest-temperature-test",
            "bucket_rule": "nearest_integer",
            "all_observations_retained": True,
            "weather": {
                "market_station": "EHAM",
                "settlement_station": "EHAM",
                "source_status": "operational_fast_available_history_confirmed",
                "date_aligned": True,
                "source_observed_at_utc": "2026-08-05T11:58:00Z",
                "source_snapshot_utc": "2026-08-05T11:59:54Z",
                "observation_age_minutes": 2.0,
                "fetch_age_minutes": 0.1,
                "operational_running_daily_max_c": 31.0,
                "official_history_running_daily_max_c": 31.0,
            },
            "model": {
                "calibration_method": "station_error_calibration_v1",
                "calibration_sample_size": 12,
            },
                "probability_surface": {
                "status": "available",
                "total_probability_mass": 1.0,
                    "rows": [{"bucket_label": "31", "probability": 1.0}],
                },
                "retained_position_quotes": [retained_quote],
                "ladder_roles": {
                "current_yes": quote,
                "current_no": quote,
                "higher_step_1_yes": quote,
                "higher_step_2_yes": quote,
            },
        }],
    })
    safety = {"paper_only": True, "telegram_sent": False, "orders_sent": False, "live_changed": False, "risk_changed": False}
    write_json(tmp_path / "degree_transition_v10_shadow/latest.json", {
        "safety": safety,
        "cases": [{"atomic_generation_status": "complete", "single_monetary_paper_selection": {"entry_execution": {"entry_execution_status": "executable"}}}],
    })
    write_json(tmp_path / "degree_transition_v10_forward/state.json", {"positions": {"x": {"replacement_history": [{"real_bid": 0.2}]}}})
    write_json(tmp_path / "degree_transition_v10_forward/report.json", {
        "formula_changed": False, "decision_influence": False,
        "operational_control": {"new_position_mode": "observation_only"},
        "evidence_gate": {
            "eligible_officially_closed": 20,
            "required_closed": 20,
            "independent_days": 3,
            "required_days": 3,
            "met": True,
        },
    })
    journal_path = tmp_path / "source_aligned_v12_shadow/journal/decisions.jsonl"
    journal_path.parent.mkdir(parents=True)
    journal_path.write_text('{"record_id":"record-1"}\n', encoding="utf-8")
    write_json(tmp_path / "source_aligned_v12_shadow/journal_state.json", {
        "last_record_id": "record-1",
        "last_journal_path": str(journal_path),
        "records": 1,
    })
    write_json(tmp_path / "source_aligned_v12_shadow/latest.json", {
        "capture_generation_id": generation,
        "generated_at_utc": "2026-08-05T12:00:00Z",
        "summary": {"replay_ready": 1, "shadow_selections": 1},
        "journal": {"status": "appended", "record_id": "record-1"},
                "events": [{
                    "capture_generation_id": "generation-1",
                    "station": "EHAM",
                    "local_date": "2026-08-05",
                    "all_observations_retained": True,
                "retained_position_quotes": [retained_quote],
                "alternatives": {
                "current_yes": {}, "current_no": {},
                "higher_step_1_yes": {}, "higher_step_2_yes": {},
            },
        }],
    })
    write_json(tmp_path / "post_peak_upper_no_v11_forward/state.json", {
        "closed": {"one": {"official_weather_result_confirmed": True}},
        "active": {"two": {}},
    })
    entry_receipt = {
        "version": "airport_transition_entry_execution_receipt_v1",
        "status": "PROVEN",
        "reasons": [],
        "quote": {
            "best_ask": .3, "best_bid": .2, "ask_depth_usd": 10.0,
            "bid_depth_usd": 10.0, "spread": .1,
        },
        "fill": {"fully_filled": True, "average_ask": .3},
        "freshness": {"status": "fresh", "age_seconds": 10.0},
        "entry_fee_usd": .01,
    }
    entry_receipt["receipt_sha256"] = hashlib.sha256(json.dumps(
        entry_receipt, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"),
    ).encode()).hexdigest()
    state_path = tmp_path / "airport_degree_transition_shadow_v1/state.json"
    write_json(state_path, {
        "last_capture_generation_id": "airport-generation-1",
        "accounting_epoch_id": "epoch-1",
        "accounting_contract_version": "airport_transition_money_contract_v3",
        "realized_pnl_usd": 2.0,
        "active_positions": {},
        "closed_positions": {
            "WMKK|2026-08-03": {
                "official_result_confirmed": True,
                "final_value_per_share": 1.0,
                "position_pnl_after_costs_usd": 2.0,
                "entry_execution_receipt": entry_receipt,
                "replacement_history": [{
                    "replacement_economics": {
                        "old_average_bid": 0.2,
                        "new_average_ask": 0.3,
                        "old_bid_depth_usd": 10.0,
                        "new_ask_depth_usd": 10.0,
                    }
                }],
            }
        },
    })
    now = datetime(2026, 8, 5, 12, 5, tzinfo=timezone.utc)
    write_json(tmp_path / "project_paper_accounting/master.json", {
        "generated_at_utc": "2026-08-05T12:04:00Z",
        "summary": {"by_version": {
            "v11": {"positions": 2},
            "airport_transition_shadow_v1": {"positions": 1, "closed": 1},
        }},
        "source_manifests": [
            {"model_version": "v11"},
            {"model_version": "airport_transition_shadow_v1", "sha256": sha256(state_path)},
        ],
        "rows": [
            {
                "model_version": "v11",
                "evidence": {"official_weather_result_confirmed": True},
            },
            {"model_version": "v11", "evidence": {}},
            {
                "model_version": "airport_transition_shadow_v1",
                "accounting_component": "position_current_leg",
                "closed": True,
                "pnl_after_costs_usd": 2.0,
            },
        ],
    })
    write_json(tmp_path / "airport_degree_transition_shadow_v1/latest.json", {
        "capture_generation_id": "airport-generation-1",
        "generated_at_utc": "2026-08-05T12:03:00Z",
    })
    write_json(tmp_path / "airport_degree_transition_shadow_v1/health.json", {
        "overall_status": "NO_EVIDENCE",
        "invariants": [
            {"invariant": name, "status": "PROVEN"}
            for name in (
                "one_monetary_action_per_station_date_generation",
                "stale_over_5m_not_executable",
                "nonfresh_quote_not_executable",
                "missing_bid_not_fabricated",
                "position_exit_quote_freshness",
                "active_position_current_weather_alignment",
            )
        ],
    })
    write_json(tmp_path / "airport_degree_transition_shadow_v1/journal/index.json", {
        "journal_rows": 1,
        "generation_records": {"airport-generation-1": "record-1"},
    })
    write_json(tmp_path / "airport_degree_transition_shadow_v1/active_entry_audit.json", {
        "overall_status": "PROVEN",
        "active_positions": 0,
        "status_counts": {"PROVEN": 0, "NO_EVIDENCE": 0, "BROKEN": 0},
        "rows": [],
        "decision_influence": False,
    })
    write_json(
        tmp_path / "airport_degree_transition_shadow_v1/replays/latest.json",
        {
            "snapshot_count": 4,
            "case_count": 1,
            "money_movement_count": 1,
            "officially_scored_cases": 1,
            "pnl_after_costs_usd": 2.0,
            "negative_set_preserved": True,
            "winner_only_selection": False,
            "health_counts": {"PROVEN": 4, "NO_EVIDENCE": 0, "BROKEN": 0},
            "final_shadow_state": {
                "accounting_contract_version": "airport_transition_money_contract_v3",
            },
            "input_provenance": {
                "atomic_snapshot_set": {"status": "PROVEN"},
                "timing": {"status": "PROVEN"},
            },
            "safety": {
                "paper_only": True,
                "shadow_only": True,
                "orders_sent": False,
                "telegram_sent": False,
                "live_changed": False,
                "risk_changed": False,
            },
        },
    )
    write_json(tmp_path / "official_weather_closeouts/latest.json", {
        "passports": {
                "one": {
                    "status": "PROVEN",
                    "source_finalized": True,
                    "date_aligned": True,
                    "station_aligned": True,
                    "official_daily_max_c": 31.0,
                    "market_contract_freeze_policy": (
                        "first_published_value_no_later_revisions"
                    ),
                    "market_contract_freeze_evidence_basis": (
                        "first_proven_provider_value_observed_by_collector"
                    ),
                    "market_contract_frozen_at_utc": "2026-08-04T01:00:00Z",
                        "market_contract_frozen_official_daily_max_c": 31.0,
                        "market_contract_initial_publication_status": "PROVEN",
                        "collector_first_seen_final_transition_status": "PROVEN",
                        "collector_first_seen_final_transition": {
                            "nonfinal_observed_at_utc": "2026-08-04T00:45:00+00:00",
                            "final_first_seen_at_utc": "2026-08-04T01:00:00+00:00",
                            "polling_gap_minutes": 15.0,
                            "provider_exact_publication_time_proven": False,
                            "decision_influence": False,
                        },
                        "control_case_ids": ["COMPLETE_CHAIN_CONTROL"],
                    "market_settlement_reconciliation": {
                        "status": "PROVEN",
                        "official_source_bucket": "31",
                        "official_market_bucket": "31",
                    },
                }
        }
    })
    write_json(tmp_path / "v11_v12_causal_comparison/latest.json", {
        "summary": {
            "v11_positions": 2,
            "causally_comparable": 1,
            "no_evidence": 1,
            "v12_scored": 1,
        }
    })
    write_json(tmp_path / "source_aligned_v12_forward_score/latest.json", {
        "status": "PROVEN",
        "promotion_status": "PROVEN",
        "promotion_reason": "forward_sample_complete_and_positive_after_entry_costs",
        "epoch": {"epoch_id": "epoch-1", "frozen_at_utc": "2026-08-01T00:00:00Z"},
        "negative_set_preserved": True,
        "winner_only_selection": False,
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
        "forward": {"summary": {
            "first_selection_cases": 20,
            "officially_scored": 20,
            "pending_or_no_evidence": 0,
            "wins": 12,
            "losses": 8,
            "hold_pnl_after_entry_costs_usd": 1.0,
            "independent_local_dates": 3,
            "required_official_closures": 20,
            "required_independent_local_dates": 3,
            "sample_complete": True,
            "decision_evidence_proven": 20,
            "decision_evidence_no_evidence": 0,
            "decision_evidence_complete": True,
            "profit_proven": True,
        }},
    })
    write_json(tmp_path / "screenshot18_causal_replay_v1.json", {
        "case_count": 18,
        "snapshot_count": 18,
        "negative_set_preserved": True,
        "winner_only_selection": False,
        "money_movement_count": 1,
        "officially_scored_cases": 1,
        "input_provenance": {
            "atomic_export_manifest": {
                "status": "PROVEN",
                "source_input_provenance_status": "PROVEN",
            },
        },
        "safety": {
            "live_changed": False,
            "orders_sent": False,
            "paper_only": True,
            "risk_changed": False,
            "shadow_only": True,
            "telegram_sent": False,
        },
        "case_results": [
            {
                "causal_replay_input_status": "PROVEN",
                "official_weather_final_status": "PROVEN",
                "official_market_settlement_status": "PROVEN",
            }
            for _index in range(18)
        ],
    })
    write_json(
        tmp_path / "v12_replacement_economics_observer/latest.json",
        {
            "status": "PROVEN",
            "evidence_status": "PROVEN",
            "epoch_id": "epoch-1",
            "summary": {
                "source_records": 2,
                "selected_events": 2,
                "selection_transitions": 1,
                "proven_full_exits": 1,
                "proven_replacements": 1,
                "missing_bids": 0,
                "stale_quotes": 0,
            },
            "safety": {
                "paper_only": True,
                "shadow_only": True,
                "decision_influence": False,
                "telegram_sent": False,
                "orders_sent": False,
                "live_changed": False,
                "risk_changed": False,
            },
        },
    )
    write_json(tmp_path / "JOURNAL_ARCHIVE_REPORT.json", {
        "generated_at_utc": "2026-08-05T02:45:00+00:00",
        "mode": "apply",
        "error_count": 0,
        "archived_count": 4,
        "deferred_count": 0,
        "saved_bytes": 9_000_000_000,
    })
    executor_root = tmp_path / "executor"
    write_json(tmp_path / "executor_state_sync_status.json", {
        "status": "ok",
        "synced_at_utc": "2026-08-05T12:04:30+00:00",
    })
    write_json(executor_root / "runtime/polymeteo_minute_state.json", {
        "generated_at": "2026-08-05T12:04:00+00:00",
        "overall_status": "healthy",
        "cycle": {"cycle_status": "success", "cycle_running_age_seconds": None},
        "issues": {"cycle_missing": False, "memory_pressure": False},
        "resources": {"memory": {"status": "healthy"}},
    })
    report = build(
        tmp_path, now=now, executor_root=executor_root,
        disk_usage=SimpleNamespace(total=1000, used=500, free=500),
    )
    assert report["overall_status"] == "NEEDS_EVIDENCE"
    checks = {row["invariant"]: row for row in report["checks"]}
    assert checks["v12_four_way_shadow"]["state"] == "PROVEN"
    assert checks["health_input_snapshot"]["state"] == "PROVEN"
    assert checks["city_station_day_contracts"]["state"] == "PROVEN"
    assert checks["replacement_economics"]["state"] == "PROVEN"
    assert checks["airport_transition_current_contract_replay"]["state"] == "PROVEN"
    assert checks["replacement_economics"]["evidence"]["contract_version"] == (
        "airport_transition_money_contract_v3"
    )
    assert checks["replacement_economics"]["evidence"][
        "completed_replacements"
    ] == 1
    assert checks["v12_promotion_gate"]["state"] == "NO_EVIDENCE"
    assert all(
        row["state"] == "PROVEN"
        for row in report["checks"]
                    if row["invariant"] not in {
                        "v12_promotion_gate", "operational_edge_shadow_v1",
                        "source_divergence_shadow_v1", "source_lead_shadow_v1",
                    }
    )


def test_journal_or_master_mismatch_is_never_green(tmp_path: Path) -> None:
    write_json(tmp_path / "source_aligned_v12_shadow/latest.json", {
        "journal": {"record_id": "new-record"}, "events": [],
    })
    write_json(tmp_path / "source_aligned_v12_shadow/journal_state.json", {
        "last_record_id": "old-record", "records": 4,
    })
    write_json(tmp_path / "post_peak_upper_no_v11_forward/state.json", {
        "closed": {"one": {}}, "active": {},
    })
    write_json(tmp_path / "project_paper_accounting/master.json", {
        "summary": {"by_version": {"v11": {"positions": 0}}},
        "source_manifests": [{"model_version": "v11"}],
    })

    checks = {row["invariant"]: row for row in build(tmp_path)["checks"]}
    assert checks["v12_decision_journal"]["state"] == "NO_EVIDENCE"
    assert checks["v11_master_accounting"]["state"] == "NO_EVIDENCE"


def test_v12_four_way_requires_every_nonfuture_event_generation_linked(tmp_path: Path) -> None:
    alternatives = {
        "current_yes": {},
        "current_no": {},
        "higher_step_1_yes": {},
        "higher_step_2_yes": {},
    }
    write_json(tmp_path / "source_aligned_v12_shadow/latest.json", {
        "events": [
            {
                "source_status": "complete",
                "capture_generation_id": "g-1",
                "all_observations_retained": True,
                "alternatives": alternatives,
            },
            {
                "source_status": "complete",
                "capture_generation_id": None,
                "all_observations_retained": True,
                "alternatives": alternatives,
            },
            {
                "source_status": "future_event_pending",
                "capture_generation_id": None,
                "all_observations_retained": True,
                "alternatives": alternatives,
            },
        ]
    })
    row = {
        item["invariant"]: item
        for item in build(tmp_path)["checks"]
    }["v12_four_way_shadow"]
    assert row["state"] == "NO_EVIDENCE"
    assert row["evidence"]["required_current_or_past_events"] == 2
    assert row["evidence"]["future_events_pending"] == 1
    assert row["evidence"]["generation_linked_events"] == 1


def test_airport_transition_broken_invariant_propagates_to_daily_health(tmp_path: Path) -> None:
    write_json(tmp_path / "airport_degree_transition_shadow_v1/latest.json", {
        "capture_generation_id": "broken-generation",
    })
    write_json(tmp_path / "airport_degree_transition_shadow_v1/health.json", {
        "invariants": [{
            "invariant": "stale_over_5m_not_executable",
            "status": "BROKEN",
        }],
    })

    report = build(tmp_path)
    checks = {row["invariant"]: row for row in report["checks"]}
    assert checks["airport_transition_runtime_contract"]["state"] == "BROKEN"
    assert report["overall_status"] == "BROKEN"


def test_airport_transition_adverse_current_weather_is_not_green(
    tmp_path: Path,
) -> None:
    write_json(tmp_path / "airport_degree_transition_shadow_v1/latest.json", {
        "capture_generation_id": "weather-adverse-generation",
    })
    write_json(tmp_path / "airport_degree_transition_shadow_v1/health.json", {
        "invariants": [
            {"invariant": name, "status": status}
            for name, status in {
                "one_monetary_action_per_station_date_generation": "PROVEN",
                "stale_over_5m_not_executable": "PROVEN",
                "nonfresh_quote_not_executable": "PROVEN",
                "missing_bid_not_fabricated": "PROVEN",
                "position_exit_quote_freshness": "PROVEN",
                "active_position_current_weather_alignment": "NO_EVIDENCE",
            }.items()
        ],
    })

    report = build(tmp_path)
    checks = {row["invariant"]: row for row in report["checks"]}
    runtime = checks["airport_transition_runtime_contract"]
    assert runtime["state"] == "NO_EVIDENCE"
    assert runtime["evidence"]["required_invariants"][
        "active_position_current_weather_alignment"
    ] == "NO_EVIDENCE"
    assert report["overall_status"] != "PROVEN"


def test_airport_transition_pnl_divergence_is_broken_not_green(tmp_path: Path) -> None:
    write_json(tmp_path / "airport_degree_transition_shadow_v1/state.json", {
        "realized_pnl_usd": -39.0,
        "active_positions": {"EDDM|2026-08-05": {}},
        "closed_positions": {},
    })
    write_json(tmp_path / "project_paper_accounting/master.json", {
        "summary": {"by_version": {
            "airport_transition_shadow_v1": {"positions": 1, "closed": 0},
        }},
        "rows": [{
            "model_version": "airport_transition_shadow_v1",
            "accounting_component": "position_current_leg",
            "closed": False,
            "pnl_after_costs_usd": None,
        }],
    })

    checks = {row["invariant"]: row for row in build(tmp_path)["checks"]}
    accounting = checks["airport_transition_master_accounting"]
    assert accounting["state"] == "BROKEN"
    assert accounting["evidence"]["pnl_delta_usd"] == 39.0


def test_daily_health_service_reads_airport_transition_proof_artifacts() -> None:
    service = (
        ROOT / "deploy/systemd/weather-paper-evidence-health.service"
    ).read_text(encoding="utf-8")
    assert "After=local-fs.target" in service
    assert "After=weather-airport-degree-transition-shadow-v1.service" not in service
    assert "audit_runtime_topology.py" in service
    assert "airport_degree_transition_shadow_v1/latest.json" in service
    assert "airport_degree_transition_shadow_v1/health.json" in service
    assert "airport_degree_transition_shadow_v1/state.json" in service
    assert "airport_degree_transition_shadow_v1/journal/index.json" in service
    assert "build_city_station_day_health.py" in service
    assert "config/peak_timing_profiles.json" in service
    assert "source_aligned_v12_forward_score/latest.json" in service


def test_v12_forward_score_is_explicit_health_evidence(tmp_path: Path) -> None:
    write_json(tmp_path / "source_aligned_v12_forward_score/latest.json", {
        "status": "PROVEN",
        "promotion_status": "NO_EVIDENCE",
        "promotion_reason": "waiting_for_forward_official_closures_and_dates",
        "epoch": {
            "epoch_id": "epoch-1",
            "frozen_at_utc": "2026-08-06T23:26:41Z",
        },
        "negative_set_preserved": True,
        "winner_only_selection": False,
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
        "forward": {"summary": {
            "first_selection_cases": 4,
            "officially_scored": 2,
            "pending_or_no_evidence": 2,
            "wins": 1,
            "losses": 1,
            "hold_pnl_after_entry_costs_usd": -0.12,
            "independent_local_dates": 1,
            "required_official_closures": 20,
            "required_independent_local_dates": 3,
            "sample_complete": False,
            "scored_diagnostic_counts": {
                "selection_more_than_120m_before_p10": 2,
            },
            "scored_diagnostic_outcomes": {
                "selection_more_than_120m_before_p10": {
                    "cases": 2,
                    "wins": 1,
                    "losses": 1,
                    "hold_pnl_after_entry_costs_usd": -0.12,
                },
            },
            "pnl_concentration": {
                "status": "SINGLE_CASE_DOMINATED",
                "pnl_excluding_best_case_usd": -1.12,
                "decision_influence": False,
            },
            "four_way_counterfactual_outcomes": {
                "current_yes": {
                    "scored": 2,
                    "wins": 1,
                    "losses": 1,
                    "hold_pnl_after_entry_costs_usd": -0.12,
                    "decision_influence": False,
                },
            },
            "profit_proven": False,
        }},
    })
    checks = {row["invariant"]: row for row in build(tmp_path)["checks"]}
    forward = checks["v12_forward_official_score"]
    assert forward["state"] == "NO_EVIDENCE"
    assert forward["evidence"]["officially_scored"] == 2
    assert forward["evidence"]["pnl_after_entry_costs_usd"] == -0.12
    assert forward["evidence"]["scored_diagnostic_counts"] == {
        "selection_more_than_120m_before_p10": 2,
    }
    assert forward["evidence"]["scored_diagnostic_outcomes"][
        "selection_more_than_120m_before_p10"
    ]["losses"] == 1
    assert forward["evidence"]["pnl_concentration"]["status"] == (
        "SINGLE_CASE_DOMINATED"
    )
    assert forward["evidence"]["four_way_counterfactual_outcomes"][
        "current_yes"
    ]["losses"] == 1
    assert checks["v12_promotion_gate"]["evidence"]["forward_officially_scored"] == 2


def test_health_snapshot_fresh_writer_transition_is_no_evidence(tmp_path: Path) -> None:
    state_path = tmp_path / "airport_degree_transition_shadow_v1/state.json"
    write_json(state_path, {
        "last_capture_generation_id": "state-generation",
        "active_positions": {},
        "closed_positions": {},
    })
    write_json(tmp_path / "airport_degree_transition_shadow_v1/latest.json", {
        "capture_generation_id": "board-generation",
        "generated_at_utc": "2026-08-05T12:00:00Z",
    })
    write_json(tmp_path / "project_paper_accounting/master.json", {
        "generated_at_utc": "2026-08-05T12:00:00Z",
        "summary": {"by_version": {
            "airport_transition_shadow_v1": {"positions": 1, "closed": 0},
        }},
        "source_manifests": [{
            "model_version": "airport_transition_shadow_v1",
            "sha256": "not-the-current-state-hash",
        }],
        "rows": [{
            "model_version": "airport_transition_shadow_v1",
            "accounting_component": "position_current_leg",
            "closed": False,
        }],
    })
    now = datetime(2026, 8, 5, 12, 1, tzinfo=timezone.utc)
    row = {item["invariant"]: item for item in build(tmp_path, now=now)["checks"]}[
        "health_input_snapshot"
    ]
    assert row["state"] == "NO_EVIDENCE"
    assert row["reason"] == "latest_generation_or_master_hash_transition_pending"
    assert row["evidence"]["transition_pending"] is True
    accounting = {
        item["invariant"]: item for item in build(tmp_path, now=now)["checks"]
    }["airport_transition_master_accounting"]
    assert accounting["state"] == "NO_EVIDENCE"
    assert accounting["evidence"]["transition_pending"] is True


def test_health_snapshot_persistent_mismatch_is_broken(tmp_path: Path) -> None:
    state_path = tmp_path / "airport_degree_transition_shadow_v1/state.json"
    write_json(state_path, {
        "last_capture_generation_id": "state-generation",
        "active_positions": {},
        "closed_positions": {},
    })
    write_json(tmp_path / "airport_degree_transition_shadow_v1/latest.json", {
        "capture_generation_id": "board-generation",
        "generated_at_utc": "2026-08-05T12:00:00Z",
    })
    write_json(tmp_path / "project_paper_accounting/master.json", {
        "generated_at_utc": "2026-08-05T12:00:00Z",
        "summary": {"by_version": {
            "airport_transition_shadow_v1": {"positions": 1, "closed": 0},
        }},
        "source_manifests": [{
            "model_version": "airport_transition_shadow_v1",
            "sha256": "not-the-current-state-hash",
        }],
        "rows": [{
            "model_version": "airport_transition_shadow_v1",
            "accounting_component": "position_current_leg",
            "closed": False,
        }],
    })
    now = datetime(2026, 8, 5, 12, 8, tzinfo=timezone.utc)
    row = {item["invariant"]: item for item in build(tmp_path, now=now)["checks"]}[
        "health_input_snapshot"
    ]
    assert row["state"] == "BROKEN"
    assert row["reason"] == "latest_generation_or_master_hash_contradicts"
    assert row["evidence"]["transition_pending"] is False
    accounting = {
        item["invariant"]: item for item in build(tmp_path, now=now)["checks"]
    }["airport_transition_master_accounting"]
    assert accounting["state"] == "BROKEN"
    assert accounting["evidence"]["transition_pending"] is False


def test_health_snapshot_future_aligned_timestamps_are_broken(
    tmp_path: Path,
) -> None:
    state_path = tmp_path / "airport_degree_transition_shadow_v1/state.json"
    write_json(state_path, {
        "last_capture_generation_id": "generation-1",
        "active_positions": {},
        "closed_positions": {},
    })
    write_json(tmp_path / "airport_degree_transition_shadow_v1/latest.json", {
        "capture_generation_id": "generation-1",
        "generated_at_utc": "2026-08-06T12:00:00Z",
    })
    write_json(tmp_path / "project_paper_accounting/master.json", {
        "generated_at_utc": "2026-08-06T12:00:00Z",
        "source_manifests": [{
            "model_version": "airport_transition_shadow_v1",
            "sha256": sha256(state_path),
        }],
    })
    now = datetime(2026, 8, 5, 12, 0, tzinfo=timezone.utc)
    row = {item["invariant"]: item for item in build(tmp_path, now=now)["checks"]}[
        "health_input_snapshot"
    ]
    assert row["state"] == "BROKEN"
    assert row["evidence"]["timestamps_not_future"] is False
    assert row["evidence"]["timestamp_future"] is True


def test_health_snapshot_older_than_fifteen_minutes_is_no_evidence(tmp_path: Path) -> None:
    state_path = tmp_path / "airport_degree_transition_shadow_v1/state.json"
    write_json(state_path, {
        "last_capture_generation_id": "generation-1",
        "active_positions": {},
        "closed_positions": {},
    })
    write_json(tmp_path / "airport_degree_transition_shadow_v1/latest.json", {
        "capture_generation_id": "generation-1",
        "generated_at_utc": "2026-08-05T11:00:00Z",
    })
    write_json(tmp_path / "project_paper_accounting/master.json", {
        "generated_at_utc": "2026-08-05T11:00:00Z",
        "source_manifests": [{
            "model_version": "airport_transition_shadow_v1",
            "sha256": sha256(state_path),
        }],
    })
    now = datetime(2026, 8, 5, 12, 0, tzinfo=timezone.utc)
    row = {item["invariant"]: item for item in build(tmp_path, now=now)["checks"]}[
        "health_input_snapshot"
    ]
    assert row["state"] == "NO_EVIDENCE"
    assert row["evidence"]["airport_board_age_minutes"] == 60.0


def test_health_timer_is_inactivity_fallback_for_master_accounting_chain() -> None:
    timer = (ROOT / "deploy/systemd/weather-paper-evidence-health.timer").read_text()
    assert "OnUnitInactiveSec=10min" in timer
    assert "OnCalendar=" not in timer
    assert "OnUnitActiveSec" not in timer


def test_daily_health_cli_runs_outside_repository_working_directory(tmp_path: Path) -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-B",
            str(ROOT / "work/build_paper_evidence_health.py"),
            "--outputs",
            str(tmp_path / "outputs"),
        ],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert (tmp_path / "outputs/PAPER_EVIDENCE_HEALTH.json").is_file()
    assert (tmp_path / "outputs/city_station_day_health/latest.json").is_file()


def test_daily_health_canary_outputs_can_be_isolated(tmp_path: Path) -> None:
    output = tmp_path / "canary/PAPER.json"
    city_output = tmp_path / "canary/city.json"
    city_markdown = tmp_path / "canary/city.md"
    completed = subprocess.run(
        [
            sys.executable,
            "-B",
            str(ROOT / "work/build_paper_evidence_health.py"),
            "--outputs",
            str(tmp_path / "read-only-inputs"),
            "--output",
            str(output),
            "--city-output",
            str(city_output),
            "--city-markdown",
            str(city_markdown),
        ],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert output.is_file()
    assert city_output.is_file()
    assert city_markdown.is_file()
    assert not (tmp_path / "read-only-inputs/PAPER_EVIDENCE_HEALTH.json").exists()
