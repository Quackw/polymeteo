from datetime import datetime, timezone

from core.weather_pipeline_health import assess_day_state


NOW = datetime(2026, 8, 3, 12, 0, tzinfo=timezone.utc)


def row(*, date="2026-08-03", observed="2026-08-03T11:40:00+00:00", temp=30.0, maximum=31.0, phase="near_peak"):
    return {
        "date": date,
        "day_max": maximum,
        "last_good_metar": {"obs_dt": observed, "temp_c": temp},
        "last_day_state_info": {"temperature_phase": phase, "remaining_gain": 0.4},
    }


def test_large_stale_snapshot_cannot_be_green():
    rows = {"ZBAA": row(date="2026-08-01")}
    result = assess_day_state(rows, as_of_utc=NOW, minimum_stations=1)
    assert result["status"] == "degraded"
    assert "date_aligned_count" in result["failed_dimensions"]
    assert "ZBAA" in result["missing_stations"]["date_alignment"]


def test_fresh_complete_station_is_green_in_its_local_day():
    result = assess_day_state({"ZBAA": row()}, as_of_utc=NOW, minimum_stations=1)
    assert result["status"] == "ok"
    assert result["counts"]["fresh_observation_count"] == 1


def test_freshness_is_not_inferred_from_row_count():
    rows = {
        "ZBAA": row(observed="2026-08-03T08:00:00+00:00"),
        "ZUCK": row(observed="2026-08-03T08:00:00+00:00"),
    }
    result = assess_day_state(rows, as_of_utc=NOW, minimum_stations=2)
    assert result["status"] == "degraded"
    assert result["counts"]["station_count"] == 2
    assert result["counts"]["fresh_observation_count"] == 0


def test_local_date_is_station_specific_across_utc_midnight():
    at_midnight = datetime(2026, 8, 3, 23, 30, tzinfo=timezone.utc)
    rows = {
        "ZBAA": row(date="2026-08-04", observed="2026-08-03T23:20:00+00:00"),
        "KLAX": row(date="2026-08-03", observed="2026-08-03T23:20:00+00:00"),
    }
    result = assess_day_state(rows, as_of_utc=at_midnight, minimum_stations=2)
    assert result["status"] == "ok"
    assert result["counts"]["date_aligned_count"] == 2


def test_missing_fields_are_observed_not_filtered():
    result = assess_day_state({"ZBAA": {"date": "2026-08-03"}}, as_of_utc=NOW, minimum_stations=1)
    assert result["status"] == "degraded"
    assert result["all_observations_retained"] is True
    assert result["blocking_signal_filter_added"] is False
