from __future__ import annotations

import json
from pathlib import Path

from scripts import source_forward_target_tracker as sftt


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_tracker_keeps_all_targets_visible(tmp_path: Path) -> None:
    workbench = tmp_path / "workbench.json"
    state = tmp_path / "state.json"
    write_json(
        workbench,
        {
            "rows": [
                {
                    "layer": "source",
                    "icao": "FACT",
                    "city": "Cape Town",
                    "work_action": "resolve_hard_conflict",
                    "blockers": ["hard_conflict_not_advisory"],
                },
                {
                    "layer": "signal",
                    "icao": "RKSI",
                    "city": "Seoul",
                    "work_action": "wait_ladder_shape",
                    "price": 0.004,
                    "score": 73,
                    "blockers": ["ladder_shape_not_local"],
                },
                {
                    "layer": "signal",
                    "icao": "RPLL",
                    "city": "Manila",
                    "work_action": "after_fact_learning",
                    "price": 0.99,
                    "blockers": ["after_fact_price"],
                },
            ]
        },
    )

    payload = sftt.build_payload(workbench_json=workbench, state_json=state, generated_at_utc="2026-06-02T00:00:00+00:00")
    keys = {(row["layer"], row["icao"]) for row in payload["rows"]}

    assert ("source", "FACT") in keys
    assert ("source", "KBKF") in keys
    assert ("source", "RPLL") in keys
    assert ("source", "SBGR") in keys
    assert ("signal", "RKSI") in keys
    assert ("signal", "RCSS") in keys
    assert ("signal", "RKPK") in keys
    assert ("signal", "RPLL") not in keys
    assert payload["summary"]["rows"] == 7
    assert all(row["money_allowed_by_this_report"] is False for row in payload["rows"])


def test_tracker_marks_missing_source_targets_as_idle_not_broken(tmp_path: Path) -> None:
    workbench = tmp_path / "workbench.json"
    state = tmp_path / "state.json"
    write_json(workbench, {"rows": []})

    payload = sftt.build_payload(workbench_json=workbench, state_json=state, generated_at_utc="2026-06-02T00:00:00+00:00")
    source_row = next(row for row in payload["rows"] if row["layer"] == "source" and row["icao"] == "KBKF")
    signal_row = next(row for row in payload["rows"] if row["layer"] == "signal" and row["icao"] == "RKSI")

    assert source_row["work_action"] == "source_target_clear_or_idle"
    assert source_row["blockers"] == ["source_target_not_currently_in_workbench"]
    assert source_row["next_milestone"] == "no current source repair row; keep watching the workbench"
    assert signal_row["work_action"] == "missing_from_workbench"


def test_tracker_persists_placeholder_state_to_avoid_repeated_changes(tmp_path: Path) -> None:
    workbench = tmp_path / "workbench.json"
    state = tmp_path / "state.json"
    write_json(workbench, {"rows": []})

    first = sftt.build_payload(
        workbench_json=workbench,
        state_json=state,
        generated_at_utc="2026-06-02T00:00:00+00:00",
    )
    write_json(state, first["state"])
    second = sftt.build_payload(
        workbench_json=workbench,
        state_json=state,
        generated_at_utc="2026-06-02T00:05:00+00:00",
    )

    source_row = next(row for row in second["rows"] if row["layer"] == "source" and row["icao"] == "KBKF")
    signal_row = next(row for row in second["rows"] if row["layer"] == "signal" and row["icao"] == "RKSI")
    assert source_row["changes"] == []
    assert signal_row["changes"] == []
    assert second["summary"]["changed_rows"] == 0


def test_tracker_records_price_and_score_changes(tmp_path: Path) -> None:
    workbench = tmp_path / "workbench.json"
    state = tmp_path / "state.json"
    write_json(
        workbench,
        {
            "rows": [
                {
                    "layer": "signal",
                    "icao": "RCSS",
                    "city": "Taipei",
                    "work_action": "wait_ladder_shape",
                    "price": 0.018,
                    "score": 75,
                    "blockers": ["ladder_shape_not_local"],
                }
            ]
        },
    )
    write_json(
        state,
        {
            "by_target": {
                "signal|RCSS": {
                    "quality_score": 62,
                    "price": 0.004,
                    "blockers": ["price_below_rehearsal_floor", "ladder_shape_not_local"],
                }
            }
        },
    )

    payload = sftt.build_payload(workbench_json=workbench, state_json=state, generated_at_utc="2026-06-02T00:00:00+00:00")
    row = next(row for row in payload["rows"] if row["icao"] == "RCSS" and row["layer"] == "signal")

    assert row["quality_score"] == 70
    assert row["score_delta"] == 8
    assert "price:0.0040->0.0180" in row["changes"]
    assert any(item.startswith("removed_blockers:") for item in row["changes"])


def test_tracker_marks_forward_clean_target(tmp_path: Path) -> None:
    workbench = tmp_path / "workbench.json"
    state = tmp_path / "state.json"
    write_json(
        workbench,
        {
            "rows": [
                {
                    "layer": "signal",
                    "icao": "RKSI",
                    "city": "Seoul",
                    "work_action": "forward_clean",
                    "price": 0.12,
                    "score": 88,
                    "blockers": [],
                }
            ]
        },
    )

    payload = sftt.build_payload(workbench_json=workbench, state_json=state, generated_at_utc="2026-06-02T00:00:00+00:00")

    assert payload["summary"]["forward_clean_targets"] == ["RKSI"]
    row = next(row for row in payload["rows"] if row["icao"] == "RKSI" and row["layer"] == "signal")
    assert row["quality_score"] == 100


def test_tracker_keeps_dynamic_source_rows_from_workbench(tmp_path: Path) -> None:
    workbench = tmp_path / "workbench.json"
    state = tmp_path / "state.json"
    write_json(
        workbench,
        {
            "rows": [
                {
                    "layer": "source",
                    "icao": "OEJN",
                    "city": "Jeddah",
                    "work_action": "clear_sample_blockers",
                    "blockers": ["hard_conflict_not_advisory"],
                }
            ]
        },
    )

    payload = sftt.build_payload(workbench_json=workbench, state_json=state, generated_at_utc="2026-06-02T00:00:00+00:00")

    assert ("source", "OEJN") in {(row["layer"], row["icao"]) for row in payload["rows"]}
    row = next(row for row in payload["rows"] if row["icao"] == "OEJN" and row["layer"] == "source")
    assert row["work_action"] == "clear_sample_blockers"


def test_tracker_keeps_source_validation_rows_from_workbench(tmp_path: Path) -> None:
    workbench = tmp_path / "workbench.json"
    state = tmp_path / "state.json"
    write_json(
        workbench,
        {
            "rows": [
                {
                    "layer": "source_validation",
                    "icao": "NZWN",
                    "city": "Wellington",
                    "urgency": "high",
                    "work_action": "validate_source_advisory_against_next_truth",
                    "price": 0.545,
                    "score": 72,
                    "bucket": 13,
                    "blockers": ["runner_up_too_close", "surface_too_broad"],
                    "money_allowed_by_this_report": False,
                }
            ]
        },
    )

    payload = sftt.build_payload(workbench_json=workbench, state_json=state, generated_at_utc="2026-06-02T00:00:00+00:00")
    row = next(row for row in payload["rows"] if row["icao"] == "NZWN" and row["layer"] == "source_validation")

    assert row["quality_score"] == 82
    assert row["price"] == 0.545
    assert row["bucket"] == 13
    assert row["next_milestone"] == "next truth must confirm or reject the source advisory before promotion"
    assert row["money_allowed_by_this_report"] is False


def test_tracker_summary_exposes_source_validation_targets(tmp_path: Path) -> None:
    workbench = tmp_path / "workbench.json"
    state = tmp_path / "state.json"
    write_json(
        workbench,
        {
            "rows": [
                {
                    "layer": "source_validation",
                    "icao": "NZWN",
                    "work_action": "validate_source_advisory_against_next_truth",
                    "price": 0.545,
                    "bucket": 13,
                },
                {
                    "layer": "source_validation",
                    "icao": "RKSI",
                    "work_action": "validate_source_advisory_against_next_truth",
                    "price": 0.155,
                    "bucket": 25,
                },
                {
                    "layer": "source",
                    "icao": "KBKF",
                    "work_action": "source_ready_review",
                },
            ]
        },
    )

    payload = sftt.build_payload(workbench_json=workbench, state_json=state, generated_at_utc="2026-06-02T00:00:00+00:00")

    assert payload["summary"]["by_layer"]["source_validation"] == 2
    assert payload["summary"]["source_validation_targets"] == ["NZWN", "RKSI"]
    assert all(row["money_allowed_by_this_report"] is False for row in payload["rows"])
