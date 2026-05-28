from __future__ import annotations

import json
from pathlib import Path

from scripts.hko_zgsz_source_conflict_drilldown import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_drilldown_separates_hko_mechanics_from_zgsz_advisory_noise(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    sensitivity = tmp_path / "sensitivity.json"
    passport = tmp_path / "passport.json"
    upgrade = tmp_path / "upgrade.json"
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "HKO",
                    "city": "Hong Kong",
                    "source_grade": "C",
                    "fastest_obs_source": "metar",
                    "fastest_obs_age_min": 23,
                    "actual_bucket": "29",
                    "actual_bucket_scanned": False,
                    "topology_status": "missing",
                    "open_child_market_count": 0,
                    "scanned_strikes": "",
                    "source_flags": "nowcast_conflict|taf_missing",
                    "issues": "medium_source_grade_C|source_conflict|missing_market_topology|actual_bucket_not_scanned",
                },
                {
                    "icao": "ZGSZ",
                    "city": "Shenzhen",
                    "source_grade": "B",
                    "fastest_obs_source": "metar",
                    "fastest_obs_age_min": 6,
                    "actual_bucket": "28",
                    "actual_bucket_scanned": True,
                    "topology_status": "quote_rows_present",
                    "open_child_market_count": 4,
                    "scanned_strikes": "27|28|29|30",
                    "source_flags": "nowcast_conflict|taf_conflict",
                    "issues": "taf_conflict_advisory|preview_blocked",
                },
            ]
        },
    )
    write_json(
        sensitivity,
        {
            "rows": [
                {"icao": "HKO", "classification": "hard_source_conflict"},
                {"icao": "ZGSZ", "classification": "advisory_taf_mapping_conflict"},
            ]
        },
    )
    write_json(passport, {"rows": [{"icao": "HKO", "rating": "D"}, {"icao": "ZGSZ", "rating": "C"}]})
    write_json(upgrade, {"rows": [{"icao": "HKO", "upgrade_action": "repair_source"}, {"icao": "ZGSZ", "upgrade_action": "collect"}]})

    payload = build_payload(
        source_json=source,
        sensitivity_json=sensitivity,
        passport_json=passport,
        upgrade_json=upgrade,
    )
    by_icao = {row["icao"]: row for row in payload["rows"]}

    assert by_icao["HKO"]["classification"] == "mechanics_blocker"
    assert by_icao["ZGSZ"]["classification"] == "advisory_source_noise"
    assert payload["summary"]["mechanics_blockers"] == 1
    assert payload["summary"]["advisory_source_noise"] == 1
