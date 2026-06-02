from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_hard_source_drilldown import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_hard_source_drilldown_keeps_conflicted_city_live_blocked(tmp_path: Path) -> None:
    source_response = tmp_path / "source_response.json"
    source_conflict = tmp_path / "source_conflict.json"
    source_grade = tmp_path / "source_grade.json"
    source_thermal = tmp_path / "source_thermal.json"
    source_passport = tmp_path / "source_passport.json"
    write_json(
        source_response,
        {
            "rows": [
                {
                    "icao": "ZSPD",
                    "city": "Shanghai",
                    "source_grade": "C",
                    "fastest_obs_age_min": 5,
                    "actual_bucket": 23,
                    "actual_bucket_scanned": True,
                    "topology_status": "quote_rows_present",
                    "open_child_market_count": 9,
                    "source_flags": "taf_conflict",
                    "issues": "source_conflict|medium_source_grade_C",
                }
            ]
        },
    )
    write_json(
        source_conflict,
        {
            "rows": [
                {
                    "classification": "hard_source_conflict",
                    "icao": "ZSPD",
                    "city": "Shanghai",
                    "blockers": "taf_conflict|source_grade_not_AB",
                }
            ]
        },
    )
    write_json(
        source_grade,
        {
            "rows": [
                {
                    "classification": "hard_grade_c",
                    "icao": "ZSPD",
                    "city": "Shanghai",
                    "blockers": "taf_conflict",
                }
            ]
        },
    )
    write_json(
        source_thermal,
        {
            "rows": [
                {
                    "icao": "ZSPD",
                    "opportunity_class": "post_peak_upper_NO_candidate",
                    "movement_status": "post_peak_or_stalling",
                    "current_c": 22.5,
                    "day_max_c": 23,
                    "upper_yes_bucket": 24,
                    "upper_yes_max": 0.4,
                }
            ]
        },
    )
    write_json(source_passport, {"rows": []})

    payload = build_payload(
        source_response_json=source_response,
        source_conflict_json=source_conflict,
        source_grade_json=source_grade,
        source_thermal_json=source_thermal,
        source_passport_json=source_passport,
        generated_at_utc="2026-05-24T12:00:00+00:00",
    )

    assert payload["summary"]["hard_source_city_count"] == 1
    assert payload["summary"]["live_allowed"] == 0
    row = payload["rows"][0]
    assert row["icao"] == "ZSPD"
    assert row["live_verdict"] == "live_blocked"
    assert row["repair_lane"] == "taf_mapping_watch"
    assert row["repair_priority"] == "P1"
    assert row["trade_policy"] == "shadow_only_until_clear"
    assert row["blocks_other_cities"] is False
    assert "taf_conflict" in row["hard_blockers"]
    assert "shadow" in row["operator_action"] or "live-blocked" in row["operator_action"]


def test_hard_source_drilldown_downgrades_clean_settlement_mapping_to_watch(tmp_path: Path) -> None:
    source_response = tmp_path / "source_response.json"
    source_conflict = tmp_path / "source_conflict.json"
    source_grade = tmp_path / "source_grade.json"
    source_thermal = tmp_path / "source_thermal.json"
    source_passport = tmp_path / "source_passport.json"
    write_json(
        source_response,
        {
            "rows": [
                {
                    "icao": "RKPK",
                    "city": "Busan",
                    "source_grade": "C",
                    "fastest_obs_age_min": 5,
                    "actual_bucket": 29,
                    "actual_bucket_scanned": True,
                    "topology_status": "quote_rows_present",
                    "open_child_market_count": 9,
                    "source_flags": "taf_conflict|forecast_above_daymax_after_peak",
                    "issues": "source_conflict|medium_source_grade_C",
                }
            ]
        },
    )
    write_json(
        source_conflict,
        {
            "rows": [
                {
                    "classification": "hard_source_conflict",
                    "icao": "RKPK",
                    "city": "Busan",
                    "blockers": "taf_conflict|forecast_above_daymax_after_peak|source_grade_not_AB",
                }
            ]
        },
    )
    write_json(source_grade, {"rows": []})
    write_json(source_thermal, {"rows": []})
    write_json(
        source_passport,
        {
            "rows": [
                {
                    "icao": "RKPK",
                    "source_grade": "B",
                    "source_status": "contract_ok",
                    "settlement_match_status": "match",
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=source_response,
        source_conflict_json=source_conflict,
        source_grade_json=source_grade,
        source_thermal_json=source_thermal,
        source_passport_json=source_passport,
        generated_at_utc="2026-05-24T12:00:00+00:00",
    )

    assert payload["summary"]["hard_source_city_count"] == 0
    assert payload["summary"]["settlement_downgraded_to_watch_icaos"] == ["RKPK"]
