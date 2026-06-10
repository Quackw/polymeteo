from __future__ import annotations

from datetime import datetime, timezone

import legacy.project_paris_dual_readiness as paris_dual_impl
from legacy.paris_dual_readiness import calendar as paris_calendar
from legacy.paris_dual_readiness import hourly_archive as paris_hourly_archive
from legacy.paris_dual_readiness import io_format as paris_io
from legacy.paris_dual_readiness import model_metrics as paris_model_metrics
from legacy.paris_dual_readiness import paths as paris_paths
from legacy.paris_dual_readiness import readiness as paris_readiness
from legacy.paris_dual_readiness import tmax_model as paris_tmax_model
from legacy.paris_dual_readiness import tmax_settlement as paris_tmax_settlement
from legacy.paris_dual_readiness import tmin_model as paris_tmin_model
from legacy.project_paris_dual_readiness import (
    build_forecast_tmax_by_date,
    build_readiness_matrix,
    blackout_gaps,
    build_hourly_archive_rows,
    build_hourly_quality,
    build_tmin_archive_extended,
    build_tmin_monthly_stats,
    build_tmin_rcp_seasonal_stats,
    build_tmax_model_calibration,
    build_tmax_regime_stats,
    build_tmax_seasonal_stats,
    build_tmax_settlement_router,
    build_tmax_source_aligned_daily_series,
    build_tmax_source_aware_model_calibration,
    build_tmax_daily_series,
    build_tmax_settlement_verification,
    choose_best_model,
    classify_day_regime,
    cloud_oktas,
    dedupe_observations,
    error_metrics,
    fmt,
    infer_station_from_resolution,
    json_list,
    load_csv_rows,
    load_tmax_events,
    load_previous_runs_payload,
    market_buckets_from_markets,
    mean_present,
    metric_line,
    model_metrics,
    normalize_temp_market_label,
    present_floats,
    present_local_hours,
    in_day_window,
    round_half_up,
    season_for_month,
    sensor_freezes,
    settlement_verified_count,
    temp_jumps,
    temp_bucket_sort_key,
    tmax_bucket,
    tmax_resolution_source,
    tmin_model_metrics,
    top_counter,
    winning_bucket_from_markets,
    write_csv,
    write_text,
    yes_price_from_market,
)
from legacy.project_paris_tmin_market import AsosObservation


def test_tmax_bucket_uses_market_edges_and_half_up_rounding() -> None:
    buckets = ["≤15", "16", "17", "18", "19", "20", "≥21"]

    assert tmax_bucket(14.6, buckets) == "≤15"
    assert tmax_bucket(15.4, buckets) == "≤15"
    assert tmax_bucket(16.5, buckets) == "17"
    assert tmax_bucket(21.0, buckets) == "≥21"


def test_tmax_settlement_helpers_are_reexported_from_canonical_module(tmp_path) -> None:
    assert load_tmax_events is paris_tmax_settlement.load_tmax_events
    assert build_tmax_settlement_verification is paris_tmax_settlement.build_tmax_settlement_verification
    assert build_tmax_settlement_router is paris_tmax_settlement.build_tmax_settlement_router
    assert build_tmax_source_aligned_daily_series is paris_tmax_settlement.build_tmax_source_aligned_daily_series
    assert tmax_resolution_source is paris_tmax_settlement.tmax_resolution_source
    assert infer_station_from_resolution is paris_tmax_settlement.infer_station_from_resolution
    assert market_buckets_from_markets is paris_tmax_settlement.market_buckets_from_markets
    assert winning_bucket_from_markets is paris_tmax_settlement.winning_bucket_from_markets
    assert normalize_temp_market_label is paris_tmax_settlement.normalize_temp_market_label
    assert tmax_bucket is paris_tmax_settlement.tmax_bucket
    assert round_half_up is paris_tmax_settlement.round_half_up
    assert yes_price_from_market is paris_tmax_settlement.yes_price_from_market

    path = tmp_path / "highest-temperature-in-paris-on-2026-04-15.json"
    path.write_text('{"eventDate":"2026-04-15"}', encoding="utf-8")
    assert load_tmax_events(tmp_path) == [{"eventDate": "2026-04-15"}]
    assert normalize_temp_market_label("21°C or higher") == "≥21"
    assert infer_station_from_resolution("Charles de Gaulle Airport Station") == "LFPG"
    assert yes_price_from_market({"outcomes": '["Yes","No"]', "outcomePrices": '["0.99","0.01"]'}) == 0.99


def test_day_regime_detects_clean_capped_and_windy_days() -> None:
    assert (
        classify_day_regime(
            avg_cloud_cover_pct=10,
            avg_wind_mps=1.5,
            avg_humidity_pct=55,
            avg_dewpoint_deficit_c=7,
            hour_of_max_local=14,
            tmax=22,
            previous_tmax=18,
        )
        == "Clean Warming Day"
    )
    assert (
        classify_day_regime(
            avg_cloud_cover_pct=80,
            avg_wind_mps=2,
            avg_humidity_pct=70,
            avg_dewpoint_deficit_c=4,
            hour_of_max_local=14,
            tmax=18,
            previous_tmax=18,
        )
        == "Capped Day"
    )
    assert (
        classify_day_regime(
            avg_cloud_cover_pct=10,
            avg_wind_mps=7,
            avg_humidity_pct=50,
            avg_dewpoint_deficit_c=8,
            hour_of_max_local=14,
            tmax=20,
            previous_tmax=18,
        )
        == "Windy Mixed Day"
    )


def test_daily_tmax_series_keeps_lfpb_primary_and_lfpg_support() -> None:
    lfpb = [_obs("LFPB", "2026-04-20 06:00", 12), _obs("LFPB", "2026-04-20 12:00", 18)]
    lfpg = [_obs("LFPG", "2026-04-20 06:00", 13), _obs("LFPG", "2026-04-20 12:00", 19)]

    rows = build_tmax_daily_series(lfpb, lfpg)

    assert rows[0]["tmax_lfpb"] == "18.00"
    assert rows[0]["tmax_lfpg"] == "19.00"
    assert rows[0]["lfpg_lfpb_delta"] == "1.00"
    assert rows[0]["low_coverage_flag"] == "true"


def test_hourly_archive_helpers_are_reexported_from_canonical_module() -> None:
    assert paris_dual_impl._load_station_observations is paris_hourly_archive._load_station_observations
    assert dedupe_observations is paris_hourly_archive.dedupe_observations
    assert build_hourly_archive_rows is paris_hourly_archive.build_hourly_archive_rows
    assert build_hourly_quality is paris_hourly_archive.build_hourly_quality
    assert blackout_gaps is paris_hourly_archive.blackout_gaps
    assert sensor_freezes is paris_hourly_archive.sensor_freezes
    assert temp_jumps is paris_hourly_archive.temp_jumps
    assert paris_dual_impl.monthly_coverage is paris_hourly_archive.monthly_coverage
    assert paris_dual_impl.seasonal_coverage is paris_hourly_archive.seasonal_coverage
    assert cloud_oktas is paris_hourly_archive.cloud_oktas

    rows = [
        _obs("LFPB", "2026-04-20 00:00", 10),
        _obs("LFPB", "2026-04-20 00:00", 11),
        _obs("LFPB", "2026-04-20 05:00", 20),
    ]
    deduped = dedupe_observations(rows)
    assert len(deduped) == 2
    archive_rows = build_hourly_archive_rows(rows)
    assert archive_rows[1]["duplicate_conflict"] == "yes"
    assert archive_rows[0]["cloud_oktas"] == "0"

    quality = build_hourly_quality([rows[0], rows[2]])
    assert quality["blackout_count"] == 1
    assert quality["monthly_coverage"][0]["month"] == "2026-04"
    assert cloud_oktas("BKN") == "5-7"


def test_tmax_settlement_verification_follows_event_note_station_switch() -> None:
    tmax_rows = [
        {"date": "2026-04-15", "tmax_lfpb": "19.00", "tmax_lfpg": "22.00"},
        {"date": "2026-04-19", "tmax_lfpb": "18.00", "tmax_lfpg": "17.00"},
    ]
    events = [
        _event("2026-04-15", "LFPG", "22"),
        _event("2026-04-19", "LFPB", "18"),
    ]

    rows = build_tmax_settlement_verification(tmax_rows, events)

    assert rows[0]["settlement_station_from_notes"] == "LFPG"
    assert rows[0]["match_lfpb"] == "no"
    assert rows[0]["match_lfpg"] == "yes"
    assert rows[0]["match_settlement_source"] == "yes"
    assert rows[1]["settlement_station_from_notes"] == "LFPB"
    assert rows[1]["match_lfpb"] == "yes"
    assert rows[1]["match_settlement_source"] == "yes"


def test_tmax_settlement_router_selects_actual_and_support_fields() -> None:
    rows = build_tmax_settlement_router([_event("2026-04-15", "LFPG", "22"), _event("2026-04-19", "LFPB", "18")])

    assert rows[0]["settlement_station"] == "LFPG"
    assert rows[0]["actual_source_field"] == "tmax_lfpg"
    assert rows[0]["support_source_field"] == "tmax_lfpb"
    assert rows[1]["settlement_station"] == "LFPB"
    assert rows[1]["actual_source_field"] == "tmax_lfpb"
    assert rows[1]["support_source_field"] == "tmax_lfpg"


def test_source_aligned_tmax_series_uses_router_station() -> None:
    tmax_rows = [
        {"date": "2026-04-15", "tmax_lfpb": "19.00", "tmax_lfpg": "22.00", "low_coverage_flag": "false"},
        {"date": "2026-04-19", "tmax_lfpb": "18.00", "tmax_lfpg": "17.00", "low_coverage_flag": "false"},
    ]
    router = build_tmax_settlement_router([_event("2026-04-15", "LFPG", "22"), _event("2026-04-19", "LFPB", "18")])

    rows = build_tmax_source_aligned_daily_series(tmax_rows, router)

    assert rows[0]["settlement_station"] == "LFPG"
    assert rows[0]["source_aligned_tmax"] == "22.00"
    assert rows[0]["support_tmax"] == "19.00"
    assert rows[0]["source_aligned_bucket"] == "22"
    assert rows[1]["settlement_station"] == "LFPB"
    assert rows[1]["source_aligned_tmax"] == "18.00"
    assert rows[1]["support_tmax"] == "17.00"
    assert rows[1]["source_aligned_bucket"] == "18"


def test_source_aware_model_calibration_scores_against_routed_actual() -> None:
    source_rows = [
        {
            "date": "2026-04-15",
            "settlement_station": "LFPG",
            "source_aligned_tmax": "22.00",
            "support_tmax": "19.00",
            "source_aligned_bucket": "22",
            "source_aligned_status": "ready",
            "market_event_closed": "True",
        }
    ]
    payload = {
        "hourly": {
            "time": ["2026-04-15T06:00", "2026-04-15T12:00"],
            "temperature_2m_previous_day1_gfs_seamless": [18.0, 21.0],
            "temperature_2m_previous_day1_ecmwf_ifs025": [19.0, 23.0],
        }
    }

    rows = build_tmax_source_aware_model_calibration(source_rows, payload)

    assert rows[0]["actual_tmax_source_aligned"] == "22.00"
    assert rows[0]["settlement_station"] == "LFPG"
    assert rows[0]["gfs_tmax_forecast"] == "21.00"
    assert rows[0]["error_gfs"] == "-1.00"
    assert rows[0]["ecmwf_tmax_forecast"] == "23.00"
    assert rows[0]["error_ecmwf"] == "1.00"


def test_tmax_model_helpers_are_reexported_from_canonical_module(tmp_path) -> None:
    assert in_day_window is paris_calendar.in_day_window
    assert build_tmax_regime_stats is paris_tmax_model.build_tmax_regime_stats
    assert build_tmax_seasonal_stats is paris_tmax_model.build_tmax_seasonal_stats
    assert load_previous_runs_payload is paris_tmax_model.load_previous_runs_payload
    assert build_tmax_model_calibration is paris_tmax_model.build_tmax_model_calibration
    assert build_tmax_source_aware_model_calibration is paris_tmax_model.build_tmax_source_aware_model_calibration
    assert build_forecast_tmax_by_date is paris_tmax_model.build_forecast_tmax_by_date

    assert in_day_window(datetime(2026, 4, 15, 6, tzinfo=timezone.utc)) is True
    assert in_day_window(datetime(2026, 4, 15, 22, tzinfo=timezone.utc)) is False

    payload_path = tmp_path / "previous_runs.json"
    payload_path.write_text('{"hourly": {"time": []}}', encoding="utf-8")
    assert load_previous_runs_payload(payload_path) == {"hourly": {"time": []}}
    assert load_previous_runs_payload(tmp_path / "missing.json") == {}


def test_tmax_regime_and_model_stats_contract() -> None:
    tmax_rows = [
        {
            "date": "2026-04-15",
            "tmax_lfpb": "20.0",
            "hour_of_max_local": "14:00",
            "low_coverage_flag": "false",
            "day_regime": "Clean Warming Day",
            "season": "MAM",
            "month": "04",
        },
        {
            "date": "2026-04-16",
            "tmax_lfpb": "22.0",
            "hour_of_max_local": "15:00",
            "low_coverage_flag": "false",
            "day_regime": "Clean Warming Day",
            "season": "MAM",
            "month": "04",
        },
        {
            "date": "2026-04-17",
            "tmax_lfpb": "30.0",
            "hour_of_max_local": "16:00",
            "low_coverage_flag": "true",
            "day_regime": "Capped Day",
            "season": "MAM",
            "month": "04",
        },
    ]
    payload = {
        "hourly": {
            "time": ["2026-04-15T05:00", "2026-04-15T06:00", "2026-04-15T12:00", "2026-04-15T22:00"],
            "temperature_2m_previous_day1_gfs_seamless": [17.0, 18.0, 21.0, 25.0],
            "temperature_2m_previous_day1_ecmwf_ifs025": [18.0, 19.0, 23.0, 26.0],
        }
    }

    regime = build_tmax_regime_stats(tmax_rows)
    seasonal = build_tmax_seasonal_stats(tmax_rows)
    forecast = build_forecast_tmax_by_date(payload)
    calibration = build_tmax_model_calibration(tmax_rows, payload)

    assert regime == [
        {
            "day_regime": "Clean Warming Day",
            "day_count": 2,
            "avg_tmax_lfpb": "21.00",
            "std_tmax_lfpb": "1.00",
            "typical_peak_hour_local": "14.50",
            "top_months": "04:2",
        }
    ]
    assert seasonal[0]["season"] == "MAM"
    assert seasonal[0]["day_count"] == 2
    assert seasonal[0]["dominant_regime"] == "Clean Warming Day"
    assert forecast["2026-04-15"]["gfs_tmax_forecast"] == 21.0
    assert forecast["2026-04-15"]["gfs_forecast_hour_count"] == 2
    assert calibration[0]["actual_tmax_lfpb"] == "20.00"
    assert calibration[0]["gfs_tmax_forecast"] == "21.00"
    assert calibration[0]["ecmwf_tmax_forecast"] == "23.00"


def test_io_format_helpers_are_characterized(tmp_path) -> None:
    assert fmt is paris_io.fmt
    assert json_list is paris_io.json_list
    assert write_csv is paris_io.write_csv

    assert json_list(None) == []
    assert json_list("[1, 2]") == [1, 2]
    assert json_list('{"x": 1}') == []
    assert json_list("not-json") == []

    assert sorted(["≥21", "18", "≤15", "16"], key=temp_bucket_sort_key) == ["≤15", "16", "18", "≥21"]
    assert present_floats(["1.5", "", "M", "nan", 2]) == [1.5, 2.0]
    assert present_local_hours(["06:30", "bad", "18:15 UTC"]) == [6.5, 18.25]
    assert mean_present(["1", "2", None]) == 1.5
    assert top_counter(["a", "b", "a", "", None, "c"], limit=2) == "a:2, b:1"
    assert paris_dual_impl._safe_float("inf") is None
    assert fmt("2.345", 1) == "2.3"

    csv_path = tmp_path / "nested" / "rows.csv"
    write_csv(csv_path, [{"b": 2, "a": 1}, {"c": 3}])
    assert load_csv_rows(csv_path) == [{"b": "2", "a": "1", "c": ""}, {"b": "", "a": "", "c": "3"}]

    text_path = tmp_path / "nested" / "report.md"
    write_text(text_path, "ok")
    assert text_path.read_text(encoding="utf-8") == "ok"


def test_path_constants_are_reexported_from_canonical_paths_module() -> None:
    assert paris_dual_impl.RAW_TMAX_EVENTS_DIR is paris_paths.RAW_TMAX_EVENTS_DIR
    assert paris_dual_impl.PARIS_DUAL_READINESS_PASSPORT_PATH is paris_paths.PARIS_DUAL_READINESS_PASSPORT_PATH
    assert paris_dual_impl.MODEL_FIELDS is paris_paths.MODEL_FIELDS
    assert paris_dual_impl.DAY_START_HOUR_UTC == 6


def test_tmin_helpers_are_reexported_from_canonical_modules() -> None:
    assert season_for_month is paris_calendar.season_for_month
    assert build_tmin_archive_extended is paris_tmin_model.build_tmin_archive_extended
    assert build_tmin_monthly_stats is paris_tmin_model.build_tmin_monthly_stats
    assert build_tmin_rcp_seasonal_stats is paris_tmin_model.build_tmin_rcp_seasonal_stats
    assert tmin_model_metrics is paris_tmin_model.tmin_model_metrics

    assert season_for_month(1) == "DJF"
    assert season_for_month(4) == "MAM"
    assert season_for_month(7) == "JJA"
    assert season_for_month(10) == "SON"


def test_model_metrics_are_reexported_from_canonical_module() -> None:
    assert error_metrics is paris_model_metrics.error_metrics
    assert model_metrics is paris_model_metrics.model_metrics
    assert choose_best_model is paris_model_metrics.choose_best_model
    assert metric_line is paris_model_metrics.metric_line

    metrics = error_metrics([-1.0, 0.5, 2.0])

    assert metrics == {
        "n": 3,
        "mae": 1.167,
        "bias": 0.5,
        "rmse": 1.323,
        "hit_rate_1c": 0.6667,
        "hit_rate_05c": 0.3333,
    }
    assert model_metrics([{"error_gfs": "-1.0"}, {"error_gfs": "2.0"}], "gfs")["mae"] == 1.5
    assert tmin_model_metrics([{"gfs_error_forecast_minus_actual": "-0.5"}], "gfs")["hit_rate_05c"] == 1.0
    assert choose_best_model({"n": 2, "mae": 1.0}, {"n": 2, "mae": 1.2}) == "GFS_PRIMARY_SHADOW"
    assert metric_line("GFS", metrics).startswith("| GFS | 3 | 1.167 |")


def test_tmin_monthly_and_seasonal_stats_contract() -> None:
    rows = [
        {"market_date": "2026-01-02", "night_type": "clear", "tmin_c": "1.0", "rcp_c": "12.0"},
        {"market_date": "2026-01-03", "night_type": "clear", "tmin_c": "3.0", "rcp_c": "16.0"},
        {"market_date": "2026-04-01", "night_type": "cloud-unknown", "tmin_c": "5.0", "rcp_c": "8.0"},
    ]

    monthly = build_tmin_monthly_stats(rows)
    seasonal = build_tmin_rcp_seasonal_stats(rows)

    assert monthly[0] == {
        "month": "01",
        "night_type": "clear",
        "night_count": 2,
        "avg_tmin": "2.00",
        "avg_rcp": "14.00",
        "complex_or_unknown_flag": "no",
    }
    assert monthly[1]["month"] == "04"
    assert monthly[1]["complex_or_unknown_flag"] == "yes"
    assert seasonal[0]["season"] == "DJF"
    assert seasonal[0]["avg_rcp"] == "14.00"
    assert seasonal[0]["std_rcp"] == "2.00"
    assert seasonal[0]["extreme_rcp_gt14_count"] == 1
    assert seasonal[0]["extreme_months"] == "01:1"
    assert seasonal[1]["season"] == "MAM"


def test_readiness_matrix_contract_counts_settlement_and_statuses(tmp_path, monkeypatch) -> None:
    assert build_readiness_matrix is paris_readiness.build_readiness_matrix
    assert settlement_verified_count is paris_readiness.settlement_verified_count

    report_dir = tmp_path / "reports" / "analysis"
    report_dir.mkdir(parents=True)
    settlement_path = report_dir / "paris_tmin_settlement_verification.csv"
    write_csv(
        settlement_path,
        [
            {"status": "closed_resolved", "match": "yes"},
            {"status": "closed_resolved", "match": "no"},
            {"status": "open", "match": "yes"},
        ],
    )
    monkeypatch.chdir(tmp_path)

    assert settlement_verified_count(settlement_path) == 1

    rows = build_readiness_matrix(
        quality={"hourly_coverage_rate": 0.99},
        tmax_daily=[{"date": f"2026-01-{day:02d}"} for day in range(1, 32)],
        tmax_settlement=[
            {
                "status": "closed_resolved_bucket",
                "match_lfpb": "yes",
                "match_lfpg": "no",
                "match_settlement_source": "yes",
                "settlement_station_from_notes": "LFPB",
            }
        ],
        tmax_model=[{"model": "gfs"}],
        tmin_rows=[{"date": "2026-01-01"}],
        tmin_model=[],
    )

    assert rows[0]["market"] == "Paris Tmin"
    assert rows[0]["settlement_evidence"] == "1/10 closed matches"
    assert rows[0]["model_status"] == "PENDING"
    assert rows[1]["market"] == "Paris Tmax"
    assert rows[1]["settlement_status"] == "SOURCE_SWITCH_DETECTED_CONFIRMED_BY_NOTES"
    assert rows[1]["settlement_evidence"] == "source-aligned 1/1; LFPG 0/1; LFPB 1/1"
    assert rows[1]["archive_status"] == "PARTIAL"


def _obs(station: str, ts: str, temp_c: float) -> AsosObservation:
    timestamp = datetime.strptime(ts, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    return AsosObservation(
        station=station,
        timestamp_utc=timestamp,
        timestamp_local=timestamp,
        temperature_c=temp_c,
        dew_point_c=temp_c - 3,
        humidity_pct=60,
        wind_dir_deg=180,
        wind_speed_kt=4,
        wind_speed_mps=2,
        pressure_hpa=1012,
        visibility_km=10,
        cloud_code="SKC",
        cloud_cover_pct=0,
    )


def _event(date_text: str, station: str, winning_bucket: str) -> dict:
    location = "paris/LFPG" if station == "LFPG" else "bonneuil-en-france/LFPB"
    station_name = "Charles de Gaulle Airport Station" if station == "LFPG" else "Paris-Le Bourget Airport Station"
    return {
        "eventDate": date_text,
        "slug": f"highest-temperature-in-paris-on-{date_text}",
        "closed": True,
        "resolutionSource": f"https://www.wunderground.com/history/daily/fr/{location}",
        "markets": [
            {
                "groupItemTitle": f"{winning_bucket}°C",
                "outcomes": '["Yes", "No"]',
                "outcomePrices": '["1", "0"]',
                "resolutionSource": f"https://www.wunderground.com/history/daily/fr/{location}",
                "description": f"Recorded at the {station_name}.",
            }
        ],
    }
