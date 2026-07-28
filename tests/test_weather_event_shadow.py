import argparse
import csv
import gzip
import io
import json
from pathlib import Path

from scripts.weather_event_shadow import event_flags, normalize_row, run
from scripts.aviation_weather_shadow import merge_cutoff_safe_weather_event


HEADER = [
    "raw_text", "station_id", "observation_time", "latitude", "longitude",
    "temp_c", "dewpoint_c", "wind_dir_degrees", "wind_speed_kt",
    "wind_gust_kt", "visibility_statute_mi", "altim_in_hg",
    "sea_level_pressure_mb", "corrected", "auto", "auto_station",
    "maintenance_indicator_on", "no_signal", "lightning_sensor_off",
    "freezing_rain_sensor_off", "present_weather_sensor_off", "wx_string",
    "sky_cover", "cloud_base_ft_agl", "flight_category",
    "three_hr_pressure_tendency_mb", "maxT_c", "minT_c", "maxT24hr_c",
    "minT24hr_c", "precip_in", "pcp3hr_in", "pcp6hr_in", "pcp24hr_in",
    "snow_in", "vert_vis_ft", "metar_type", "elevation_m",
]


def cache(rows: list[dict[str, str]]) -> bytes:
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=HEADER)
    writer.writeheader()
    writer.writerows(rows)
    return gzip.compress(stream.getvalue().encode())


def args(tmp_path: Path, station_source: Path) -> argparse.Namespace:
    return argparse.Namespace(
        station_source=station_source,
        state=tmp_path / "state.json",
        output=tmp_path / "latest.json",
        journal=tmp_path / "journal.jsonl",
        cache_url="test",
        timeout=1,
        history_hours=12.0,
        max_history_rows=36,
    )


def test_event_observer_tracks_precip_end_and_deltas(tmp_path: Path) -> None:
    station_source = tmp_path / "stations.py"
    station_source.write_text(
        "STATIONS = {'WSSS': {'lat': 1.36, 'lon': 103.99, "
        "'name': 'Singapore'}}\n",
        encoding="utf-8",
    )
    first = {
        "raw_text": "METAR WSSS 271000Z 18012KT 3SM TSRA 29/26 Q1008",
        "station_id": "WSSS",
        "observation_time": "2026-07-27T10:00:00.000Z",
        "temp_c": "29",
        "dewpoint_c": "26",
        "wind_dir_degrees": "180",
        "wind_speed_kt": "12",
        "visibility_statute_mi": "3",
        "altim_in_hg": "29.77",
        "wx_string": "TSRA",
    }
    run(args(tmp_path, station_source), cache_payload=cache([first]))
    second = dict(first)
    second.update({
        "raw_text": "METAR WSSS 271030Z 22008KT 6SM 31/25 Q1010",
        "observation_time": "2026-07-27T10:30:00.000Z",
        "temp_c": "31",
        "dewpoint_c": "25",
        "wind_dir_degrees": "220",
        "wind_speed_kt": "8",
        "visibility_statute_mi": "6+",
        "altim_in_hg": "29.83",
        "wx_string": "",
    })
    result = run(args(tmp_path, station_source), cache_payload=cache([second]))
    row = result["rows"]["WSSS"]
    assert "precipitation_ended" in row["event_flags"]
    assert row["deltas"]["30m"]["temperature_c"] == 2.0
    assert row["deltas"]["30m"]["visibility_sm"] == 3.0
    assert row["recent_precipitation_60m"] is True
    assert row["minutes_since_precipitation"] == 30.0
    assert row["recent_thunderstorm_60m"] is True
    assert "post_rain_reheating_candidate" in row["event_flags"]
    assert result["safety"]["orders_sent"] is False


def test_event_merge_requires_fact_to_have_been_known_at_cutoff() -> None:
    book = {
        "icao": "WSSS",
        "captured_at_utc": "2026-07-27T10:35:00Z",
        "model_features": {},
    }
    event = {
        "observed_at_utc": "2026-07-27T10:30:00Z",
        "first_received_at_utc": "2026-07-27T10:31:00Z",
        "visibility_sm": 6,
        "event_flags": ["precipitation_ended"],
        "deltas": {"30m": {"temperature_c": 2}},
        "source": "test",
    }
    merged = merge_cutoff_safe_weather_event(book, event)
    physics = merged["model_features"]["aviation_weather"]
    assert physics["weather_event_flags"] == ["precipitation_ended"]
    assert physics["weather_event_deltas_30m"]["temperature_c"] == 2

    future = dict(event, first_received_at_utc="2026-07-27T10:36:00Z")
    assert merge_cutoff_safe_weather_event(book, future) == book


def test_event_flags_detect_convective_outflow() -> None:
    current = {
        "phenomena": [],
        "temp_c": 29,
        "pressure_hpa": 1010,
        "wind_speed_kt": 16,
        "wind_direction_deg": 250,
    }
    previous = {"phenomena": []}
    flags = event_flags(
        current,
        previous,
        {
            "30m": {
                "temperature_c": -2,
                "pressure_hpa": 1.2,
                "wind_speed_kt": 7,
                "wind_direction_change_deg": 70,
            },
            "60m": {},
        },
    )
    assert "convective_outflow_candidate" in flags
    assert "cold_front_passage_candidate" in flags


def test_raw_metar_recovers_convective_cloud_and_vicinity_shower() -> None:
    normalized = normalize_row(
        {
            "raw_text": (
                "METAR RPLL 280600Z 28008KT 9999 VCSH "
                "FEW023CB SCT025 BKN100 31/26 Q1008"
            ),
            "station_id": "RPLL",
            "observation_time": "2026-07-28T06:00:00Z",
            "temp_c": "31",
            "dewpoint_c": "26",
            "wx_string": "",
            "sky_cover": "",
        },
        received_at_utc="2026-07-28T06:01:00Z",
    )
    flags = event_flags(normalized, {"phenomena": []}, {"30m": {}, "60m": {}})

    assert normalized["phenomena"] == ["VCSH"]
    assert normalized["sky"][0] == {
        "cover": "FEW023CB",
        "base_ft_agl": 2300,
    }
    assert "precipitation_started" in flags
    assert "convective_cloud_active" in flags


def test_fetch_failure_preserves_last_good(
    tmp_path: Path,
    monkeypatch,
) -> None:
    station_source = tmp_path / "stations.py"
    station_source.write_text(
        "STATIONS = {'WSSS': {'lat': 1.36, 'lon': 103.99}}\n",
        encoding="utf-8",
    )
    first = {
        "raw_text": "METAR WSSS 271000Z 18005KT 6SM 30/25 Q1008",
        "station_id": "WSSS",
        "observation_time": "2026-07-27T10:00:00.000Z",
        "temp_c": "30",
        "dewpoint_c": "25",
        "wind_dir_degrees": "180",
        "wind_speed_kt": "5",
        "visibility_statute_mi": "6+",
        "altim_in_hg": "29.77",
    }
    local_args = args(tmp_path, station_source)
    run(local_args, cache_payload=cache([first]))

    def fail(*_args, **_kwargs):
        raise OSError("temporary source failure")

    monkeypatch.setattr("scripts.weather_event_shadow.fetch_cache", fail)
    result = run(local_args)
    assert result["refresh_status"] == "last_good_preserved"
    assert result["rows"]["WSSS"]["temp_c"] == 30
    assert result["safety"]["orders_sent"] is False
