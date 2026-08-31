import json

from scripts.build_city_heating_history_extended import (
    compare_overlap,
    grade_historical_days,
    load_wu_historical,
)
from scripts.build_city_heating_timing_archive import build_archive


def _wu_row(local_date, maximum, observed, captured):
    return {
        "schema_version": "wu-fast-current-v1",
        "fetch_status": "ok",
        "station": "OEJN",
        "city": "Jeddah",
        "observed_local_date": local_date,
        "observed_at_utc": observed,
        "captured_at_utc": captured,
        "native_unit": "C",
        "temp_native": maximum,
        "local_day_max_native": maximum,
    }


def test_historical_loader_uses_observed_local_date_not_filename(tmp_path):
    path = tmp_path / "wu_fast_current_snapshots_2026-08-20.jsonl"
    rows = [
        _wu_row("2026-08-20", 38, "2026-08-20T08:00:00Z", "2026-08-20T08:05:00Z"),
        _wu_row("2026-08-21", 31, "2026-08-20T21:10:00Z", "2026-08-20T21:15:00Z"),
    ]
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    converted, coverage = load_wu_historical([str(path)])
    assert {row["local_date"] for row in converted} == {"2026-08-20", "2026-08-21"}
    assert set(coverage) == {("OEJN", "2026-08-20"), ("OEJN", "2026-08-21")}
    assert all(row["eligible_for_profit_proof"] is False for row in converted)


def test_historical_grade_and_overlap_are_explicit(tmp_path):
    path = tmp_path / "history.jsonl"
    rows = []
    for index, maximum in enumerate([34, 35, 36, 37, 38, 39, 39, 39]):
        rows.append(_wu_row(
            "2026-08-20",
            maximum,
            f"2026-08-20T{6 + index:02d}:00:00Z",
            f"2026-08-20T{6 + index:02d}:05:00Z",
        ))
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    converted, coverage = load_wu_historical([str(path)])
    historical = build_archive(converted)
    grade_historical_days(historical, coverage)
    assert historical["station_days"][0]["evidence_grade"] == "A"
    strict = build_archive(converted)
    comparison = compare_overlap(strict, historical)
    assert comparison["overlap_station_days"] == 1
    assert comparison["same_last_retained_max_rate"] == 1.0
