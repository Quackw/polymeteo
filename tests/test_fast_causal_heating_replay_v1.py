from datetime import datetime, timezone
import json

from work.build_fast_causal_heating_replay_v1 import build


def test_replay_uses_only_pre_boundary_officially_closed_rows(tmp_path) -> None:
    journal = tmp_path / "journal.jsonl"
    rows = []
    for day, maximum, trend, recorded in (
        ("2026-08-01", 30, 1.0, "2026-08-01T10:00:00+00:00"),
        ("2026-08-02", 31, 1.5, "2026-08-02T10:00:00+00:00"),
        ("2026-08-18", 32, 2.0, "2026-08-18T08:30:00+00:00"),
    ):
        rows.append({
            "recorded_at_utc": recorded, "icao": "TEST", "local_date": day,
            "weather_snapshot": {
                "observed_at_utc": recorded, "current_temp_c": maximum,
                "observed_max_c": maximum, "trend_30m_c": trend,
                "local_time": recorded,
            },
        })
    journal.write_text("".join(json.dumps(row) + "\n" for row in rows))
    closeouts = {"passports": {
        "TEST|2026-08-01": {"status": "PROVEN", "source_finalized": True, "official_daily_max_c": 32},
        "TEST|2026-08-02": {"status": "PROVEN", "source_finalized": True, "official_daily_max_c": 32},
        "TEST|2026-08-18": {"status": "PROVEN", "source_finalized": True, "official_daily_max_c": 34},
    }}
    result = build(
        journal, closeouts,
        training_cutoff=datetime(2026, 8, 18, 8, tzinfo=timezone.utc),
        min_samples=2,
        profiles={"stations": {"TEST": {
            "p10_local": "09:00", "median_peak_local": "11:00", "p90_local": "13:00"
        }}},
    )
    assert result["sample_count"] == 2
    assert result["rejected"]["post_cutoff"] == 1
    band = result["calibration"]["heating_2_0_to_4_0_cph"]
    assert band["status"] == "PROVEN"
    assert band["low_c"] == 1.1
    assert band["median_c"] == 1.5
    assert band["high_c"] == 1.9
    assert result["paper_positions_created"] == 0
