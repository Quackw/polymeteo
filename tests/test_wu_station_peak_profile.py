from __future__ import annotations

from datetime import datetime, timezone
import json
from zoneinfo import ZoneInfo

from work.build_wu_station_peak_profile import build_profile


def observation(station: str, hour_local: int, temperature: float) -> dict:
    valid = datetime(
        2026, 7, 20, hour_local, tzinfo=ZoneInfo("Asia/Shanghai")
    ).astimezone(timezone.utc)
    return {
        "obs_id": station,
        "key": station,
        "obs_name": station,
        "valid_time_gmt": int(valid.timestamp()),
        "temp": temperature,
    }


def write_day(path, station: str) -> None:
    rows = [observation(station, hour, 25 + min(hour, 14) / 10) for hour in range(24)]
    path.write_text(json.dumps({"observations": rows}))


def test_builder_excludes_mislabeled_nearby_station(tmp_path):
    wrong = tmp_path / "ZGSZ_2026-07-19.json"
    correct = tmp_path / "ZGSZ_2026-07-20.json"
    write_day(wrong, "45035")
    write_day(correct, "ZGSZ")

    result = build_profile(
        [wrong, correct],
        station="ZGSZ",
        city="Shenzhen",
        timezone_name="Asia/Shanghai",
        generated_at_utc="2026-08-06T00:00:00Z",
    )

    assert result["profile"]["sample_count"] == 1
    assert result["accepted_station_days"][0]["first_peak_local"] == "14:00"
    assert result["excluded_station_days"][0]["reason"] == "station_identity_mismatch"
    assert result["excluded_station_days"][0]["observed_identities"][0]["station"] == "45035"


def test_builder_excludes_midnight_maximum(tmp_path):
    day = tmp_path / "ZGSZ_2026-07-20.json"
    rows = [observation("ZGSZ", hour, 30 - hour / 10) for hour in range(24)]
    day.write_text(json.dumps({"observations": rows}))

    try:
        build_profile(
            [day], station="ZGSZ", city="Shenzhen",
            timezone_name="Asia/Shanghai",
            generated_at_utc="2026-08-06T00:00:00Z",
        )
    except ValueError as exc:
        assert "no accepted station days" in str(exc)
    else:
        raise AssertionError("midnight maximum must not create a daytime profile")
