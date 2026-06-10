from __future__ import annotations

import csv
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from legacy.paris_tmin_telegram import io_helpers as paris_tmin_telegram_io
from legacy.paris_tmin_telegram import market_display as paris_tmin_market_display
from legacy.paris_tmin_telegram import time_context as paris_tmin_time_context
import legacy.project_paris_tmin_telegram as paris_tmin_telegram_impl
from legacy.project_paris_tmin_telegram import (
    build_paris_tmin_telegram_card,
    determine_paris_tmin_card_context,
)


def test_parnight_before_sunset_returns_forecast_card() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_fixture(root)

        card = build_paris_tmin_telegram_card(
            root,
            now_utc=datetime(2026, 4, 26, 15, 0, tzinfo=timezone.utc),
            log_request=True,
        )

        assert "[ПРОГНОЗ]" in card
        assert "⚠️ TRADING-PILOT" in card
        assert card.count("TRADING-PILOT") >= 2
        assert "Settlement: WU/LFPB" in card
        log_rows = list(csv.DictReader((root / "reports/analysis/paris_tmin_nightly_log.csv").open(encoding="utf-8")))
        assert log_rows[-1]["card_context"] == "forecast"


def test_parnight_io_helpers_are_reexported_from_canonical_module(tmp_path: Path) -> None:
    assert paris_tmin_telegram_impl._load_csv_rows is paris_tmin_telegram_io._load_csv_rows
    assert paris_tmin_telegram_impl._load_recent_csv_rows is paris_tmin_telegram_io._load_recent_csv_rows
    assert paris_tmin_telegram_impl._load_series_events is paris_tmin_telegram_io._load_series_events
    assert paris_tmin_telegram_impl._write_csv is paris_tmin_telegram_io._write_csv

    csv_path = tmp_path / "rows.csv"
    paris_tmin_telegram_io._write_csv(csv_path, [{"b": 2, "a": 1}, {"c": 3}])
    assert paris_tmin_telegram_io._load_csv_rows(csv_path) == [{"b": "2", "a": "1", "c": ""}, {"b": "", "a": "", "c": "3"}]
    assert paris_tmin_telegram_io._load_recent_csv_rows(csv_path, tail_bytes=128) == [{"b": "2", "a": "1", "c": ""}, {"b": "", "a": "", "c": "3"}]

    events_path = tmp_path / "events.json"
    events_path.write_text('{"events": [{"eventDate": "2026-04-26"}, "bad"]}', encoding="utf-8")
    assert paris_tmin_telegram_io._load_series_events(events_path) == [{"eventDate": "2026-04-26"}]
    assert paris_tmin_telegram_io._load_series_events(tmp_path / "missing.json") == []


def test_parnight_market_display_helpers_are_reexported_from_canonical_module(tmp_path: Path) -> None:
    assert paris_tmin_telegram_impl._top_market_buckets is paris_tmin_market_display._top_market_buckets
    assert paris_tmin_telegram_impl._format_top_market is paris_tmin_market_display._format_top_market
    assert paris_tmin_telegram_impl._start_market_buckets is paris_tmin_market_display._start_market_buckets
    assert paris_tmin_telegram_impl._format_start_market_lines is paris_tmin_market_display._format_start_market_lines
    assert paris_tmin_telegram_impl._final_market_bucket is paris_tmin_market_display._final_market_bucket
    assert paris_tmin_telegram_impl._format_final_market_line is paris_tmin_market_display._format_final_market_line
    assert paris_tmin_telegram_impl._bucket_label is paris_tmin_market_display._bucket_label

    event = {
        "markets": [
            {"groupItemTitle": "6°C", "outcomes": '["Yes","No"]', "outcomePrices": '["0.94","0.06"]'},
            {"groupItemTitle": "8°C", "outcomes": '["Yes","No"]', "outcomePrices": '["0.21","0.79"]'},
        ]
    }
    assert paris_tmin_market_display._top_market_buckets(event) == [("6", 0.94), ("8", 0.21)]
    assert paris_tmin_market_display._final_market_bucket(event, preferred_bucket="8") == ("8", 0.21)
    assert paris_tmin_market_display._format_final_market_line("6", 0.94) == "  6°C → 94.0% ✅"

    odds_path = tmp_path / "odds.csv"
    paris_tmin_telegram_io._write_csv(
        odds_path,
        [
            {"date": "2026-04-26", "bucket": "6", "decision_yes_price": "0.37"},
            {"date": "2026-04-26", "bucket": "8", "night_start_yes_price": "0.21"},
            {"date": "2026-04-25", "bucket": "7", "decision_yes_price": "0.99"},
        ],
    )
    assert paris_tmin_market_display._start_market_buckets(odds_path, "2026-04-26") == [("6", 0.37), ("8", 0.21)]
    assert "6°C → 37.0%" in paris_tmin_market_display._format_start_market_lines([("6", 0.37)])


def test_parnight_time_context_helpers_are_reexported_from_canonical_module() -> None:
    assert paris_tmin_telegram_impl.determine_paris_tmin_card_context is paris_tmin_time_context.determine_paris_tmin_card_context
    assert paris_tmin_telegram_impl._as_utc is paris_tmin_time_context._as_utc
    assert paris_tmin_telegram_impl._fmt_time is paris_tmin_time_context._fmt_time
    assert paris_tmin_telegram_impl._night_label is paris_tmin_time_context._night_label
    assert paris_tmin_telegram_impl._night_window_utc is paris_tmin_time_context._night_window_utc


def test_parnight_after_sunset_returns_in_progress_card() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_fixture(root)

        card = build_paris_tmin_telegram_card(root, now_utc=datetime(2026, 4, 26, 21, 0, tzinfo=timezone.utc))

        assert "[В ПРОЦЕССЕ]" in card
        assert "ночь ещё собирает минимум" in card.lower()


def test_parnight_in_progress_shows_current_time_and_data_status() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_fixture(root)
        raw = root / "data/night_markets/paris/raw/lfpb_iem_asos_2026-04-25_2026-04-26_live.csv"
        _write_csv(
            raw,
            [
                {
                    "station": "LFPB",
                    "valid": "2026-04-27 04:00",
                    "tmpf": "44.60",
                    "dwpf": "33.80",
                    "relh": "65.59",
                    "drct": "10.00",
                    "sknt": "2.00",
                    "mslp": "M",
                    "vsby": "6.21",
                    "skyc1": "M",
                    "skyc2": "M",
                    "skyc3": "M",
                }
            ],
        )

        card = build_paris_tmin_telegram_card(root, now_utc=datetime(2026, 4, 27, 4, 30, tzinfo=timezone.utc))

        assert "[В ПРОЦЕССЕ]" in card
        assert "СЕЙЧАС И ДАННЫЕ" in card
        assert "🕒 Сейчас: 07:30 Kyiv / 06:30 Paris / 04:30 UTC." in card
        assert "🌡️ LFPB последнее: 7.0°C в 06:00 Paris (30m назад)." in card
        assert "📉 Tmin сейчас: ночь ещё не закрыта" in card
        assert "нет финальной LFPB Tmin-строки для этой даты" in card
        assert "Сценарий ниже shadow" in card


def test_parnight_after_dawn_returns_closeout_card() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_fixture(root)

        card = build_paris_tmin_telegram_card(root, now_utc=datetime(2026, 4, 26, 7, 0, tzinfo=timezone.utc))

        assert "[CLOSEOUT]" in card
        assert "Tmin факт: 6.0°C (bucket 6)" in card


def test_parnight_closeout_uses_fact_based_v2_flow() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_fixture(root)

        card = build_paris_tmin_telegram_card(root, now_utc=datetime(2026, 4, 26, 7, 0, tzinfo=timezone.utc))

        assert "ОБРАЗ НОЧИ (факт)" in card
        assert "ЧТО ДВИГАЛО НОЧЬ (факт)" in card
        assert "РАДИАЦИОННОЕ ОХЛАЖДЕНИЕ (факт)" in card
        assert "ИТОГ КОНФЛИКТА" in card
        assert "ГЛАВНЫЙ КОНФЛИКТ" not in card
        assert "главный вопрос теперь" not in card


def test_parnight_closeout_splits_market_start_and_final_snapshots() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_fixture(root)

        card = build_paris_tmin_telegram_card(root, now_utc=datetime(2026, 4, 26, 7, 0, tzinfo=timezone.utc))

        assert "💹 Рынок на старте ночи (~22:00 UTC, CLOB):" in card
        assert "6°C → 37.0%" in card
        assert "8°C → 21.0%" in card
        assert "7°C → 19.0%" in card
        assert "📌 Рынок финально (постфактум):" in card
        assert "6°C → 94.0% ✅" in card


def test_parnight_closeout_has_settlement_block_and_living_human_take() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_fixture(root)

        card = build_paris_tmin_telegram_card(root, now_utc=datetime(2026, 4, 26, 7, 0, tzinfo=timezone.utc))

        assert "SETTLEMENT" in card
        assert "Наша реконструкция LFPB: 6.0°C" in card
        assert "Winning bucket: 6°C" in card
        assert "Совпадение:" in card
        assert "🧊 ночь сделала своё дело" in card
        assert "👀 рынок на старте давал 6°C ~37%" in card


def test_parnight_forecast_keeps_existing_forecast_conflict_flow() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_fixture(root)

        card = build_paris_tmin_telegram_card(root, now_utc=datetime(2026, 4, 26, 15, 0, tzinfo=timezone.utc))

        assert "[ПРОГНОЗ]" in card
        assert "ГЛАВНЫЙ КОНФЛИКТ" in card
        assert "ИТОГ КОНФЛИКТА" not in card


def test_parnight_missing_archive_is_graceful() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        card = build_paris_tmin_telegram_card(Path(tmp), now_utc=datetime(2026, 4, 26, 7, 0, tzinfo=timezone.utc))

        assert "данные временно недоступны" in card


def test_parnight_context_boundaries() -> None:
    assert determine_paris_tmin_card_context(datetime(2026, 4, 26, 5, 0, tzinfo=timezone.utc))[0] == "in_progress"
    assert determine_paris_tmin_card_context(datetime(2026, 4, 26, 7, 0, tzinfo=timezone.utc))[0] == "closeout"
    assert determine_paris_tmin_card_context(datetime(2026, 4, 26, 15, 0, tzinfo=timezone.utc))[0] == "forecast"
    assert determine_paris_tmin_card_context(datetime(2026, 4, 26, 21, 0, tzinfo=timezone.utc))[0] == "in_progress"


def _write_fixture(root: Path) -> None:
    analysis = root / "reports/analysis"
    raw = root / "data/night_markets/paris/raw"
    analysis.mkdir(parents=True, exist_ok=True)
    raw.mkdir(parents=True, exist_ok=True)

    _write_csv(
        analysis / "paris_tmin_archive.csv",
        [
            {
                "market_date": "2026-04-26",
                "station": "LFPB",
                "tmin_c": "6.0",
                "tmin_bucket": "6",
                "tmin_time_local": "2026-04-26 06:30",
                "temp_start_utc_c": "13.0",
                "rcp_c": "7.0",
                "avg_cloud_cover_pct": "20.0",
                "avg_wind_mps": "1.5",
                "avg_humidity_pct": "60.0",
                "avg_dewpoint_deficit_c": "7.0",
                "night_type": "Clear Radiative Night",
            }
        ],
    )
    _write_csv(
        analysis / "paris_tmin_settlement_verification.csv",
        [
            {"date": "2026-04-23", "status": "closed_resolved_bucket", "match": "yes"},
            {"date": "2026-04-24", "status": "closed_resolved_bucket", "match": "yes"},
            {"date": "2026-04-25", "status": "closed_resolved_bucket", "match": "yes"},
        ],
    )
    _write_csv(
        analysis / "paris_tmin_market_odds_history.csv",
        [
            {"date": "2026-04-23", "usable_for_bias": "yes"},
            {"date": "2026-04-24", "usable_for_bias": "yes"},
            {"date": "2026-04-25", "usable_for_bias": "yes"},
            {
                "date": "2026-04-26",
                "bucket": "6",
                "decision_yes_price": "0.37",
                "night_start_yes_price": "0.37",
                "usable_for_bias": "yes",
            },
            {
                "date": "2026-04-26",
                "bucket": "8",
                "decision_yes_price": "0.21",
                "night_start_yes_price": "0.21",
                "usable_for_bias": "yes",
            },
            {
                "date": "2026-04-26",
                "bucket": "7",
                "decision_yes_price": "0.19",
                "night_start_yes_price": "0.19",
                "usable_for_bias": "yes",
            },
        ],
    )
    _write_csv(
        analysis / "paris_tmin_nightly_log.csv",
        [{"run_time_utc": "2026-04-26T07:00:00Z", "target_date": "2026-04-26", "station": "LFPB"}],
    )
    events = [
        {
            "eventDate": "2026-04-26",
            "markets": [
                {"groupItemTitle": "6°C", "outcomes": '["Yes", "No"]', "outcomePrices": '["0.94", "0.06"]'},
                {"groupItemTitle": "5°C", "outcomes": '["Yes", "No"]', "outcomePrices": '["0.04", "0.96"]'},
            ],
        },
        {
            "eventDate": "2026-04-27",
            "markets": [
                {"groupItemTitle": "8°C", "outcomes": '["Yes", "No"]', "outcomePrices": '["0.32", "0.68"]'},
                {"groupItemTitle": "7°C", "outcomes": '["Yes", "No"]', "outcomePrices": '["0.31", "0.69"]'},
                {"groupItemTitle": "6°C", "outcomes": '["Yes", "No"]', "outcomePrices": '["0.28", "0.72"]'},
            ],
        },
    ]
    (raw / "polymarket_paris_tmin_series_events.json").write_text(json.dumps(events), encoding="utf-8")


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    fieldnames: list[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
