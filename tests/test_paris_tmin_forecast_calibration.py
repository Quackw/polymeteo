from __future__ import annotations

from legacy.project_paris_tmin_forecast_calibration import (
    build_calibration_matrix,
    build_forecast_tmin_by_market_date,
    choose_model,
    grouped_metric_rows,
    metric_summary,
)


def test_previous_day1_forecast_uses_market_night_window() -> None:
    payload = {
        "hourly": {
            "time": [
                "2026-04-25T21:00",
                "2026-04-25T22:00",
                "2026-04-26T04:00",
                "2026-04-26T06:00",
                "2026-04-26T06:30",
            ],
            "temperature_2m_previous_day1_gfs_seamless": [1.0, 8.0, 6.0, 7.0, 5.0],
            "temperature_2m_previous_day1_ecmwf_ifs025": [1.0, 9.0, 7.0, 8.0, 4.0],
        }
    }

    by_date = build_forecast_tmin_by_market_date(payload)

    assert by_date["2026-04-26"]["gfs_tmin_forecast"] == 6.0
    assert by_date["2026-04-26"]["gfs_forecast_hour_count"] == 3
    assert by_date["2026-04-26"]["ecmwf_tmin_forecast"] == 7.0


def test_calibration_matrix_scores_model_errors() -> None:
    archive = [
        {"market_date": "2026-04-26", "tmin_c": "6.0", "tmin_bucket": "6", "night_type": "Clear Radiative Night"},
    ]
    forecast = {
        "2026-04-26": {
            "gfs_tmin_forecast": 7.0,
            "gfs_forecast_hour_count": 17,
            "gfs_tmin_time_utc": "2026-04-26T04:00Z",
            "ecmwf_tmin_forecast": 5.0,
            "ecmwf_forecast_hour_count": 17,
            "ecmwf_tmin_time_utc": "2026-04-26T04:00Z",
        }
    }

    rows = build_calibration_matrix(archive, forecast)

    assert rows[0]["gfs_error_forecast_minus_actual"] == "1.00"
    assert rows[0]["ecmwf_error_forecast_minus_actual"] == "-1.00"
    assert rows[0]["night_type"] == "Clear Radiative Night"


def test_metric_summary_and_model_choice() -> None:
    rows = [
        {"gfs_error_forecast_minus_actual": "1.0", "ecmwf_error_forecast_minus_actual": "0.2"},
        {"gfs_error_forecast_minus_actual": "-1.0", "ecmwf_error_forecast_minus_actual": "-0.2"},
    ]

    gfs = metric_summary(rows, "gfs")
    decision = choose_model(rows)

    assert gfs["mae"] == 1.0
    assert decision["decision"] == "ECMWF_PRIMARY_SHADOW"


def test_corrections_are_negative_forecast_bias() -> None:
    rows = [
        {"month": "04", "night_type": "Clear Radiative Night", "gfs_error_forecast_minus_actual": "1.0", "ecmwf_error_forecast_minus_actual": "-1.0"},
        {"month": "04", "night_type": "Clear Radiative Night", "gfs_error_forecast_minus_actual": "1.0", "ecmwf_error_forecast_minus_actual": "-1.0"},
        {"month": "04", "night_type": "Clear Radiative Night", "gfs_error_forecast_minus_actual": "1.0", "ecmwf_error_forecast_minus_actual": "-1.0"},
        {"month": "04", "night_type": "Clear Radiative Night", "gfs_error_forecast_minus_actual": "1.0", "ecmwf_error_forecast_minus_actual": "-1.0"},
        {"month": "04", "night_type": "Clear Radiative Night", "gfs_error_forecast_minus_actual": "1.0", "ecmwf_error_forecast_minus_actual": "-1.0"},
    ]

    corrections = grouped_metric_rows(rows)
    gfs_month = next(row for row in corrections if row["group"] == "month" and row["model"] == "gfs")
    ecmwf_month = next(row for row in corrections if row["group"] == "month" and row["model"] == "ecmwf")

    assert gfs_month["correction_c"] == -1.0
    assert ecmwf_month["correction_c"] == 1.0
    assert gfs_month["status"] == "usable"
