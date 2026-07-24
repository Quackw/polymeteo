import argparse
import json

from scripts.aviation_weather_shadow import merge_cutoff_safe_enrichment, run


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
