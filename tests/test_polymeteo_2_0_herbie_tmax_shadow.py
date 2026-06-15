from datetime import datetime, timezone

from scripts.polymeteo_2_0_herbie_tmax_shadow import (
    choose_cycle,
    get_model_spec,
    missing_herbie_runtime,
    parse_model_ids,
    summarize_ensemble_tmax,
    summarize_tmax_by_city,
)


def test_get_model_spec_finds_gefs_control():
    spec = get_model_spec("gefs_c00_atmos25")

    assert spec.model == "gefs"
    assert spec.member == "c00"


def test_get_model_spec_finds_gefs_perturbed_member():
    spec = get_model_spec("gefs_p03_atmos25")

    assert spec.model == "gefs"
    assert spec.member == "p03"


def test_parse_model_ids_defaults_to_gefs_slice():
    model_ids = parse_model_ids("")

    assert model_ids[0] == "gefs_c00_atmos25"
    assert "gefs_p05_atmos25" in model_ids


def test_choose_cycle_uses_first_candidate_cycle():
    now = datetime(2026, 5, 8, 12, 10, tzinfo=timezone.utc)
    cycle = choose_cycle(now, lookback=3, delay_hours=6)

    assert cycle.isoformat() == "2026-05-08T06:00:00+00:00"


def test_summarize_tmax_by_city_selects_highest_temperature():
    summaries = summarize_tmax_by_city(
        [
            {
                "icao": "EGLC",
                "city": "London",
                "download_status": "ok",
                "temperature_c": 17.2,
                "valid_utc": "2026-05-08T09:00:00+00:00",
                "valid_local_date": "2026-05-08",
                "fxx": 3,
                "model_id": "gefs_c00_atmos25",
                "model": "gefs",
                "product": "atmos.25",
                "member": "c00",
                "cycle_utc": "2026-05-08T06:00:00+00:00",
                "generated_at_utc": "2026-05-08T12:00:00+00:00",
            },
            {
                "icao": "EGLC",
                "city": "London",
                "download_status": "ok",
                "temperature_c": 18.4,
                "valid_utc": "2026-05-08T12:00:00+00:00",
                "valid_local_date": "2026-05-08",
                "valid_local_time": "13:00",
                "fxx": 6,
                "model_id": "gefs_c00_atmos25",
                "model": "gefs",
                "product": "atmos.25",
                "member": "c00",
                "cycle_utc": "2026-05-08T06:00:00+00:00",
                "generated_at_utc": "2026-05-08T12:00:00+00:00",
            },
            {
                "icao": "EGLC",
                "city": "London",
                "download_status": "error",
                "temperature_c": 25.0,
            },
        ]
    )

    assert len(summaries) == 1
    assert summaries[0]["tmax_c"] == 18.4
    assert summaries[0]["tmax_fxx"] == 6
    assert summaries[0]["lead_count"] == 2


def test_summarize_tmax_by_city_keeps_members_separate():
    summaries = summarize_tmax_by_city(
        [
            {
                "icao": "EGLC",
                "city": "London",
                "download_status": "ok",
                "temperature_c": 18.1,
                "valid_utc": "2026-05-08T12:00:00+00:00",
                "valid_local_date": "2026-05-08",
                "valid_local_time": "13:00",
                "fxx": 6,
                "model_id": "gefs_c00_atmos25",
                "model": "gefs",
                "product": "atmos.25",
                "member": "c00",
                "cycle_utc": "2026-05-08T06:00:00+00:00",
                "generated_at_utc": "2026-05-08T12:00:00+00:00",
            },
            {
                "icao": "EGLC",
                "city": "London",
                "download_status": "ok",
                "temperature_c": 18.8,
                "valid_utc": "2026-05-08T12:00:00+00:00",
                "valid_local_date": "2026-05-08",
                "valid_local_time": "13:00",
                "fxx": 6,
                "model_id": "gefs_p01_atmos25",
                "model": "gefs",
                "product": "atmos.25",
                "member": "p01",
                "cycle_utc": "2026-05-08T06:00:00+00:00",
                "generated_at_utc": "2026-05-08T12:00:00+00:00",
            },
        ]
    )

    assert len(summaries) == 2
    assert {row["member"] for row in summaries} == {"c00", "p01"}


def test_summarize_ensemble_tmax_builds_bucket_votes():
    summaries = summarize_ensemble_tmax(
        [
            {
                "icao": "EGLC",
                "city": "London",
                "tz": "Europe/London",
                "local_date": "2026-05-08",
                "member": "c00",
                "cycle_utc": "2026-05-08T06:00:00+00:00",
                "generated_at_utc": "2026-05-08T12:00:00+00:00",
                "tmax_c": 17.8,
            },
            {
                "icao": "EGLC",
                "city": "London",
                "tz": "Europe/London",
                "local_date": "2026-05-08",
                "member": "p01",
                "cycle_utc": "2026-05-08T06:00:00+00:00",
                "generated_at_utc": "2026-05-08T12:00:00+00:00",
                "tmax_c": 18.2,
            },
            {
                "icao": "EGLC",
                "city": "London",
                "tz": "Europe/London",
                "local_date": "2026-05-08",
                "member": "p02",
                "cycle_utc": "2026-05-08T06:00:00+00:00",
                "generated_at_utc": "2026-05-08T12:00:00+00:00",
                "tmax_c": 18.6,
            },
        ]
    )

    assert len(summaries) == 1
    assert summaries[0]["member_count"] == 3
    assert summaries[0]["tmax_p50_c"] == 18.2
    assert summaries[0]["bucket_probabilities"] == {"18": 0.667, "19": 0.333}


def test_missing_herbie_runtime_detects_all_import_failures():
    payload = {
        "attempts": [
            {
                "status": "metadata_error",
                "error": "ModuleNotFoundError: No module named 'herbie'",
            },
            {
                "status": "metadata_error",
                "error": "ModuleNotFoundError: No module named 'herbie'",
            },
        ]
    }

    assert missing_herbie_runtime(payload) is True


def test_missing_herbie_runtime_ignores_regular_metadata_failures():
    payload = {
        "attempts": [
            {
                "status": "metadata_error",
                "error": "FileNotFoundError: inventory unavailable",
            }
        ]
    }

    assert missing_herbie_runtime(payload) is False


def test_missing_herbie_runtime_requires_all_attempts_to_be_import_failures():
    payload = {
        "attempts": [
            {
                "status": "metadata_error",
                "error": "ModuleNotFoundError: No module named 'herbie'",
            },
            {
                "status": "metadata_ok",
                "error": "",
            },
        ]
    }

    assert missing_herbie_runtime(payload) is False
