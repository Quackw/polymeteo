import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from deploy.bin.pull_compute_worker_outputs import safe_relative
from work.capture_noaa_wrh_timeseries import (
    build_snapshot as build_wrh_snapshot,
    javascript_round,
    local_day_window,
)
from work.capture_us_official_sources import build_snapshot as build_us_snapshot
from work.capture_weather_source_provenance_shadow import (
    build_snapshot as build_provenance_snapshot,
)


def test_compute_sync_rejects_unlisted_and_traversal_paths() -> None:
    assert safe_relative("outputs/us_hrrr_shadow_snapshot.json") == (
        "outputs/us_hrrr_shadow_snapshot.json"
    )
    with pytest.raises(ValueError):
        safe_relative("../orders.json")
    with pytest.raises(ValueError):
        safe_relative("outputs/unregistered.json")


def test_wrh_local_day_and_rounding_are_station_day_specific() -> None:
    start, end, local_date = local_day_window(
        "Europe/Moscow",
        datetime(2026, 8, 7, 1, 45, tzinfo=timezone.utc),
    )

    assert (start, end, local_date) == (
        "202608062100",
        "202608070145",
        "2026-08-07",
    )
    assert javascript_round(28.5) == 29
    assert javascript_round(-1.5) == -1


def test_wrh_unavailable_source_cannot_claim_settlement_permission() -> None:
    snapshot = build_wrh_snapshot(
        "UUWW",
        "2026-08-07T01:45:00+00:00",
        None,
        "HTTPError: 403",
    )

    assert snapshot["status"] == "unavailable"
    assert snapshot["settlement_permission"] is False
    assert snapshot["substitution_allowed"] is False
    assert snapshot["shadow_only"] is True


def test_us_running_max_is_monotonic_only_within_same_local_day() -> None:
    raw = {
        "KATL": {
            "awc": {
                "source": "aviationweather_metar",
                "observation_utc": "2026-08-07T15:55:00+00:00",
                "temp_c": 34.0,
            },
            "nws": {
                "source": "nws_madis_latest",
                "observation_utc": "2026-08-07T15:54:00+00:00",
                "temp_c": 34.1,
            },
            "synoptic": None,
        }
    }
    state = {
        "stations": {
            "KATL": {
                "local_date": "2026-08-07",
                "day_max_c": 35.0,
            }
        }
    }

    rows, updated = build_us_snapshot(
        raw,
        "2026-08-07T16:00:00+00:00",
        state,
    )

    assert rows[0]["local_date"] == "2026-08-07"
    assert rows[0]["day_max_c"] == 35.0
    assert rows[0]["verification_ready"] is True
    assert rows[0]["synoptic_decision_influence"] is False
    assert updated["stations"]["KATL"]["day_max_c"] == 35.0

    next_rows, _ = build_us_snapshot(
        {
            "KATL": {
                "awc": {
                    "source": "aviationweather_metar",
                    "observation_utc": "2026-08-08T04:05:00+00:00",
                    "temp_c": 30.0,
                },
                "nws": None,
                "synoptic": None,
            }
        },
        "2026-08-08T04:10:00+00:00",
        updated,
    )
    assert next_rows[0]["local_date"] == "2026-08-08"
    assert next_rows[0]["day_max_c"] == 30.0


def test_us_running_max_retains_the_exact_observation_identity_and_receipt_clock() -> None:
    first_raw = {
        "KSEA": {
            "awc": {
                "source": "aviationweather_metar",
                "observation_utc": "2026-08-28T17:53:00+00:00",
                "temp_c": 17.2,
            },
            "nws": None,
            "synoptic": None,
        }
    }
    first_rows, first_state = build_us_snapshot(
        first_raw, "2026-08-28T17:56:55+00:00", {}
    )
    first_id = first_rows[0]["day_max_source_observation_id"]
    assert first_rows[0]["day_max_c"] == 17.2
    assert first_rows[0]["day_max_source"] == "aviationweather_metar"
    assert first_rows[0]["day_max_observation_utc"] == "2026-08-28T17:53:00+00:00"
    assert first_rows[0]["day_max_first_seen_at_utc"] == "2026-08-28T17:56:55+00:00"
    assert first_rows[0]["day_max_first_seen_status"] == "PROVEN"
    assert first_id

    advanced_raw = {
        "KSEA": {
            "awc": first_raw["KSEA"]["awc"],
            "nws": {
                "source": "nws_madis_latest",
                "observation_utc": "2026-08-28T18:20:00+00:00",
                "temp_c": 18.0,
            },
            "synoptic": None,
        }
    }
    advanced_rows, advanced_state = build_us_snapshot(
        advanced_raw, "2026-08-28T18:22:56+00:00", first_state
    )
    advanced = advanced_rows[0]
    advanced_id = advanced["day_max_source_observation_id"]
    assert advanced["day_max_c"] == 18.0
    assert advanced["day_max_source"] == "nws_madis_latest"
    assert advanced["day_max_observation_utc"] == "2026-08-28T18:20:00+00:00"
    assert advanced["day_max_first_seen_at_utc"] == "2026-08-28T18:22:56+00:00"
    assert advanced_id and advanced_id != first_id

    cooler_raw = {
        "KSEA": {
            "awc": {
                "source": "aviationweather_metar",
                "observation_utc": "2026-08-28T18:53:00+00:00",
                "temp_c": 17.0,
            },
            "nws": None,
            "synoptic": None,
        }
    }
    cooler_rows, _ = build_us_snapshot(
        cooler_raw, "2026-08-28T18:56:00+00:00", advanced_state
    )
    cooler = cooler_rows[0]
    assert cooler["day_max_c"] == 18.0
    assert cooler["day_max_source_observation_id"] == advanced_id
    assert cooler["day_max_observation_utc"] == "2026-08-28T18:20:00+00:00"
    assert cooler["day_max_first_seen_at_utc"] == "2026-08-28T18:22:56+00:00"


def test_source_provenance_is_observation_only(tmp_path: Path) -> None:
    wu = tmp_path / "wu.json"
    pult = tmp_path / "pult.json"
    wu.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-08-07T10:00:00+00:00",
                "rows": [
                    {
                        "station": "HKO",
                        "date": "2026-08-07",
                        "wu_max": 32,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    pult.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-08-07T10:00:00+00:00",
                "rows": [
                    {
                        "station": "HKO",
                        "date": "2026-08-07",
                        "observed_max_c": 32.1,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    snapshot = build_provenance_snapshot(wu, pult)

    assert snapshot["decision_influence"] is False
    assert "never consumed" in snapshot["policy"]
    assert snapshot["rows"][0]["station"] == "HKO"
    assert snapshot["rows"][0]["live_max_c"] == 32.1
