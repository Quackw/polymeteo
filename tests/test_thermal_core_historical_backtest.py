from __future__ import annotations

from datetime import datetime, timezone

from scripts.polymeteo_2_0_warming_speed_research import Obs
from scripts.thermal_core_historical_backtest import build_backtest_rows


def obs(hour: float, temp: float, *, icao: str = "LEMD", date: str = "2026-05-20") -> Obs:
    whole = int(hour)
    minute = int(round((hour - whole) * 60))
    return Obs(
        icao=icao,
        city=icao,
        timestamp_utc=datetime(2026, 5, 20, whole, minute, tzinfo=timezone.utc),
        timestamp_local_raw=f"{date} {whole:02d}:{minute:02d}",
        local_date=date,
        local_hour=hour,
        temp_c=temp,
        wind_kt=None,
        cloud="",
        weather_raw="",
    )


def test_historical_backtest_detects_post_peak_upper_no_win() -> None:
    rows = [
        obs(8.0, 18.0),
        obs(9.0, 20.0),
        obs(10.0, 22.0),
        obs(11.0, 24.0),
        obs(12.0, 25.0),
        obs(13.0, 25.0),
        obs(14.0, 24.4),
        obs(15.0, 24.0),
        obs(16.0, 23.5),
    ]

    replay = build_backtest_rows(rows, start_date="2026-05-01")
    post_peak = [row for row in replay if row["thermal_core_label"] == "post_peak_upper_NO"]

    assert post_peak
    assert all(row["status"] == "win" for row in post_peak)


def test_historical_backtest_detects_fast_warm_breakout_exact_win() -> None:
    rows = [
        obs(8.0, 17.0),
        obs(9.0, 18.5),
        obs(9.5, 20.5),
        obs(10.0, 22.4),
        obs(11.0, 23.2),
        obs(12.0, 23.4),
        obs(13.0, 23.1),
        obs(14.0, 22.9),
        obs(15.0, 22.7),
    ]

    replay = build_backtest_rows(rows, start_date="2026-05-01")
    breakout = [row for row in replay if row["thermal_core_label"] == "fast_warm_breakout"]

    assert breakout
    assert breakout[0]["bucket_c"] == 23.0
    assert breakout[0]["status"] == "win"


def test_historical_backtest_marks_confirmed_bucket_lag_loss_on_late_breakout() -> None:
    rows = [
        obs(8.0, 18.0),
        obs(9.0, 20.0),
        obs(10.0, 21.0),
        obs(11.0, 21.1),
        obs(12.0, 21.0),
        obs(13.0, 21.2),
        obs(14.0, 21.1),
        obs(15.0, 22.7),
        obs(16.0, 23.0),
    ]

    replay = build_backtest_rows(rows, start_date="2026-05-01")
    lag = [
        row
        for row in replay
        if row["thermal_core_label"] == "confirmed_bucket_lag" and row["checkpoint_hour"] == 12.0
    ]

    assert lag
    assert lag[0]["bucket_c"] == 21.0
    assert lag[0]["status"] == "loss"
