from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from scripts.polymeteo_2_0_herbie_historical_backfill import (
    choose_attempt_batches,
    choose_batches,
    covered_attempts,
    covered_city_dates,
    cycle_for_date,
    cycle_is_available,
    hosts_for_model_ids,
    metadata_blocker_from_attempts,
    network_preflight,
    parse_model_id_groups,
    record_no_data_city_dates,
    unavailable_attempts_from_state,
    unavailable_city_dates_from_state,
)


def test_choose_batches_skips_covered_city_dates():
    covered = {("EGLC", "2026-05-08"), ("EHAM", "2026-05-08")}
    batches = choose_batches(
        dates=["2026-05-08", "2026-05-09"],
        city_codes=["EGLC", "EHAM", "ZSPD"],
        covered=covered,
        max_batches=2,
    )
    assert batches == [
        ("2026-05-08", ["ZSPD"]),
        ("2026-05-09", ["EGLC", "EHAM", "ZSPD"]),
    ]


def test_covered_city_dates_reads_ensemble_rows(tmp_path: Path):
    path = tmp_path / "herbie.jsonl"
    rows = [
        {"phase": "lead_sweep", "icao": "EGLC", "local_date": "2026-05-08"},
        {"phase": "ensemble_tmax_summary", "icao": "EGLC", "local_date": "2026-05-08"},
        {"phase": "ensemble_tmax_summary", "icao": "ZSPD", "local_date": "2026-05-09"},
    ]
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    assert covered_city_dates(path) == {("EGLC", "2026-05-08"), ("ZSPD", "2026-05-09")}


def test_covered_attempts_distinguishes_cycle_and_model_group(tmp_path: Path):
    path = tmp_path / "herbie.jsonl"
    rows = [
        {
            "phase": "ensemble_tmax_summary",
            "icao": "EGLC",
            "local_date": "2026-05-08",
            "cycle_utc": "2026-05-08T00:00:00+00:00",
            "model_id": "ensemble:gefs_c00_atmos25,gefs_p01_atmos25",
        },
        {
            "phase": "ensemble_tmax_summary",
            "icao": "EGLC",
            "local_date": "2026-05-08",
            "cycle_utc": "2026-05-08T06:00:00+00:00",
            "model_id": "gfs_pgrb2_0p25",
        },
    ]
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    assert covered_attempts(path) == {
        ("EGLC", "2026-05-08", 0, "gefs_c00_atmos25,gefs_p01_atmos25"),
        ("EGLC", "2026-05-08", 6, "gfs_pgrb2_0p25"),
    }


def test_cycle_for_date_uses_requested_utc_hour():
    cycle = cycle_for_date("2026-05-08", 6)
    assert cycle.isoformat() == "2026-05-08T06:00:00+00:00"


def test_cycle_is_available_skips_future_and_too_fresh_cycles():
    now = datetime(2026, 5, 10, 11, 30, tzinfo=timezone.utc)
    assert cycle_is_available("2026-05-10", 6, now_utc=now, min_age_hours=1.0) is True
    assert cycle_is_available("2026-05-10", 11, now_utc=now, min_age_hours=1.0) is False
    assert cycle_is_available("2026-05-10", 12, now_utc=now, min_age_hours=0.0) is False


def test_choose_batches_skips_known_no_data_city_dates():
    batches = choose_batches(
        dates=["2026-05-06", "2026-05-05"],
        city_codes=["EGLC", "EHAM"],
        covered=set(),
        unavailable={("EGLC", "2026-05-06"), ("EHAM", "2026-05-06")},
        max_batches=2,
    )
    assert batches == [("2026-05-05", ["EGLC", "EHAM"])]


def test_record_no_data_city_dates_filters_by_cycle_hour():
    state = {}
    record_no_data_city_dates(
        state,
        date="2026-05-06",
        cities=["eglc", "EHAM"],
        cycle_hour=0,
        model_ids=["gefs_c00_atmos25"],
        generated_at_utc="2026-05-08T23:40:00+00:00",
    )
    assert unavailable_city_dates_from_state(state, cycle_hour=0) == {("EGLC", "2026-05-06"), ("EHAM", "2026-05-06")}
    assert unavailable_city_dates_from_state(state, cycle_hour=6) == set()
    assert unavailable_attempts_from_state(state) == {
        ("EGLC", "2026-05-06", 0, "gefs_c00_atmos25"),
        ("EHAM", "2026-05-06", 0, "gefs_c00_atmos25"),
    }


def test_legacy_no_data_without_reason_is_ignored():
    state = {
        "no_data_city_dates": [
            {
                "icao": "EGLC",
                "local_date": "2026-05-06",
                "cycle_hour": 0,
                "model_group_key": "gefs_c00_atmos25",
            }
        ]
    }
    assert unavailable_attempts_from_state(state) == set()


def test_choose_attempt_batches_falls_forward_across_cycles_and_models():
    unavailable = {
        ("EGLC", "2026-05-06", 0, "gefs_c00_atmos25"),
        ("EHAM", "2026-05-06", 0, "gefs_c00_atmos25"),
    }
    batches = choose_attempt_batches(
        dates=["2026-05-06"],
        city_codes=["EGLC", "EHAM"],
        covered=set(),
        unavailable_attempts=unavailable,
        cycle_hours=[0, 6],
        model_id_groups=[["gefs_c00_atmos25"], ["gfs_pgrb2_0p25"]],
        max_batches=2,
    )
    assert batches == [
        {
            "date": "2026-05-06",
            "cities": ["EGLC", "EHAM"],
            "cycle_hour": 0,
            "model_ids": ["gfs_pgrb2_0p25"],
            "model_group_key": "gfs_pgrb2_0p25",
        },
        {
            "date": "2026-05-06",
            "cities": ["EGLC", "EHAM"],
            "cycle_hour": 6,
            "model_ids": ["gefs_c00_atmos25"],
            "model_group_key": "gefs_c00_atmos25",
        },
    ]


def test_choose_attempt_batches_uses_attempt_coverage_when_available():
    batches = choose_attempt_batches(
        dates=["2026-05-06"],
        city_codes=["EGLC", "EHAM"],
        covered={("EGLC", "2026-05-06"), ("EHAM", "2026-05-06")},
        covered_attempt_keys={
            ("EGLC", "2026-05-06", 0, "gefs_c00_atmos25"),
            ("EHAM", "2026-05-06", 0, "gefs_c00_atmos25"),
        },
        unavailable_attempts=set(),
        cycle_hours=[0, 6],
        model_id_groups=[["gefs_c00_atmos25"]],
        max_batches=2,
    )
    assert batches == [
        {
            "date": "2026-05-06",
            "cities": ["EGLC", "EHAM"],
            "cycle_hour": 6,
            "model_ids": ["gefs_c00_atmos25"],
            "model_group_key": "gefs_c00_atmos25",
        }
    ]


def test_choose_attempt_batches_skips_future_cycles():
    batches = choose_attempt_batches(
        dates=["2026-05-10"],
        city_codes=["EGLC"],
        covered=set(),
        covered_attempt_keys=set(),
        unavailable_attempts=set(),
        cycle_hours=[6, 12],
        model_id_groups=[["gfs_pgrb2_0p25"]],
        max_batches=2,
        now_utc=datetime(2026, 5, 10, 11, 30, tzinfo=timezone.utc),
        min_cycle_age_hours=1.0,
    )
    assert batches == [
        {
            "date": "2026-05-10",
            "cities": ["EGLC"],
            "cycle_hour": 6,
            "model_ids": ["gfs_pgrb2_0p25"],
            "model_group_key": "gfs_pgrb2_0p25",
        }
    ]


def test_parse_model_id_groups_uses_semicolon_groups():
    assert parse_model_id_groups("gefs_c00_atmos25,gfs_pgrb2_0p25;gfs_pgrb2_0p25") == [
        ["gefs_c00_atmos25", "gfs_pgrb2_0p25"],
        ["gfs_pgrb2_0p25"],
    ]


def test_hosts_for_model_ids_maps_noaa_archives():
    assert hosts_for_model_ids(["gefs_c00_atmos25", "gfs_pgrb2_0p25", "unknown"]) == [
        "noaa-gefs-pds.s3.amazonaws.com",
        "noaa-gfs-bdp-pds.s3.amazonaws.com",
    ]


def test_network_preflight_reports_dns_failure_without_throwing():
    def resolver(host: str, port: int) -> object:
        raise OSError(f"cannot resolve {host}:{port}")

    result = network_preflight(["example.invalid"], resolver=resolver)
    assert result["ok"] is False
    assert result["hosts"] == ["example.invalid"]
    assert "cannot resolve" in result["errors"][0]


def test_network_preflight_accepts_resolved_hosts():
    calls = []

    def resolver(host: str, port: int) -> object:
        calls.append((host, port))
        return []

    result = network_preflight(["b.example", "a.example", "a.example"], resolver=resolver)
    assert result == {"ok": True, "hosts": ["a.example", "b.example"], "errors": []}
    assert calls == [("a.example", 443), ("b.example", 443)]


def test_metadata_blocker_only_when_all_attempts_are_metadata_errors():
    assert metadata_blocker_from_attempts(
        [
            {"status": "metadata_error", "error": "ConnectionError: DNS"},
            {"status": "metadata_error", "error": "ConnectionError: DNS"},
        ]
    ) == "ConnectionError: DNS"
    assert metadata_blocker_from_attempts(
        [
            {"status": "metadata_error", "error": "ConnectionError: DNS"},
            {"status": "metadata_no_match", "error": ""},
        ]
    ) == ""
