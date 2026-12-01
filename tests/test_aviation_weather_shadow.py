import argparse
import json
from datetime import datetime, timezone

import scripts.aviation_weather_shadow as shadow_module

from scripts.aviation_weather_shadow import (
    merge_cutoff_safe_cloud_observation,
    merge_cutoff_safe_enrichment,
    observation_delivery,
    run,
)
from analysis.aviation_weather_decision import AviationWeatherSnapshot


def test_row_recording_time_is_not_reused_from_before_source_arrived(
    tmp_path, monkeypatch,
):
    times = iter((
        datetime(2026, 8, 6, 5, 54, 10, tzinfo=timezone.utc),
        datetime(2026, 8, 6, 5, 56, 0, tzinfo=timezone.utc),
    ))

    class SequencedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            value = next(times)
            return value if tz is None else value.astimezone(tz)

    monkeypatch.setattr(shadow_module, "datetime", SequencedDateTime)
    book = tmp_path / "books.jsonl"
    book.write_text(json.dumps({
        "side": "YES", "icao": "KORD", "city": "Chicago",
        "local_date": "2026-08-06",
        "captured_at_utc": "2026-08-06T05:55:39+00:00",
        "weather_facts": {
            "date_aligned": True,
            "observation_utc": "2026-08-06T05:51:00+00:00",
            "current_temp_c": 22.0, "observed_max_c": 23.0,
            "remaining_gain_c": 1.0, "cloud_cover_category": "FEW",
            "wind_speed_knots": 5, "dewpoint_c": 12,
            "precip_now_mm_h": 0, "observation_age_minutes": 4.65,
        },
    }) + "\n")
    args = argparse.Namespace(
        books=[book], state=tmp_path / "state.json",
        journal=tmp_path / "journal.jsonl", report=tmp_path / "report.json",
        initialize_at_eof=False, max_source_age_minutes=20,
    )

    run(args)

    recorded = json.loads(args.journal.read_text().splitlines()[-1])
    assert recorded["source_cutoff_utc"] == "2026-08-06T05:55:39+00:00"
    assert recorded["recorded_at_utc"] == "2026-08-06T05:56:00+00:00"


def test_observer_initializes_at_eof_and_only_reads_new_rows(tmp_path):
    book = tmp_path / "books.jsonl"
    old = {
        "side": "YES", "icao": "UUWW", "city": "Moscow", "local_date": "2026-07-23",
        "captured_at_utc": "2026-07-23T10:00:00Z",
        "weather_facts": {"date_aligned": True, "current_temp_c": 20, "observed_max_c": 20},
    }
    book.write_text(json.dumps(old) + "\n")
    args = argparse.Namespace(
        books=[book], state=tmp_path / "state.json", journal=tmp_path / "journal.jsonl",
        report=tmp_path / "report.json", initialize_at_eof=True, max_source_age_minutes=20,
    )
    assert run(args)["total_decisions"] == 0
    new = dict(old)
    new["captured_at_utc"] = "2026-07-23T10:05:00Z"
    new["weather_facts"] = {
        "date_aligned": True, "current_temp_c": 20.4, "observed_max_c": 20.4,
        "remaining_gain_c": .7, "temperature_trend_30m_c": .4,
        "cloud_cover_category": "FEW", "wind_speed_knots": 5,
        "dewpoint_c": 9, "precip_now_mm_h": 0, "observation_age_minutes": 2,
    }
    with book.open("a") as stream:
        stream.write(json.dumps(new) + "\n")
    args.initialize_at_eof = False
    report = run(args)
    assert report["new_decisions"] == 1
    assert report["total_decisions"] == 1
    assert report["safety"]["orders_sent"] is False
    recorded = json.loads(args.journal.read_text().splitlines()[-1])
    assert "baseline_decision" in recorded
    assert recorded["context_comparison"][
        "official_outcome_comparison"
    ] == "awaiting_official_outcome"


def test_same_observation_is_deduplicated_and_next_observation_gets_trend(tmp_path):
    book = tmp_path / "books.jsonl"
    book.touch()
    args = argparse.Namespace(
        books=[book], state=tmp_path / "state.json", journal=tmp_path / "journal.jsonl",
        report=tmp_path / "report.json", initialize_at_eof=True, max_source_age_minutes=20,
    )
    run(args)
    args.initialize_at_eof = False
    base = {
        "side": "YES", "icao": "UUWW", "city": "Moscow", "local_date": "2026-07-23",
        "weather_facts": {
            "date_aligned": True, "observation_utc": "2026-07-23T10:00:00Z",
            "current_temp_c": 20.0, "observed_max_c": 20.0,
            "remaining_gain_c": .8, "cloud_cover_category": "FEW",
            "wind_speed_knots": 5, "dewpoint_c": 9, "precip_now_mm_h": 0,
            "observation_age_minutes": 2,
        },
    }
    for captured in ("2026-07-23T10:01:00Z", "2026-07-23T10:02:00Z"):
        row = dict(base, captured_at_utc=captured)
        with book.open("a") as stream:
            stream.write(json.dumps(row) + "\n")
    assert run(args)["new_decisions"] == 1
    later = json.loads(json.dumps(base))
    later["captured_at_utc"] = "2026-07-23T10:31:00Z"
    later["weather_facts"]["observation_utc"] = "2026-07-23T10:30:00Z"
    later["weather_facts"]["current_temp_c"] = 20.5
    later["weather_facts"]["observed_max_c"] = 20.5
    with book.open("a") as stream:
        stream.write(json.dumps(later) + "\n")
    assert run(args)["new_decisions"] == 1
    last = json.loads((tmp_path / "journal.jsonl").read_text().splitlines()[-1])
    assert last["weather_snapshot"]["trend_30m_c"] == .5
    assert last["observation_delivery"]["within_target"] is True
    assert last["observation_delivery"]["status"] == "within_5m"


def test_running_observed_max_never_moves_backwards(tmp_path):
    book = tmp_path / "books.jsonl"
    book.touch()
    args = argparse.Namespace(
        books=[book], state=tmp_path / "state.json",
        journal=tmp_path / "journal.jsonl", report=tmp_path / "report.json",
        initialize_at_eof=True, max_source_age_minutes=20,
    )
    run(args)
    args.initialize_at_eof = False
    for minute, current, reported_max in ((0, 34, 34), (30, 33, 32)):
        row = {
            "side": "YES", "icao": "VHHH", "city": "Hong Kong",
            "local_date": "2026-07-25",
            "captured_at_utc": f"2026-07-25T04:{minute:02d}:30Z",
            "weather_facts": {
                "date_aligned": True,
                "observation_utc": f"2026-07-25T04:{minute:02d}:00Z",
                "current_temp_c": current, "observed_max_c": reported_max,
                "remaining_gain_c": .3, "cloud_cover_category": "FEW",
                "wind_speed_knots": 5, "dewpoint_c": 24,
                "precip_now_mm_h": 0, "observation_age_minutes": 1,
            },
        }
        with book.open("a") as stream:
            stream.write(json.dumps(row) + "\n")
        run(args)
    last = json.loads((tmp_path / "journal.jsonl").read_text().splitlines()[-1])
    assert last["weather_snapshot"]["observed_max_c"] == 34


def test_health_explains_input_that_produces_no_decisions(tmp_path):
    book = tmp_path / "books.jsonl"
    book.write_text(json.dumps({
        "side": "NO", "icao": "UUWW", "local_date": "2026-07-25",
        "captured_at_utc": "2026-07-25T10:00:00Z",
        "weather_facts": {"date_aligned": True},
    }) + "\n")
    args = argparse.Namespace(
        books=[book], state=tmp_path / "state.json",
        journal=tmp_path / "journal.jsonl", report=tmp_path / "report.json",
        initialize_at_eof=False, max_source_age_minutes=20,
    )
    report = run(args)
    assert report["new_decisions"] == 0
    assert report["health"]["status"] == "warning"
    assert report["health"]["reason"] == "input_advancing_without_eligible_rows"
    assert report["health"]["counts"]["ineligible_rows"] == 1


def test_panama_airports_keep_separate_observation_histories(tmp_path):
    book = tmp_path / "books.jsonl"
    rows = []
    for icao, temperature in (("MPTO", 32), ("MPMG", 31)):
        rows.append({
            "side": "YES", "icao": icao, "city": "Panama City",
            "local_date": "2026-07-25",
            "captured_at_utc": "2026-07-25T18:01:00Z",
            "weather_facts": {
                "date_aligned": True,
                "observation_utc": "2026-07-25T18:00:00Z",
                "current_temp_c": temperature,
                "observed_max_c": temperature,
                "remaining_gain_c": .8,
                "temperature_trend_30m_c": .4,
                "cloud_cover_category": "FEW",
                "wind_speed_knots": 5,
                "dewpoint_c": 24,
                "precip_now_mm_h": 0,
                "observation_age_minutes": 1,
            },
        })
    book.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )
    args = argparse.Namespace(
        books=[book], state=tmp_path / "state.json",
        journal=tmp_path / "journal.jsonl", report=tmp_path / "report.json",
        initialize_at_eof=False, max_source_age_minutes=20,
    )
    report = run(args)
    state = json.loads((tmp_path / "state.json").read_text())
    assert report["new_decisions"] == 2
    assert state["observation_history"]["MPTO|2026-07-25"]["observed_max_c"] == 32
    assert state["observation_history"]["MPMG|2026-07-25"]["observed_max_c"] == 31


def test_idle_cycle_preserves_cumulative_variable_coverage(tmp_path):
    book = tmp_path / "books.jsonl"
    book.write_text(json.dumps({
        "side": "YES", "icao": "UUWW", "city": "Moscow",
        "local_date": "2026-07-25",
        "captured_at_utc": "2026-07-25T10:01:00Z",
        "weather_facts": {
            "date_aligned": True,
            "observation_utc": "2026-07-25T10:00:00Z",
            "current_temp_c": 22, "observed_max_c": 22,
            "remaining_gain_c": .8, "temperature_trend_30m_c": .4,
            "cloud_cover_category": "FEW", "wind_speed_knots": 5,
            "dewpoint_c": 10, "precip_now_mm_h": 0,
            "observation_age_minutes": 1,
        },
    }) + "\n")
    args = argparse.Namespace(
        books=[book], state=tmp_path / "state.json",
        journal=tmp_path / "journal.jsonl", report=tmp_path / "report.json",
        initialize_at_eof=False, max_source_age_minutes=20,
    )
    first = run(args)
    second = run(args)
    assert first["new_decisions"] == 1
    assert second["new_decisions"] == 0
    assert second["variable_coverage"] == first["variable_coverage"]
    assert second["variable_coverage"]["temperature_trajectory"] == 1
    assert second["variable_coverage_meta"] == {
        "scope": "cumulative",
        "known_decisions": 1,
        "historical_unknown_decisions": 0,
        "historical_coverage_complete": True,
    }


def test_old_state_marks_historical_variable_coverage_unknown(tmp_path):
    book = tmp_path / "books.jsonl"
    book.touch()
    state = tmp_path / "state.json"
    state.write_text(json.dumps({
        "schema_version": "aviation_weather_shadow_v1",
        "cursors": {}, "seen": [],
        "verdict_counts": {"HEATING_LIMITED": 2144},
        "observation_history": {},
    }))
    args = argparse.Namespace(
        books=[book], state=state, journal=tmp_path / "journal.jsonl",
        report=tmp_path / "report.json", initialize_at_eof=False,
        max_source_age_minutes=20,
    )
    report = run(args)
    assert report["variable_coverage_meta"]["known_decisions"] == 0
    assert report["variable_coverage_meta"][
        "historical_unknown_decisions"
    ] == 2144
    assert report["variable_coverage_meta"][
        "historical_coverage_complete"
    ] is False
    assert all(value == 0 for value in report["variable_coverage"].values())


def test_enrichment_never_crosses_book_cutoff():
    row = {
        "captured_at_utc": "2026-07-24T10:00:00+00:00",
        "model_features": {},
    }
    future = {
        "source_cutoff_utc": "2026-07-24T10:01:00+00:00",
        "fields": {"shortwave_wm2": 700},
    }
    past = {
        "source_cutoff_utc": "2026-07-24T09:59:00+00:00",
        "fields": {"shortwave_wm2": 650},
    }
    assert "aviation_weather" not in merge_cutoff_safe_enrichment(row, future)["model_features"]
    assert merge_cutoff_safe_enrichment(row, past)["model_features"]["aviation_weather"]["shortwave_wm2"] == 650


def test_satellite_cloud_observation_is_cutoff_safe_and_does_not_replace_truth():
    row = {
        "captured_at_utc": "2026-07-27T04:05:00+00:00",
        "weather_facts": {
            "cloud_cover_category": "BKN",
            "current_temp_c": 31,
        },
        "model_features": {"aviation_weather": {"shortwave_wm2": 500}},
    }
    cloud = {
        "observed_at_utc": "2026-07-27T04:00:00+00:00",
        "bright_cloud_proxy_pct": 28,
        "cloud_proxy_change_20m_pct": -27,
        "cloud_change_signal": "RAPID_CLEARING",
        "solar_elevation_deg": 72,
        "source": "JMA Himawari-9 Band 3 regional image",
        "source_url": "https://example.invalid/observation.jpg",
        "measurement_channel": "visible",
        "calibration_status": "temporal_proxy_not_absolute_cloud_fraction",
    }
    merged = merge_cutoff_safe_cloud_observation(row, cloud)
    physics = merged["model_features"]["aviation_weather"]
    assert physics["satellite_age_minutes"] == 5
    assert physics["satellite_cloud_change_signal"] == "RAPID_CLEARING"
    assert physics["satellite_source"] == "JMA Himawari-9 Band 3 regional image"
    assert physics["satellite_measurement_channel"] == "visible"
    snapshot = AviationWeatherSnapshot.from_mapping(merged)
    assert snapshot.satellite_source == "JMA Himawari-9 Band 3 regional image"
    assert snapshot.satellite_calibration_status.startswith("temporal_proxy")
    assert merged["weather_facts"]["cloud_cover_category"] == "BKN"
    assert merge_cutoff_safe_cloud_observation(
        row,
        {**cloud, "observed_at_utc": "2026-07-27T04:06:00+00:00"},
    ) == row


def test_observation_delivery_records_five_minute_target_honestly():
    snapshot = AviationWeatherSnapshot(
        city="Guangzhou", icao="ZGGG", local_date="2026-07-27",
        observed_at_utc="2026-07-27T05:00:00+00:00",
        source_cutoff_utc="2026-07-27T05:04:30+00:00",
    )
    delivery = observation_delivery(snapshot)
    assert delivery["within_target"] is True
    assert delivery["observation_to_source_cutoff_minutes"] == 4.5
    assert delivery["measurement"] == (
        "observation_time_to_book_source_cutoff"
    )
