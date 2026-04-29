from __future__ import annotations

import csv
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from analysis import project_london_dual_temperature_ensemble as london


def _hour(iso_utc: str, temp: float):
    stamp = datetime.fromisoformat(iso_utc.replace("Z", "+00:00")).astimezone(timezone.utc)
    local = stamp.astimezone(london.LONDON_TZ)
    return {
        "timestamp_utc": stamp,
        "timestamp_local": local,
        "local_date": local.date().isoformat(),
        "temperature_c": temp,
        "source_name": "fixture",
        "source_conflict": "",
    }


def test_london_segments_classify_min_and_max_windows():
    assert london.london_tmin_segment(datetime(2026, 4, 27, 6, 0)) == "morning_cold"
    assert london.london_tmin_segment(datetime(2026, 4, 27, 22, 0)) == "evening_cold"
    assert london.london_tmin_segment(datetime(2026, 4, 27, 14, 0)) == "daytime_low_unusual"
    assert london.london_tmax_segment(datetime(2026, 4, 27, 15, 0)) == "normal_day_peak"
    assert london.london_tmax_segment(datetime(2026, 4, 27, 20, 0)) == "late_or_evening_peak"


def test_dual_archive_preserves_london_local_date_across_dst():
    rows = [
        _hour("2026-03-29T00:30:00Z", 5.0),
        _hour("2026-03-29T12:30:00Z", 17.0),
        _hour("2026-03-29T21:30:00Z", 8.0),
    ]
    daily = london.build_dual_daily_archive(rows)
    assert len(daily) == 1
    assert daily[0]["date"] == "2026-03-29"
    assert daily[0]["tmin_bucket"] == "5"
    assert daily[0]["tmax_bucket"] == "17"
    assert daily[0]["tmin_segment"] == "morning_cold"
    assert daily[0]["tmax_segment"] == "normal_day_peak"


def test_daily_member_stats_compute_tmax_and_tmin_spread():
    per_member_day = {
        ("m1", "2026-04-27"): [(datetime(2026, 4, 27, 6), 8.0), (datetime(2026, 4, 27, 15), 18.0)],
        ("m2", "2026-04-27"): [(datetime(2026, 4, 27, 6), 10.0), (datetime(2026, 4, 27, 15), 20.0)],
        ("m3", "2026-04-27"): [(datetime(2026, 4, 27, 6), 12.0), (datetime(2026, 4, 27, 15), 22.0)],
    }
    stats = london.daily_stats_from_member_day("fixture", per_member_day, "unit")
    by_metric = {row["metric"]: row for row in stats}
    assert by_metric["tmax"]["member_count"] == 3
    assert by_metric["tmax"]["mean_c"] == "20.00"
    assert by_metric["tmin"]["mean_c"] == "10.00"
    assert by_metric["tmax"]["edge_note"] == "tmax_wide_distribution_watch"


def test_tmax_settlement_summary_prefers_wu_city_when_archive_mismatches():
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "crosscheck.csv"
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["wu_bucket", "archive_raw_bucket"])
            writer.writeheader()
            writer.writerow({"wu_bucket": "18", "archive_raw_bucket": "17"})
            writer.writerow({"wu_bucket": "19", "archive_raw_bucket": "18"})
            writer.writerow({"wu_bucket": "20", "archive_raw_bucket": "20"})
        summary = london.summarize_tmax_settlement(path)
    assert summary["best_candidate"] == "WU_city"
    assert summary["candidates"]["WU_city"]["match_rate"] == 1.0
    assert summary["tmax_status"] == "WATCH_NOT_TRADING"


def test_london_decision_does_not_promote_tmin_without_closeout_sample():
    decision = london.build_decision(
        {"status": "READY"},
        {"tmax_status": "WATCH_NOT_TRADING", "best_candidate": "WU_city"},
        [
            {"metric": "tmin", "spread_c": "2.00"},
            {"metric": "tmax", "spread_c": "2.50"},
        ],
        [{"source": "gribstream_aifs_ens", "status": "OK"}],
    )
    assert decision["tmax_readiness"] == "WATCH"
    assert decision["tmin_readiness"] == "PAPER_SHADOW"
    assert "auto-trading" in decision["blocked"]
