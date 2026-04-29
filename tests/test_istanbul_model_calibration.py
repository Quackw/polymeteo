from __future__ import annotations

from pathlib import Path

from analysis.project_istanbul_model_calibration import (
    build_calibration_matrix,
    build_forecast_tmax_by_date,
    choose_model,
    default_forecast_window,
    grouped_metric_rows,
    run_istanbul_model_calibration,
)


def test_forecast_tmax_uses_istanbul_day_window() -> None:
    payload = {
        "hourly": {
            "time": [
                "2026-04-20T04:00",
                "2026-04-20T05:00",
                "2026-04-20T12:00",
                "2026-04-20T18:00",
                "2026-04-20T19:00",
            ],
            "temperature_2m_previous_day1_gfs_seamless": [30.0, 11.0, 18.0, 17.0, 40.0],
            "temperature_2m_previous_day1_ecmwf_ifs025": [29.0, 12.0, 19.0, 16.0, 41.0],
        }
    }

    by_date = build_forecast_tmax_by_date(payload)

    assert by_date["2026-04-20"]["gfs_tmax_forecast"] == 18.0
    assert by_date["2026-04-20"]["gfs_forecast_hour_count"] == 3
    assert by_date["2026-04-20"]["ecmwf_tmax_forecast"] == 19.0


def test_calibration_matrix_scores_forecast_minus_actual() -> None:
    actual = [
        {
            "date": "2026-04-20",
            "tmax_ltfm": "17.0",
            "hour_of_max_local": "15:00",
            "day_regime": "archive_only_unclassified",
            "low_coverage_flag": "False",
        }
    ]
    forecasts = {
        "2026-04-20": {
            "gfs_tmax_forecast": 18.0,
            "gfs_forecast_hour_count": 14,
            "ecmwf_tmax_forecast": 16.0,
            "ecmwf_forecast_hour_count": 14,
        }
    }

    rows = build_calibration_matrix(actual, forecasts)

    assert rows[0]["gfs_error_forecast_minus_actual"] == "1.00"
    assert rows[0]["ecmwf_error_forecast_minus_actual"] == "-1.00"
    assert rows[0]["season"] == "MAM"


def test_low_coverage_rows_are_excluded() -> None:
    rows = build_calibration_matrix(
        [{"date": "2026-04-20", "tmax_ltfm": "17.0", "low_coverage_flag": "True"}],
        {"2026-04-20": {"gfs_tmax_forecast": 18.0}},
    )

    assert rows == []


def test_decision_and_group_corrections() -> None:
    rows = [
        {
            "month": "04",
            "season": "MAM",
            "day_regime": "clean",
            "gfs_error_forecast_minus_actual": "1.0",
            "ecmwf_error_forecast_minus_actual": "0.2",
        },
        {
            "month": "04",
            "season": "MAM",
            "day_regime": "clean",
            "gfs_error_forecast_minus_actual": "1.0",
            "ecmwf_error_forecast_minus_actual": "0.2",
        },
        {
            "month": "04",
            "season": "MAM",
            "day_regime": "clean",
            "gfs_error_forecast_minus_actual": "1.0",
            "ecmwf_error_forecast_minus_actual": "0.2",
        },
        {
            "month": "04",
            "season": "MAM",
            "day_regime": "clean",
            "gfs_error_forecast_minus_actual": "1.0",
            "ecmwf_error_forecast_minus_actual": "0.2",
        },
        {
            "month": "04",
            "season": "MAM",
            "day_regime": "clean",
            "gfs_error_forecast_minus_actual": "1.0",
            "ecmwf_error_forecast_minus_actual": "0.2",
        },
    ]

    decision = choose_model(rows)
    corrections = grouped_metric_rows(rows)

    assert decision["decision"] == "ECMWF_PRIMARY_SHADOW"
    month_gfs = next(row for row in corrections if row["group"] == "month" and row["model"] == "gfs")
    assert month_gfs["correction_c"] == -1.0
    assert month_gfs["status"] == "usable"


def test_blocked_run_does_not_create_synthetic_calibration(tmp_path: Path) -> None:
    daily_path = tmp_path / "reports/analysis/istanbul_daily_max_series.csv"
    daily_path.parent.mkdir(parents=True)
    daily_path.write_text(
        "date,tmax_ltfm,hour_of_max_local,n_obs,coverage_pct,day_regime,low_coverage_flag\n"
        "2026-04-20,17.0,15:00,28,1.0,archive_only_unclassified,False\n",
        encoding="utf-8",
    )

    result = run_istanbul_model_calibration(repo_root=tmp_path, fetch_if_missing=False)

    assert result["status"] == "BLOCKED_FORECAST_SNAPSHOTS_MISSING"
    assert not (tmp_path / "reports/analysis/istanbul_model_calibration.csv").exists()
    summary = (tmp_path / "reports/analysis/istanbul_model_calibration_summary.md").read_text(encoding="utf-8")
    assert "No synthetic model calibration was created" in summary


def test_default_forecast_window_uses_latest_archive_date() -> None:
    rows = [
        {"date": "2026-04-20", "low_coverage_flag": "False"},
        {"date": "2026-04-26", "low_coverage_flag": "False"},
        {"date": "2026-04-27", "low_coverage_flag": "True"},
    ]

    start, end = default_forecast_window(rows, days=3)

    assert start == "2026-04-24"
    assert end == "2026-04-26"
