from __future__ import annotations

import json
from pathlib import Path

from scripts.source_weak_grade_evidence_board import build_payload


def write_json(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def empty(path: Path) -> Path:
    return write_json(path, {"rows": []})


def test_weak_grade_fresh_wu_actual_counts_for_shadow_not_money(tmp_path: Path) -> None:
    source = write_json(
        tmp_path / "source.json",
        {
            "rows": [
                {
                    "icao": "RPLL",
                    "city": "Manila",
                    "source_grade": "D",
                    "fastest_obs_age_min": 2,
                    "wu_age_min": 2,
                    "metar_age_min": 38,
                    "actual_bucket": "32",
                    "actual_bucket_scanned": True,
                    "open_child_market_count": 11,
                    "source_flags": "stale_metar|taf_conflict|nowcast_conflict",
                    "issues": "weak_source_grade_D_live_block|source_conflict",
                }
            ]
        },
    )
    progress = write_json(
        tmp_path / "progress.json",
        {
            "rows": [
                {
                    "icao": "RPLL",
                    "repair_status": "still_blocked",
                    "repair_lane": "weak_runtime_source_repair",
                    "sample_blockers": ["runtime_grade_not_AB"],
                }
            ]
        },
    )
    e = empty(tmp_path / "empty.json")

    payload = build_payload(
        source_response_json=source,
        repair_progress_json=progress,
        source_tail_json=e,
        forward_tracker_json=e,
    )

    row = next(row for row in payload["rows"] if row["icao"] == "RPLL")
    assert row["weak_grade_status"] == "settlement_actual_shadow_ok_money_blocked"
    assert row["money_allowed_by_this_report"] is False
    assert "RPLL" in payload["summary"]["simulation_evidence_ok_icaos"]


def test_weak_grade_stale_actual_requires_repair_before_simulation(tmp_path: Path) -> None:
    source = write_json(
        tmp_path / "source.json",
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "source_grade": "D",
                    "fastest_obs_age_min": 90,
                    "wu_age_min": 90,
                    "actual_bucket": "61",
                    "actual_bucket_scanned": True,
                    "open_child_market_count": 11,
                    "source_flags": "stale_metar|taf_conflict",
                    "issues": "weak_source_grade_D_live_block|source_conflict",
                }
            ]
        },
    )
    progress = write_json(tmp_path / "progress.json", {"rows": [{"icao": "KBKF", "sample_blockers": []}]})
    e = empty(tmp_path / "empty.json")

    payload = build_payload(
        source_response_json=source,
        repair_progress_json=progress,
        source_tail_json=e,
        forward_tracker_json=e,
    )

    row = next(row for row in payload["rows"] if row["icao"] == "KBKF")
    assert row["weak_grade_status"] == "repair_required_before_simulation"
    assert "actual_not_fresh:90.0" in row["sample_blockers"]
    assert "KBKF" in payload["summary"]["repair_required_icaos"]


def test_source_c_closeout_mode_stays_money_blocked(tmp_path: Path) -> None:
    source = write_json(
        tmp_path / "source.json",
        {
            "rows": [
                {
                    "icao": "OEJN",
                    "city": "Jeddah",
                    "source_grade": "C",
                    "fastest_obs_age_min": 6,
                    "wu_age_min": 6,
                    "actual_bucket": "34",
                    "actual_bucket_scanned": True,
                    "open_child_market_count": 11,
                    "source_flags": "stale_metar",
                    "issues": "medium_source_grade_C",
                }
            ]
        },
    )
    progress = write_json(
        tmp_path / "progress.json",
        {"rows": [{"icao": "OEJN", "sample_blockers": ["missing_closeout_evidence_mode"]}]},
    )
    e = empty(tmp_path / "empty.json")

    payload = build_payload(
        source_response_json=source,
        repair_progress_json=progress,
        source_tail_json=e,
        forward_tracker_json=e,
    )

    row = next(row for row in payload["rows"] if row["icao"] == "OEJN")
    assert row["weak_grade_status"] == "repair_required_before_simulation"
    assert "missing_closeout_evidence_mode" in row["sample_blockers"]
    assert row["money_allowed_by_this_report"] is False
