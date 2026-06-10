from __future__ import annotations

from datetime import datetime, timezone

from legacy.paris_tmin_market import asos as paris_tmin_asos
from legacy.paris_tmin_market import io_format as paris_tmin_io
from legacy.paris_tmin_market import market_event as paris_tmin_market_event
from legacy.paris_tmin_market import paths as paris_tmin_paths
from legacy.paris_tmin_market import stats as paris_tmin_stats
from legacy.paris_tmin_market import tmin_model as paris_tmin_model
import legacy.project_paris_tmin_market as paris_tmin_impl
from legacy.project_paris_tmin_market import (
    AsosObservation,
    LFPB_RAW_PATH,
    MARKET_NIGHT_END_HOUR_UTC,
    MARKET_NIGHT_START_HOUR_UTC,
    MARKET_STATION,
    PARIS_TMIN_ARCHIVE_PATH,
    POLYMARKET_EVENT_PATH,
    SUPPORT_STATION,
    TMIN_BUCKETS,
    build_paris_tmin_closeout_log_rows,
    build_paris_tmin_nightly_log_rows,
    build_tmin_archive,
    classify_night_type,
    cloud_cover_from_code,
    in_market_night_window,
    market_date_for_night_window,
    normalize_tmin_market_label,
    render_monitoring_loop_spec,
    render_trading_rules_v1,
    tmin_bucket,
)


def _obs(ts: str, temp_c: float, station: str = "LFPB") -> AsosObservation:
    timestamp = datetime.strptime(ts, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    return AsosObservation(
        station=station,
        timestamp_utc=timestamp,
        timestamp_local=timestamp,
        temperature_c=temp_c,
        dew_point_c=temp_c - 2.0,
        humidity_pct=75.0,
        wind_dir_deg=20.0,
        wind_speed_kt=4.0,
        wind_speed_mps=2.06,
        pressure_hpa=1012.0,
        visibility_km=10.0,
        cloud_code="SKC",
        cloud_cover_pct=0.0,
    )


def test_market_window_starts_at_22utc_and_includes_06utc() -> None:
    assert MARKET_NIGHT_START_HOUR_UTC == paris_tmin_paths.MARKET_NIGHT_START_HOUR_UTC
    assert MARKET_NIGHT_END_HOUR_UTC == paris_tmin_paths.MARKET_NIGHT_END_HOUR_UTC
    assert in_market_night_window is paris_tmin_model.in_market_night_window
    assert not in_market_night_window(datetime(2026, 4, 25, 21, 30, tzinfo=timezone.utc))
    assert in_market_night_window(datetime(2026, 4, 25, 22, 0, tzinfo=timezone.utc))
    assert in_market_night_window(datetime(2026, 4, 26, 5, 30, tzinfo=timezone.utc))
    assert in_market_night_window(datetime(2026, 4, 26, 6, 0, tzinfo=timezone.utc))
    assert not in_market_night_window(datetime(2026, 4, 26, 6, 30, tzinfo=timezone.utc))


def test_market_date_maps_previous_evening_to_next_market_day() -> None:
    assert market_date_for_night_window is paris_tmin_model.market_date_for_night_window
    assert market_date_for_night_window(datetime(2026, 4, 25, 22, 0, tzinfo=timezone.utc)) == "2026-04-26"
    assert market_date_for_night_window(datetime(2026, 4, 26, 6, 0, tzinfo=timezone.utc)) == "2026-04-26"


def test_actual_polymarket_bucket_dictionary() -> None:
    assert TMIN_BUCKETS is paris_tmin_paths.TMIN_BUCKETS
    assert paris_tmin_impl.TMIN_BUCKETS is paris_tmin_paths.TMIN_BUCKETS
    assert tmin_bucket is paris_tmin_model.tmin_bucket
    assert tmin_bucket(2.0) == "≤2"
    assert tmin_bucket(3.0) == "3"
    assert tmin_bucket(6.0) == "6"
    assert tmin_bucket(11.0) == "11"
    assert tmin_bucket(12.0) == "≥12"


def test_path_constants_are_reexported_from_canonical_module() -> None:
    assert MARKET_STATION == paris_tmin_paths.MARKET_STATION
    assert SUPPORT_STATION == paris_tmin_paths.SUPPORT_STATION
    assert LFPB_RAW_PATH is paris_tmin_paths.LFPB_RAW_PATH
    assert POLYMARKET_EVENT_PATH is paris_tmin_paths.POLYMARKET_EVENT_PATH
    assert PARIS_TMIN_ARCHIVE_PATH is paris_tmin_paths.PARIS_TMIN_ARCHIVE_PATH
    assert str(LFPB_RAW_PATH).endswith("lfpb_iem_asos_2023-01-01_2026-04-25.csv")
    assert str(PARIS_TMIN_ARCHIVE_PATH) == "reports/analysis/paris_tmin_archive.csv"


def test_io_helpers_are_reexported_from_canonical_module(tmp_path) -> None:
    assert paris_tmin_impl._json_list is paris_tmin_io._json_list
    assert paris_tmin_impl._safe_float is paris_tmin_io._safe_float
    assert paris_tmin_impl._mean_present is paris_tmin_io._mean_present
    assert paris_tmin_impl._fmt_value is paris_tmin_io._fmt_value
    assert paris_tmin_impl._write_csv is paris_tmin_io._write_csv
    assert paris_tmin_impl._write_text is paris_tmin_io._write_text

    assert paris_tmin_io._json_list('["Yes", "No"]') == ["Yes", "No"]
    assert paris_tmin_io._json_list('{"bad": true}') == []
    assert paris_tmin_io._safe_float("nan") is None
    assert paris_tmin_io._safe_float("2.5") == 2.5
    assert paris_tmin_io._mean_present([None, 2.0, 4.0]) == 3.0
    assert paris_tmin_io._fmt_value(None, suffix="°C") == "данных недостаточно"
    assert paris_tmin_io._fmt_value("2.5", suffix="°C") == "2.5°C"

    csv_path = tmp_path / "nested" / "rows.csv"
    text_path = tmp_path / "nested" / "note.md"
    paris_tmin_io._write_csv(csv_path, [{"b": 2, "a": 1}, {"c": 3}])
    paris_tmin_io._write_text(text_path, "ok")

    assert csv_path.read_text(encoding="utf-8").splitlines()[0] == "b,a,c"
    assert text_path.read_text(encoding="utf-8") == "ok"


def test_stats_helpers_are_reexported_from_canonical_module() -> None:
    assert paris_tmin_impl.build_night_type_stats is paris_tmin_stats.build_night_type_stats
    assert paris_tmin_impl.build_monthly_stats is paris_tmin_stats.build_monthly_stats
    assert paris_tmin_impl.build_bucket_probabilities is paris_tmin_stats.build_bucket_probabilities
    assert paris_tmin_impl.build_quality_summary is paris_tmin_stats.build_quality_summary
    assert paris_tmin_impl._round is paris_tmin_stats._round

    rows = [
        {
            "market_date": "2026-04-26",
            "night_type": "Clear Radiative Night",
            "tmin_c": "6.0",
            "rcp_c": "7.0",
            "tmin_time_local": "2026-04-26 06:30",
            "tmin_bucket": "6",
            "coverage_rate": "1.0",
        },
        {
            "market_date": "2026-04-27",
            "night_type": "Clear Radiative Night",
            "tmin_c": "8.0",
            "rcp_c": "5.0",
            "tmin_time_local": "2026-04-27 05:30",
            "tmin_bucket": "8",
            "coverage_rate": "0.5",
        },
    ]

    assert paris_tmin_stats.build_night_type_stats(rows)[0]["avg_tmin_c"] == "7.00"
    assert paris_tmin_stats.build_monthly_stats(rows)[0]["dominant_bucket"] == "6"
    assert paris_tmin_stats.build_bucket_probabilities(rows, month="04")["counts"]["6"] == 1
    assert paris_tmin_stats.build_quality_summary(rows)["thin_nights"] == 1
    assert paris_tmin_stats._round("3.141", 2) == "3.14"


def test_normalize_polymarket_labels() -> None:
    assert paris_tmin_impl.load_polymarket_tmin_event is paris_tmin_market_event.load_polymarket_tmin_event
    assert paris_tmin_impl.normalize_tmin_market_label is paris_tmin_market_event.normalize_tmin_market_label
    assert paris_tmin_impl._yes_price_from_market is paris_tmin_market_event._yes_price_from_market
    assert paris_tmin_impl._market_row_for_bucket is paris_tmin_market_event._market_row_for_bucket

    assert normalize_tmin_market_label("2°C or below") == "≤2"
    assert normalize_tmin_market_label("12°C or higher") == "≥12"
    assert normalize_tmin_market_label("6°C") == "6"


def test_load_polymarket_tmin_event_parses_and_sorts_market_rows(tmp_path) -> None:
    event_path = tmp_path / "event.json"
    event_path.write_text(
        """{
            "slug": "lowest-temperature-in-paris-on-april-26-2026",
            "title": "Lowest temperature in Paris on April 26?",
            "eventDate": "2026-04-26",
            "resolutionSource": "https://www.wunderground.com/history/daily/fr/bonneuil-en-france/LFPB",
            "liquidityNum": "12.5",
            "volumeNum": "42",
            "eventMetadata": {"context_description": "LFPB settlement note"},
            "markets": [
                {
                    "slug": "paris-12-or-higher",
                    "groupItemTitle": "12°C or higher",
                    "outcomes": "[\\"Yes\\", \\"No\\"]",
                    "outcomePrices": "[\\"0.13\\", \\"0.87\\"]",
                    "bestBid": "0.12",
                    "bestAsk": "0.14",
                    "lastTradePrice": "0.13",
                    "volumeNum": "7",
                    "liquidityNum": "3"
                },
                {
                    "slug": "paris-2-or-below",
                    "question": "2°C or below",
                    "outcomePrices": "[\\"0.04\\", \\"0.96\\"]",
                    "lastTradePrice": "0.05"
                }
            ]
        }""",
        encoding="utf-8",
    )

    payload = paris_tmin_market_event.load_polymarket_tmin_event(event_path)

    assert payload["ok"] is True
    assert payload["event_slug"] == "lowest-temperature-in-paris-on-april-26-2026"
    assert payload["resolution_source"].endswith("/LFPB")
    assert payload["liquidity"] == 12.5
    assert [row["bucket"] for row in payload["market_rows"]] == ["≤2", "≥12"]
    assert payload["market_rows"][0]["yes_price"] == 0.04
    assert paris_tmin_market_event._market_row_for_bucket(payload["market_rows"], "≥12")["market_slug"] == "paris-12-or-higher"


def test_load_polymarket_tmin_event_reports_missing_file(tmp_path) -> None:
    payload = paris_tmin_market_event.load_polymarket_tmin_event(tmp_path / "missing.json")

    assert payload == {"ok": False, "error": "event_file_missing", "market_rows": []}


def test_cloud_codes_map_to_cover_percent() -> None:
    assert paris_tmin_impl.AsosObservation is paris_tmin_asos.AsosObservation
    assert paris_tmin_impl.load_iem_asos_csv is paris_tmin_asos.load_iem_asos_csv
    assert paris_tmin_impl.cloud_cover_from_code is paris_tmin_asos.cloud_cover_from_code
    assert cloud_cover_from_code("SKC") == 0.0
    assert cloud_cover_from_code("FEW") == 20.0
    assert cloud_cover_from_code("BKN") == 75.0
    assert cloud_cover_from_code("OVC") == 100.0


def test_missing_cloud_does_not_become_fake_breezy_night() -> None:
    assert classify_night_type is paris_tmin_model.classify_night_type
    night_type = classify_night_type(
        avg_cloud_cover_pct=None,
        avg_wind_mps=1.7,
        avg_humidity_pct=60.0,
        avg_dewpoint_deficit_c=7.5,
    )

    assert night_type == "Cloud-Unknown Radiative-Leaning Night"


def test_build_tmin_archive_uses_settlement_window_not_lead_context() -> None:
    assert build_tmin_archive is paris_tmin_model.build_tmin_archive
    rows = build_tmin_archive(
        [
            _obs("2026-04-25 21:30", 1.0),
            _obs("2026-04-25 22:00", 8.0),
            _obs("2026-04-26 04:30", 6.0),
            _obs("2026-04-26 06:00", 7.0),
            _obs("2026-04-26 06:30", 5.0),
        ]
    )

    assert len(rows) == 1
    row = rows[0]
    assert row["market_date"] == "2026-04-26"
    assert row["tmin_c"] == 6.0
    assert row["tmin_bucket"] == "6"
    assert row["night_window_utc"] == "2026-04-25T22:00Z->2026-04-26T06:00Z"


def test_trading_rules_keep_paris_in_manual_pilot() -> None:
    rules = render_trading_rules_v1()

    assert "manual pilot only" in rules
    assert "settlement station" in rules
    assert "LFPB" in rules
    assert "Do not chase" in rules


def test_monitoring_loop_stays_shadow_operator_only() -> None:
    spec = render_monitoring_loop_spec()

    assert "shadow/operator only" in spec
    assert "paris_tmin_nightly_log.csv" in spec
    assert "paris_tmin_closeout_log.csv" in spec
    assert "7-10 resolved markets" in spec


def test_nightly_and_closeout_logs_do_not_auto_trade_after_observation() -> None:
    rows = build_tmin_archive(
        [
            _obs("2026-04-25 22:00", 8.0),
            _obs("2026-04-26 04:30", 6.0),
            _obs("2026-04-26 06:00", 7.0),
        ]
    )
    context = {
        "target_date": "2026-04-26",
        "base_row": rows[0],
        "market_snapshot": {
            "event_slug": "lowest-temperature-in-paris-on-april-26-2026",
            "resolution_source": "https://www.wunderground.com/history/daily/fr/bonneuil-en-france/LFPB",
            "market_rows": [{"bucket": "6", "yes_price": 0.94, "uma_resolution_status": "proposed"}],
        },
    }

    nightly = build_paris_tmin_nightly_log_rows(rows, context, run_time_utc=datetime(2026, 4, 26, 7, 0, tzinfo=timezone.utc))
    closeout = build_paris_tmin_closeout_log_rows(rows, context, run_time_utc=datetime(2026, 4, 26, 7, 0, tzinfo=timezone.utc))

    assert nightly[0]["phase"] == "closeout_sanity_check"
    assert nightly[0]["edge_action"] == "do_not_open_new_entry_after_live_tmin"
    assert closeout[0]["observed_closeout_status"] == "lfpb_observed"
    assert closeout[0]["wu_final_check"] == "pending_manual_or_next_resolved_market_check"
