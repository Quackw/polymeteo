from __future__ import annotations

import json
from pathlib import Path

from scripts.source_core_blocker_reconciliation_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def empty(path: Path) -> Path:
    write_json(path, {"rows": []})
    return path


def by_icao(payload: dict) -> dict[str, dict]:
    return {row["icao"]: row for row in payload["rows"]}


def test_reconciliation_marks_active_runtime_repair(tmp_path: Path) -> None:
    core = tmp_path / "core.json"
    source = tmp_path / "source.json"
    work = tmp_path / "work.json"
    progress = tmp_path / "progress.json"
    e = empty(tmp_path / "empty.json")
    write_json(core, {"rows": [{"icao": "KMIA", "core_verdict": "blocked_source", "core_blockers": ["source:runtime_grade_not_AB"]}]})
    write_json(source, {"rows": [{"icao": "KMIA", "source_grade": "D", "issues": "weak_source_grade_D_live_block|source_conflict"}]})
    write_json(work, {"rows": [{"icao": "KMIA", "repair_lane": "weak_runtime_source_repair"}]})
    write_json(progress, {"rows": [{"icao": "KMIA", "repair_status": "still_blocked", "repair_lane": "weak_runtime_source_repair"}]})

    payload = build_payload(
        temp_core_json=core,
        source_response_json=source,
        worklist_json=work,
        progress_json=progress,
        clearance_json=e,
        city_money_json=e,
        core_error_json=e,
    )

    assert by_icao(payload)["KMIA"]["category"] == "runtime_repair_active"
    assert payload["summary"]["runtime_repair_active_icaos"] == ["KMIA"]


def test_reconciliation_marks_clean_sample_collection(tmp_path: Path) -> None:
    work = tmp_path / "work.json"
    progress = tmp_path / "progress.json"
    e = empty(tmp_path / "empty.json")
    write_json(work, {"rows": [{"icao": "OPKC", "repair_lane": "advisory_conflict_validation"}]})
    write_json(progress, {"rows": [{"icao": "OPKC", "repair_status": "collecting_clean_samples", "repair_lane": "advisory_conflict_validation"}]})

    payload = build_payload(
        temp_core_json=e,
        source_response_json=e,
        worklist_json=work,
        progress_json=progress,
        clearance_json=e,
        city_money_json=e,
        core_error_json=e,
    )

    assert by_icao(payload)["OPKC"]["category"] == "clean_sample_collection"
    assert payload["summary"]["clean_sample_collection_icaos"] == ["OPKC"]


def test_reconciliation_keeps_late_city_out_of_source_repair(tmp_path: Path) -> None:
    core = tmp_path / "core.json"
    source = tmp_path / "source.json"
    e = empty(tmp_path / "empty.json")
    write_json(core, {"rows": [{"icao": "CYYZ", "core_verdict": "blocked_late", "core_blockers": ["note:source_status:warning"]}]})
    write_json(source, {"rows": [{"icao": "CYYZ", "source_grade": "C", "issues": "medium_source_grade_C_advisory|preview_blocked"}]})

    payload = build_payload(
        temp_core_json=core,
        source_response_json=source,
        worklist_json=e,
        progress_json=e,
        clearance_json=e,
        city_money_json=e,
        core_error_json=e,
    )

    assert by_icao(payload)["CYYZ"]["category"] == "late_not_source_repair"
    assert payload["summary"]["runtime_repair_active_icaos"] == []


def test_reconciliation_marks_closeout_context_separately(tmp_path: Path) -> None:
    core = tmp_path / "core.json"
    source = tmp_path / "source.json"
    e = empty(tmp_path / "empty.json")
    write_json(core, {"rows": [{"icao": "WMKK", "core_verdict": "blocked_late", "core_blockers": ["note:source_status:warning"]}]})
    write_json(source, {"rows": [{"icao": "WMKK", "source_grade": "B", "issues": "closeout_mode_active|forecast_above_daymax_post_peak_edge"}]})

    payload = build_payload(
        temp_core_json=core,
        source_response_json=source,
        worklist_json=e,
        progress_json=e,
        clearance_json=e,
        city_money_json=e,
        core_error_json=e,
    )

    assert by_icao(payload)["WMKK"]["category"] == "late_closeout_context"
    assert payload["summary"]["late_closeout_context_icaos"] == ["WMKK"]


def test_reconciliation_detects_city_money_clearance_mismatch(tmp_path: Path) -> None:
    clearance = tmp_path / "clearance.json"
    city_money = tmp_path / "city_money.json"
    e = empty(tmp_path / "empty.json")
    write_json(clearance, {"rows": [{"icao": "OPKC", "clearance_verdict": "clear_to_watch"}]})
    write_json(city_money, {"rows": [{"icao": "OPKC", "money_status": "blocked_repair"}]})

    payload = build_payload(
        temp_core_json=e,
        source_response_json=e,
        worklist_json=e,
        progress_json=e,
        clearance_json=clearance,
        city_money_json=city_money,
        core_error_json=e,
    )

    assert by_icao(payload)["OPKC"]["category"] == "board_state_mismatch"
    assert payload["summary"]["board_state_mismatch_icaos"] == ["OPKC"]


def test_reconciliation_does_not_treat_late_cleared_city_as_board_mismatch(tmp_path: Path) -> None:
    core = tmp_path / "core.json"
    clearance = tmp_path / "clearance.json"
    city_money = tmp_path / "city_money.json"
    e = empty(tmp_path / "empty.json")
    write_json(core, {"rows": [{"icao": "RKPK", "core_verdict": "blocked_late", "core_blockers": ["note:source_status:warning"]}]})
    write_json(clearance, {"rows": [{"icao": "RKPK", "clearance_verdict": "clear_to_watch"}]})
    write_json(city_money, {"rows": [{"icao": "RKPK", "money_status": "blocked_repair"}]})

    payload = build_payload(
        temp_core_json=core,
        source_response_json=e,
        worklist_json=e,
        progress_json=e,
        clearance_json=clearance,
        city_money_json=city_money,
        core_error_json=e,
    )

    assert by_icao(payload)["RKPK"]["category"] == "cleared_normal_watch"
    assert payload["summary"]["board_state_mismatch_icaos"] == []


def test_reconciliation_marks_stale_clearance_when_current_source_blocks_again(tmp_path: Path) -> None:
    core = tmp_path / "core.json"
    source = tmp_path / "source.json"
    clearance = tmp_path / "clearance.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        core,
        {
            "rows": [
                {
                    "icao": "RPLL",
                    "core_verdict": "blocked_source",
                    "source_grade": "D",
                    "core_blockers": ["source_grade:D"],
                }
            ]
        },
    )
    write_json(source, {"rows": [{"icao": "RPLL", "source_grade": "D", "issues": "weak_source_grade_D_live_block|source_conflict"}]})
    write_json(clearance, {"rows": [{"icao": "RPLL", "clearance_verdict": "clear_to_watch"}]})

    payload = build_payload(
        temp_core_json=core,
        source_response_json=source,
        worklist_json=e,
        progress_json=e,
        clearance_json=clearance,
        city_money_json=e,
        core_error_json=e,
    )

    row = by_icao(payload)["RPLL"]
    assert row["category"] == "stale_clearance_current_source_block"
    assert payload["summary"]["stale_clearance_current_source_block_icaos"] == ["RPLL"]
    assert payload["summary"]["cleared_normal_watch_icaos"] == []


def test_reconciliation_marks_core_source_d_as_evidence_watch(tmp_path: Path) -> None:
    core = tmp_path / "core.json"
    city_money = tmp_path / "city_money.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        core,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "core_verdict": "blocked_source",
                    "source_grade": "D",
                    "core_blockers": ["source_grade:D"],
                }
            ]
        },
    )
    write_json(city_money, {"rows": [{"icao": "CYYZ", "money_status": "blocked_repair", "repair_lane": "watch_repair"}]})

    payload = build_payload(
        temp_core_json=core,
        source_response_json=e,
        worklist_json=e,
        progress_json=e,
        clearance_json=e,
        city_money_json=city_money,
        core_error_json=e,
    )

    row = by_icao(payload)["CYYZ"]
    assert row["category"] == "source_evidence_watch"
    assert row["repair_lane"] == "watch_repair"
    assert payload["summary"]["source_evidence_watch_icaos"] == ["CYYZ"]
    assert payload["summary"]["core_source_block_without_repair_lane_icaos"] == []


def test_reconciliation_marks_source_core_temperature_mismatch(tmp_path: Path) -> None:
    core = tmp_path / "core.json"
    source = tmp_path / "source.json"
    city_money = tmp_path / "city_money.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        core,
        {
            "rows": [
                {
                    "icao": "KSFO",
                    "core_verdict": "blocked_source",
                    "source_grade": "D",
                    "day_max_c": 19.0,
                    "day_max_bucket": 66,
                    "current_bucket": 66,
                    "core_blockers": ["source_grade:D"],
                }
            ]
        },
    )
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "KSFO",
                    "source_grade": "D",
                    "day_max_c": 18.0,
                    "actual_bucket": "64",
                    "issues": "weak_source_grade_D_live_block|preview_blocked",
                }
            ]
        },
    )
    write_json(city_money, {"rows": [{"icao": "KSFO", "money_status": "blocked_repair", "repair_lane": "watch_repair"}]})

    payload = build_payload(
        temp_core_json=core,
        source_response_json=source,
        worklist_json=e,
        progress_json=e,
        clearance_json=e,
        city_money_json=city_money,
        core_error_json=e,
    )

    row = by_icao(payload)["KSFO"]
    assert row["category"] == "source_temp_trace_mismatch"
    assert row["source_core_temp_mismatch"] is True
    assert row["source_actual_bucket"] == 64
    assert row["core_day_max_bucket"] == 66
    assert row["source_core_bucket_delta"] == 2
    assert row["source_core_day_max_delta_c"] == 1.0
    assert payload["summary"]["source_temp_trace_mismatch_icaos"] == ["KSFO"]
