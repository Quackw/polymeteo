from datetime import datetime, timedelta, timezone

from core.all_city_source_fast_check_v1 import (
    AdaptiveAllCityScheduler,
    canonical_noaa_raw,
    latest_rows_by_station,
)


NOW = datetime(2026, 8, 30, 8, 0, tzinfo=timezone.utc)


def test_full_sweep_is_starvation_free_within_fifteen_seconds() -> None:
    scheduler = AdaptiveAllCityScheduler(("KATL", "RJTT", "NZWN"))
    assert set(scheduler.due(NOW)) == {"KATL", "RJTT", "NZWN"}
    scheduler.mark_checked(scheduler.stations, NOW)
    assert scheduler.due(NOW + timedelta(seconds=14.9)) == []
    assert set(scheduler.due(NOW + timedelta(seconds=15))) == set(
        scheduler.stations
    )


def test_new_observation_temporarily_boosts_station_only() -> None:
    scheduler = AdaptiveAllCityScheduler(("KATL", "RJTT"))
    scheduler.mark_checked(scheduler.stations, NOW)
    scheduler.mark_observation("KATL", NOW - timedelta(minutes=1), NOW)
    assert scheduler.due(NOW + timedelta(seconds=5)) == ["KATL"]
    assert set(scheduler.due(NOW + timedelta(seconds=15))) == {"KATL", "RJTT"}


def test_expected_update_window_becomes_hot_without_starving_cold_station() -> None:
    scheduler = AdaptiveAllCityScheduler(("KATL", "RJTT"))
    row = scheduler.rows["KATL"]
    row.last_observed_at = NOW - timedelta(minutes=29)
    row.expected_interval_seconds = 1800
    scheduler.mark_checked(scheduler.stations, NOW)
    assert scheduler.interval_for("KATL", NOW) == 5
    assert scheduler.interval_for("RJTT", NOW) == 15
    assert scheduler.due(NOW + timedelta(seconds=5)) == ["KATL"]
    assert "RJTT" in scheduler.due(NOW + timedelta(seconds=15))


def test_batch_projection_selects_latest_report_not_last_json_row() -> None:
    rows = [
        {"icaoId": "KATL", "reportTime": "2026-08-30T07:00:00Z", "temp": 24},
        {"icaoId": "KATL", "reportTime": "2026-08-30T06:00:00Z", "temp": 25},
        {"icaoId": "RJTT", "reportTime": "2026-08-30T07:30:00Z", "temp": 28},
    ]
    latest = latest_rows_by_station(rows)
    assert latest["KATL"]["temp"] == 24
    assert latest["RJTT"]["temp"] == 28


def test_awc_transport_prefix_normalizes_to_noaa_txt_identity() -> None:
    body = "KATL 300652Z 08004KT 10SM FEW250 24/21 A3015 RMK AO2 $"
    assert canonical_noaa_raw(f"METAR {body}") == body
    assert canonical_noaa_raw(f"SPECI {body}") == body
    assert canonical_noaa_raw(body) == body
