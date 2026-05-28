from __future__ import annotations

import json
from pathlib import Path

from scripts.source_conflict_sensitivity_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_build_payload_classifies_hard_and_advisory_conflicts(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    degraded = tmp_path / "degraded.json"
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "KSEA",
                    "city": "Seattle",
                    "source_grade": "B",
                    "fastest_obs_age_min": 3,
                    "actual_bucket": "64",
                    "actual_bucket_scanned": True,
                    "scanned_strikes": "63|64|65",
                    "topology_status": "quote_rows_present",
                    "open_child_market_count": 3,
                    "source_flags": "nowcast_conflict|forecast_stale|model_cycle_stale",
                    "issues": "source_conflict|preview_blocked",
                },
                {
                    "icao": "ZSPD",
                    "city": "Shanghai",
                    "source_grade": "C",
                    "fastest_obs_age_min": 8,
                    "actual_bucket": "23",
                    "actual_bucket_scanned": True,
                    "scanned_strikes": "23|24|25",
                    "topology_status": "quote_rows_present",
                    "open_child_market_count": 3,
                    "source_flags": "nowcast_conflict|taf_conflict|forecast_above_daymax_after_peak",
                    "issues": "source_conflict|medium_source_grade_C",
                },
                {
                    "icao": "LFPB",
                    "city": "Paris",
                    "source_grade": "B",
                    "fastest_obs_age_min": 5,
                    "actual_bucket": "20",
                    "actual_bucket_scanned": True,
                    "scanned_strikes": "19|20|21",
                    "topology_status": "quote_rows_present",
                    "open_child_market_count": 3,
                    "source_flags": "nowcast_conflict|forecast_stale",
                    "issues": "nowcast_conflict_advisory",
                },
                {
                    "icao": "RKSI",
                    "city": "Seoul",
                    "source_grade": "B",
                    "fastest_obs_age_min": 5,
                    "actual_bucket": "17",
                    "actual_bucket_scanned": True,
                    "scanned_strikes": "16|17|18",
                    "topology_status": "child_market_open",
                    "open_child_market_count": 2,
                    "source_flags": "consensus_sparse_support|taf_conflict",
                    "issues": "taf_conflict_advisory|preview_blocked",
                },
                {
                    "icao": "ZGSZ",
                    "city": "Shenzhen",
                    "source_grade": "B",
                    "fastest_obs_age_min": 6,
                    "actual_bucket": "28",
                    "actual_bucket_scanned": True,
                    "scanned_strikes": "27|28|29|30",
                    "topology_status": "quote_rows_present",
                    "open_child_market_count": 4,
                    "source_flags": "consensus_sparse_support|nearby_all_stale|nowcast_conflict|taf_conflict",
                    "issues": "source_conflict|preview_blocked",
                },
            ]
        },
    )
    write_json(
        degraded,
        {
            "rows": [
                {"icao": "KSEA", "promotion_lane": "source_degraded"},
                {"icao": "ZSPD", "promotion_lane": "source_degraded"},
                {"icao": "LFPB", "promotion_lane": "watch"},
                {"icao": "RKSI", "promotion_lane": "watch"},
                {"icao": "ZGSZ", "promotion_lane": "source_degraded"},
            ]
        },
    )

    payload = build_payload(
        source_json=source,
        degraded_json=degraded,
        generated_at_utc="2026-05-24T13:00:00+00:00",
    )

    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert by_icao["KSEA"]["classification"] == "candidate_for_advisory_downgrade"
    assert by_icao["ZSPD"]["classification"] == "hard_source_conflict"
    assert "taf_conflict" in by_icao["ZSPD"]["blockers"]
    assert by_icao["LFPB"]["classification"] == "advisory_nowcast_conflict"
    assert by_icao["RKSI"]["classification"] == "advisory_taf_mapping_conflict"
    assert by_icao["ZGSZ"]["classification"] == "advisory_taf_mapping_conflict"
    assert payload["summary"]["hard_source_conflict_count"] == 1
    assert payload["summary"]["advisory_or_candidate_count"] == 4
