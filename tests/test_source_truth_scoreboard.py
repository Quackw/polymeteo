from __future__ import annotations

import json
from pathlib import Path

from scripts.source_truth_scoreboard import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_source_truth_scoreboard_groups_truth_by_current_source_assignment(tmp_path: Path) -> None:
    truth = tmp_path / "truth.json"
    source = tmp_path / "source.json"
    settlement = tmp_path / "settlement.json"
    write_json(
        truth,
        {
            "rows": [
                {"icao": "CYYZ", "local_date": "2026-06-05", "audit_verdict": "exact_hit", "bucket_error": 0},
                {"icao": "KATL", "local_date": "2026-06-05", "audit_verdict": "wrong_bucket", "bucket_error": 2},
                {"icao": "KLGA", "local_date": "2026-06-05", "audit_verdict": "pending_truth", "bucket_error": None},
            ]
        },
    )
    write_json(
        source,
        {
            "rows": [
                {"icao": "CYYZ", "primary_observed_source": "metar"},
                {"icao": "KATL", "primary_observed_source": "metar"},
                {"icao": "KLGA", "primary_observed_source": "wu_hourly"},
            ]
        },
    )
    write_json(
        settlement,
        {
            "rows": [
                {"icao": "CYYZ", "local_date": "2026-06-05", "source_match_status": "match"},
                {"icao": "KATL", "local_date": "2026-06-05", "source_match_status": "match"},
                {"icao": "KLGA", "local_date": "2026-06-05", "source_match_status": "mismatch"},
            ]
        },
    )

    payload = build_payload(
        truth_audit_json=truth,
        source_conflict_json=source,
        settlement_audit_json=settlement,
        generated_at_utc="2026-06-05T00:00:00+00:00",
    )

    by_source = {row["source_name"]: row for row in payload["rows"]}
    assert by_source["metar"]["scored_rows"] == 2
    assert by_source["metar"]["usable_hit_rate"] == 0.5
    assert by_source["metar"]["wrong_bucket_rate"] == 0.5
    assert by_source["wu_hourly"]["pending_truth_rows"] == 1
    assert by_source["wu_hourly"]["current_settlement_match_rate"] == 0.0
