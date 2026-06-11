from __future__ import annotations

from datetime import date

from scripts.moscow_archive_readiness_outputs import (
    cap_readiness_for_cutoff,
    field_coverage,
    render_quality_summary,
    render_readiness,
)


def test_field_coverage_ignores_blank_and_none() -> None:
    rows = [
        {"temperature_c": "12.0"},
        {"temperature_c": ""},
        {"temperature_c": None},
        {"temperature_c": "13.0"},
    ]
    assert field_coverage(rows, "temperature_c") == 0.5


def test_cap_readiness_for_cutoff_downgrades_ready_only() -> None:
    assert cap_readiness_for_cutoff("READY", 24 * 31) == "PARTIAL"
    assert cap_readiness_for_cutoff("PARTIAL", 24 * 31) == "PARTIAL"
    assert cap_readiness_for_cutoff("READY", 24 * 10) == "READY"


def test_render_quality_summary_contains_coverage_and_gap_lines() -> None:
    rows = [
        {
            "timestamp_utc": "2026-01-01T00:00:00Z",
            "timestamp_local": "2026-01-01T03:00:00+03:00",
            "temperature_c": "1.0",
            "dew_point_c": "",
            "pressure_hpa": "1000.0",
            "wind_speed": "4.0",
            "wind_direction": "180",
            "clouds": "SCT",
            "visibility_m": "9000",
            "raw_observation": "METAR",
        }
    ]
    stats = {
        "hourly_buckets": 1,
        "canonical_rows": 1,
        "multi_observation_hours": 0,
        "max_observations_per_hour": 1,
        "noaa_rows": 1,
        "iem_rows": 0,
        "temperature_conflicts": 0,
        "start_timestamp_utc": "2026-01-01T00:00:00Z",
        "end_timestamp_utc": "2026-01-01T00:00:00Z",
    }
    text = render_quality_summary(
        rows,
        stats,
        date(2026, 1, 1),
        date(2026, 1, 1),
        0,
        0,
        (0, "", ""),
        [("2026-01", 1, 24, 1 / 24)],
    )

    assert "# Moscow Archive Quality Summary" in text
    assert "Covered hourly buckets in requested window" in text
    assert "Longest missing-hour run" in text


def test_render_readiness_contains_status_and_next_steps() -> None:
    rows = [{"timestamp_utc": "2026-01-01T00:00:00Z", "temperature_c": "1.0"}]
    stats = {"hourly_buckets": 1, "canonical_rows": 1, "temperature_conflicts": 0}
    daily_stats = {
        "valid_day_rate": 1.0,
        "good_day_rate": 1.0,
        "good_days": 1,
        "total_days": 1,
        "available_good_day_rate": 1.0,
    }
    text = render_readiness("PARTIAL", rows, stats, daily_stats, date(2026, 1, 1), date(2026, 1, 1), (0, "", ""))

    assert "- Status: `PARTIAL`." in text
    assert "## Recommended Next Steps" in text
