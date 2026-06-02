from __future__ import annotations

import json
from pathlib import Path

from scripts.p0_source_settlement_repair_drilldown import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_p0_drilldown_keeps_exact_three_cities_and_source_truth(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    hard = tmp_path / "hard.json"
    empty = tmp_path / "empty.json"
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "RKPK",
                    "city": "Busan",
                    "settlement_source_family": "WU",
                    "settlement_station": "RKPK",
                    "primary_fact_source": "weather_underground_settlement",
                    "source_grade": "B",
                    "source_status": "contract_ok",
                    "settlement_match_status": "match",
                }
            ]
        },
    )
    write_json(response, {"rows": [{"icao": "RKPK", "actual_bucket": "29", "actual_bucket_scanned": True, "source_grade": "C"}]})
    write_json(conflict, {"rows": [{"icao": "RKPK", "classification": "hard_source_conflict", "blockers": "taf_conflict|forecast_above_daymax_after_peak"}]})
    write_json(hard, {"rows": [{"icao": "RKPK", "hard_blockers": "taf_conflict|forecast_above_daymax_after_peak", "repair_lane": "taf_ceiling_after_peak"}]})
    write_json(empty, {"rows": []})

    payload = build_payload(
        source_passport_json=source,
        source_response_json=response,
        source_conflict_json=conflict,
        hard_source_json=hard,
        d_group_json=empty,
        passport_json=empty,
        generated_at_utc="2026-06-01T00:00:00+00:00",
    )

    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert set(by_icao) == {"RKPK", "SBGR", "ZHHH"}
    assert by_icao["RKPK"]["settlement_source_exact"] == "WU:RKPK via weather_underground_settlement"
    assert by_icao["RKPK"]["settlement_mapping_ok"] is True
    assert by_icao["RKPK"]["p0_active"] is True
    assert "TAF/model ceiling" in by_icao["RKPK"]["why_conflict"]
    assert "city disappears from thermal_core_hard_source_drilldown" in by_icao["RKPK"]["exit_condition_from_p0"]
    assert payload["summary"]["live_allowed"] == 0


def test_p0_drilldown_identifies_stale_actual_repair(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    hard = tmp_path / "hard.json"
    empty = tmp_path / "empty.json"
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "settlement_source_family": "WU",
                    "settlement_station": "SBGR",
                    "primary_fact_source": "weather_underground_settlement",
                    "source_grade": "B",
                    "source_status": "contract_ok",
                    "settlement_match_status": "match",
                }
            ]
        },
    )
    write_json(response, {"rows": [{"icao": "SBGR", "fastest_obs_age_min": 1400, "source_flags": "stale_metar", "source_grade": "D"}]})
    write_json(conflict, {"rows": [{"icao": "SBGR", "classification": "hard_source_conflict", "blockers": "obs_not_fresh_enough_for_advisory|source_grade_not_AB"}]})
    write_json(hard, {"rows": [{"icao": "SBGR", "hard_blockers": "obs_not_fresh_enough_for_advisory|source_grade_not_AB", "repair_lane": "taf_grade_pressure"}]})
    write_json(empty, {"rows": []})

    payload = build_payload(
        source_passport_json=source,
        source_response_json=response,
        source_conflict_json=conflict,
        hard_source_json=hard,
        d_group_json=empty,
        passport_json=empty,
    )

    row = next(row for row in payload["rows"] if row["icao"] == "SBGR")
    assert row["settlement_mapping_ok"] is True
    assert "stale/weak" in row["why_conflict"]
    assert "fresh actual returns" in row["exit_condition_from_p0"]
