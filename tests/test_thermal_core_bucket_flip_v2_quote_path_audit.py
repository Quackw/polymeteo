from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_bucket_flip_v2_quote_path_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def append_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def test_v2_audit_promotes_clean_quote_path_shadow_candidate(tmp_path: Path) -> None:
    history = tmp_path / "history"
    append_jsonl(
        history / "2026-05-29.jsonl",
        [
            {
                "observed_at_utc": "2026-05-29T09:00:00+00:00",
                "icao": "ZSPD",
                "city": "Shanghai",
                "local_date": "2026-05-29",
                "bucket_c": 27,
                "market_unit": "C",
                "side": "YES",
                "price": 0.28,
            },
            {
                "observed_at_utc": "2026-05-29T09:03:00+00:00",
                "icao": "ZSPD",
                "city": "Shanghai",
                "local_date": "2026-05-29",
                "bucket_c": 27,
                "market_unit": "C",
                "side": "YES",
                "price": 0.88,
            },
        ],
    )
    source = tmp_path / "source.json"
    passport = tmp_path / "passport.json"
    write_json(source, {"rows": [{"icao": "ZSPD", "local_date": "2026-05-29", "actual_bucket": 27, "source_grade": "B"}]})
    write_json(passport, {"rows": []})

    payload = build_payload(
        quote_history_dir=history,
        source_audit_json=source,
        city_passport_json=passport,
        generated_at_utc="2026-05-29T12:00:00+00:00",
    )

    assert payload["summary"]["rows"] == 1
    row = payload["rows"][0]
    assert row["permission"] == "v2_shadow_candidate"
    assert row["entry_price"] == 0.28
    assert row["max_price"] == 0.88
    assert row["move_from_entry"] == 0.6


def test_v2_audit_keeps_c_grade_completed_flip_as_learning_only(tmp_path: Path) -> None:
    history = tmp_path / "history"
    append_jsonl(
        history / "2026-05-29.jsonl",
        [
            {
                "observed_at_utc": "2026-05-29T10:00:00+00:00",
                "icao": "ZUCK",
                "city": "Chongqing",
                "local_date": "2026-05-29",
                "bucket_c": 23,
                "side": "YES",
                "price": 0.997,
            }
        ],
    )
    source = tmp_path / "source.json"
    passport = tmp_path / "passport.json"
    write_json(source, {"rows": [{"icao": "ZUCK", "local_date": "2026-05-29", "actual_bucket": 23, "source_grade": "C"}]})
    write_json(passport, {"rows": []})

    payload = build_payload(
        quote_history_dir=history,
        source_audit_json=source,
        city_passport_json=passport,
        generated_at_utc="2026-05-29T12:00:00+00:00",
    )

    assert payload["rows"][0]["permission"] == "v2_completed_after_fact_learn"
    assert "source_grade_not_live:C" in payload["rows"][0]["blockers"]
    assert "no_entry_band_seen" in payload["rows"][0]["blockers"]


def test_v2_audit_ignores_non_printed_bucket_path(tmp_path: Path) -> None:
    history = tmp_path / "history"
    append_jsonl(
        history / "2026-05-29.jsonl",
        [
            {
                "observed_at_utc": "2026-05-29T09:00:00+00:00",
                "icao": "ZSPD",
                "city": "Shanghai",
                "local_date": "2026-05-29",
                "bucket_c": 28,
                "side": "YES",
                "price": 0.9,
            }
        ],
    )
    source = tmp_path / "source.json"
    passport = tmp_path / "passport.json"
    write_json(source, {"rows": [{"icao": "ZSPD", "local_date": "2026-05-29", "actual_bucket": 27, "source_grade": "B"}]})
    write_json(passport, {"rows": []})

    payload = build_payload(
        quote_history_dir=history,
        source_audit_json=source,
        city_passport_json=passport,
        generated_at_utc="2026-05-29T12:00:00+00:00",
    )

    assert payload["summary"]["rows"] == 0


def test_v2_audit_keeps_soft_pre_signal_when_weather_core_supports_low_price(tmp_path: Path) -> None:
    history = tmp_path / "history"
    append_jsonl(
        history / "2026-05-29.jsonl",
        [
            {
                "observed_at_utc": "2026-05-29T09:00:00+00:00",
                "icao": "KLGA",
                "city": "NYC",
                "local_date": "2026-05-29",
                "bucket_c": 70,
                "market_unit": "F",
                "side": "YES",
                "price": 0.05,
            },
            {
                "observed_at_utc": "2026-05-29T09:03:00+00:00",
                "icao": "KLGA",
                "city": "NYC",
                "local_date": "2026-05-29",
                "bucket_c": 70,
                "market_unit": "F",
                "side": "YES",
                "price": 0.09,
            },
            {
                "observed_at_utc": "2026-05-29T09:06:00+00:00",
                "icao": "KLGA",
                "city": "NYC",
                "local_date": "2026-05-29",
                "bucket_c": 70,
                "market_unit": "F",
                "side": "YES",
                "price": 0.16,
            },
        ],
    )
    source = tmp_path / "source.json"
    passport = tmp_path / "passport.json"
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "KLGA",
                    "local_date": "2026-05-29",
                    "actual_bucket": 70,
                    "source_grade": "B",
                    "source_status": "warning",
                    "opportunity_class": "confirmed_bucket_lag_candidate",
                    "temperature_phase": "post_peak_or_stalling",
                }
            ]
        },
    )
    write_json(passport, {"rows": []})

    payload = build_payload(
        quote_history_dir=history,
        source_audit_json=source,
        city_passport_json=passport,
        generated_at_utc="2026-05-29T12:00:00+00:00",
    )

    assert payload["summary"]["rows"] == 1
    row = payload["rows"][0]
    assert row["permission"] == "v2_soft_pre_signal"
    assert row["entry_price"] == 0.16
    assert row["soft_pre_signal"] is True
    assert row["weather_core_required"] is True
    assert row["weather_core_supported"] is True


def test_v2_audit_blocks_soft_pre_signal_without_weather_core_support(tmp_path: Path) -> None:
    history = tmp_path / "history"
    append_jsonl(
        history / "2026-05-29.jsonl",
        [
            {
                "observed_at_utc": "2026-05-29T09:00:00+00:00",
                "icao": "KLAX",
                "city": "Los Angeles",
                "local_date": "2026-05-29",
                "bucket_c": 70,
                "side": "YES",
                "price": 0.05,
            },
            {
                "observed_at_utc": "2026-05-29T09:06:00+00:00",
                "icao": "KLAX",
                "city": "Los Angeles",
                "local_date": "2026-05-29",
                "bucket_c": 70,
                "side": "YES",
                "price": 0.14,
            },
        ],
    )
    source = tmp_path / "source.json"
    passport = tmp_path / "passport.json"
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "local_date": "2026-05-29",
                    "actual_bucket": 68,
                    "source_grade": "B",
                    "opportunity_class": "no_clear_trade_edge",
                    "temperature_phase": "normal",
                }
            ]
        },
    )
    write_json(passport, {"rows": []})

    payload = build_payload(
        quote_history_dir=history,
        source_audit_json=source,
        city_passport_json=passport,
        generated_at_utc="2026-05-29T12:00:00+00:00",
    )

    assert payload["summary"]["rows"] == 0
