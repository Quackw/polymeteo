from __future__ import annotations

import json
from pathlib import Path

from scripts import core_vs_market_board as cvm


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def append_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def core_row(**overrides: object) -> dict:
    row = {
        "icao": "CYYZ",
        "city": "Toronto",
        "local_date": "2026-06-02",
        "market_unit": "C",
        "bucket_posture": "best_bucket_watch",
        "best_bucket": 25,
        "best_probability": 0.42,
        "next_bucket": 26,
        "next_bucket_probability": 0.18,
        "probabilities": {"25": 0.42, "26": 0.18},
        "core_confidence": "core_confidence_medium",
        "heating_path": "accelerating",
        "weather_trust_verdict": "supports_early_heating_path",
        "probability_method": "fallback_forecast_bucket_normal",
    }
    row.update(overrides)
    return row


def quote_row(side: str, price: float, **overrides: object) -> dict:
    row = {
        "icao": "CYYZ",
        "city": "Toronto",
        "local_date": "2026-06-02",
        "bucket_c": 25,
        "market_unit": "C",
        "side": side,
        "price": price,
        "active": True,
        "closed": False,
        "accepting_orders": True,
        "timestamp_utc": "2026-06-02T12:00:00+00:00",
    }
    if side == "YES":
        row["yes_price"] = price
    else:
        row["no_price"] = price
    row.update(overrides)
    return row


def test_core_vs_market_marks_strong_weather_price_edge(tmp_path: Path) -> None:
    core = tmp_path / "core.json"
    quote = tmp_path / "quote.json"
    history = tmp_path / "history"
    write_json(core, {"rows": [core_row()]})
    write_json(
        quote,
        {
            "rows": [
                quote_row("YES", 0.16),
                quote_row("NO", 0.84),
                quote_row("YES", 0.20, bucket_c=24),
                quote_row("YES", 0.19, bucket_c=26),
            ]
        },
    )
    append_jsonl(
        history / "2026-06-02.jsonl",
        [
            quote_row("YES", 0.12, observed_at_utc="2026-06-02T11:30:00+00:00"),
            quote_row("YES", 0.16, observed_at_utc="2026-06-02T12:00:00+00:00"),
        ],
    )

    payload = cvm.build_payload(bucket_probability_json=core, quote_cache_json=quote, quote_history_dir=history, generated_at_utc="2026-06-02T12:00:00+00:00")

    best = next(row for row in payload["rows"] if row["target"] == "best")
    assert best["market_verdict"] == "core_market_edge_strong_watch"
    assert best["core_minus_yes_edge"] == 0.26
    assert best["ladder_ok"] is True
    assert best["recent_lift_ok"] is True
    assert best["money_allowed_by_this_report"] is False


def test_core_vs_market_requires_ladder_and_lift_confirmation(tmp_path: Path) -> None:
    core = tmp_path / "core.json"
    quote = tmp_path / "quote.json"
    history = tmp_path / "history"
    write_json(core, {"rows": [core_row()]})
    write_json(quote, {"rows": [quote_row("YES", 0.16), quote_row("NO", 0.84)]})

    payload = cvm.build_payload(bucket_probability_json=core, quote_cache_json=quote, quote_history_dir=history, generated_at_utc="2026-06-02T12:00:00+00:00")

    best = next(row for row in payload["rows"] if row["target"] == "best")
    assert best["market_verdict"] == "core_market_edge_unconfirmed"
    assert best["ladder_ok"] is False
    assert best["recent_lift_ok"] is False


def test_core_vs_market_keeps_blocked_core_as_context_only(tmp_path: Path) -> None:
    core = tmp_path / "core.json"
    quote = tmp_path / "quote.json"
    write_json(core, {"rows": [core_row(bucket_posture="weather_context_only", core_confidence="core_blocked_late")]})
    write_json(quote, {"rows": [quote_row("YES", 0.05), quote_row("NO", 0.95)]})

    payload = cvm.build_payload(bucket_probability_json=core, quote_cache_json=quote)

    best = next(row for row in payload["rows"] if row["target"] == "best")
    assert best["market_verdict"] == "core_context_only"
    assert "blocked_by_core:core_blocked_late" in best["notes"]


def test_core_vs_market_reports_missing_quote(tmp_path: Path) -> None:
    core = tmp_path / "core.json"
    quote = tmp_path / "quote.json"
    write_json(core, {"rows": [core_row()]})
    write_json(quote, {"rows": []})

    payload = cvm.build_payload(bucket_probability_json=core, quote_cache_json=quote)

    assert payload["summary"]["missing_quote_rows"] == 2
    assert {row["market_verdict"] for row in payload["rows"]} == {"missing_market_quote"}


def test_core_vs_market_marks_quote_cache_date_gap_separately(tmp_path: Path) -> None:
    core = tmp_path / "core.json"
    quote = tmp_path / "quote.json"
    write_json(core, {"rows": [core_row(local_date="2026-06-09", best_bucket=22, next_bucket=None, probabilities={"22": 0.4})]})
    write_json(
        quote,
        {
            "rows": [
                quote_row("YES", 0.25, local_date="2026-06-08", bucket_c=22, bucket_label="22"),
                quote_row("NO", 0.75, local_date="2026-06-08", bucket_c=22, bucket_label="22"),
            ]
        },
    )

    payload = cvm.build_payload(bucket_probability_json=core, quote_cache_json=quote)

    row = payload["rows"][0]
    assert row["market_verdict"] == "market_quote_date_gap"
    assert row["quote_cache_latest_date"] == "2026-06-08"
    assert row["quote_date_status"] == "quote_cache_behind_core_day"
    assert payload["summary"]["quote_date_gap_rows"] == 1
    assert payload["summary"]["missing_quote_rows"] == 0


def test_core_vs_market_matches_upper_range_bucket(tmp_path: Path) -> None:
    core = tmp_path / "core.json"
    quote = tmp_path / "quote.json"
    write_json(
        core,
        {
            "rows": [
                core_row(
                    icao="KORD",
                    city="Chicago",
                    local_date="2026-06-03",
                    market_unit="F",
                    bucket_posture="weather_context_only",
                    core_confidence="core_blocked_source",
                    best_bucket=83,
                    best_probability=0.42,
                    next_bucket=None,
                    probabilities={"81": 0.12, "82": 0.22, "83": 0.42, "84": 0.18},
                )
            ]
        },
    )
    write_json(
        quote,
        {
            "rows": [
                quote_row("YES", 0.9995, icao="KORD", city="Chicago", local_date="2026-06-03", bucket_c=74, bucket_label="≥74", market_unit="F"),
                quote_row("NO", 0.0005, icao="KORD", city="Chicago", local_date="2026-06-03", bucket_c=74, bucket_label="≥74", market_unit="F"),
            ]
        },
    )

    payload = cvm.build_payload(bucket_probability_json=core, quote_cache_json=quote)

    best = next(row for row in payload["rows"] if row["bucket"] == 83)
    assert best["market_yes_price"] == 0.9995
    assert "range_bucket_match:≥74" in best["notes"]
    assert payload["summary"]["missing_quote_rows"] == 0


def test_core_vs_market_matches_us_two_degree_bucket_ranges(tmp_path: Path) -> None:
    core = tmp_path / "core.json"
    quote = tmp_path / "quote.json"
    write_json(
        core,
        {
            "rows": [
                core_row(
                    icao="KMIA",
                    city="Miami",
                    local_date="2026-06-04",
                    market_unit="F",
                    best_bucket=81,
                    best_probability=0.28,
                    next_bucket=79,
                    next_bucket_probability=0.18,
                    probabilities={"79": 0.18, "80": 0.27, "81": 0.28, "82": 0.21},
                )
            ]
        },
    )
    write_json(
        quote,
        {
            "rows": [
                quote_row("YES", 0.25, icao="KMIA", city="Miami", local_date="2026-06-04", bucket_c=80, bucket_label="80", market_unit="F"),
                quote_row("NO", 0.75, icao="KMIA", city="Miami", local_date="2026-06-04", bucket_c=80, bucket_label="80", market_unit="F"),
                quote_row("YES", 0.02, icao="KMIA", city="Miami", local_date="2026-06-04", bucket_c=78, bucket_label="78", market_unit="F"),
                quote_row("NO", 0.98, icao="KMIA", city="Miami", local_date="2026-06-04", bucket_c=78, bucket_label="78", market_unit="F"),
                quote_row("YES", 0.63, icao="KMIA", city="Miami", local_date="2026-06-04", bucket_c=82, bucket_label="82", market_unit="F"),
                quote_row("NO", 0.37, icao="KMIA", city="Miami", local_date="2026-06-04", bucket_c=82, bucket_label="82", market_unit="F"),
            ]
        },
    )

    payload = cvm.build_payload(bucket_probability_json=core, quote_cache_json=quote)

    by_bucket = {row["bucket"]: row for row in payload["rows"]}
    assert by_bucket[81]["market_yes_price"] == 0.25
    assert "range_bucket_match:80" in by_bucket[81]["notes"]
    assert by_bucket[79]["market_yes_price"] == 0.02
    assert "range_bucket_match:78" in by_bucket[79]["notes"]
    assert payload["summary"]["missing_quote_rows"] == 0


def test_core_vs_market_scans_full_probability_surface_not_only_best_next(tmp_path: Path) -> None:
    core = tmp_path / "core.json"
    quote = tmp_path / "quote.json"
    history = tmp_path / "history"
    write_json(
        core,
        {
            "rows": [
                core_row(
                    icao="ZGSZ",
                    city="Shenzhen",
                    best_bucket=32,
                    best_probability=0.36,
                    next_bucket=33,
                    next_bucket_probability=0.24,
                    probabilities={"32": 0.36, "33": 0.24, "34": 0.16, "35": 0.08},
                    local_date="2026-06-03",
                )
            ]
        },
    )
    write_json(
        quote,
        {
            "rows": [
                quote_row("YES", 0.18, icao="ZGSZ", city="Shenzhen", local_date="2026-06-03", bucket_c=32),
                quote_row("YES", 0.40, icao="ZGSZ", city="Shenzhen", local_date="2026-06-03", bucket_c=33),
                quote_row("YES", 0.21, icao="ZGSZ", city="Shenzhen", local_date="2026-06-03", bucket_c=34),
                quote_row("YES", 0.08, icao="ZGSZ", city="Shenzhen", local_date="2026-06-03", bucket_c=35),
            ]
        },
    )

    payload = cvm.build_payload(bucket_probability_json=core, quote_cache_json=quote, quote_history_dir=history)

    by_bucket = {row["bucket"]: row for row in payload["rows"]}
    assert set(by_bucket) == {32, 33, 34, 35}
    assert by_bucket[34]["target"] == "probability_surface"
    assert by_bucket[34]["market_yes_price"] == 0.21
