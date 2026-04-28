#!/usr/bin/env python3
"""
Join Polymarket weather city-day history with local weather model history.

This only joins where we already have BOTH:
- a historical city-day market record
- a local weather-history row in forecast_history.json

That means overlap will be limited today, but it creates the exact schema we need
for future real model-vs-market research.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any


DEFAULT_MARKET_PATH = Path("/Users/mac/Documents/Погода/data/weather_city_day_research.jsonl")
DEFAULT_FORECAST_HISTORY_PATH = Path("/Users/mac/Documents/Погода/forecast_history.json")
DEFAULT_OUTPUT_PATH = Path("/Users/mac/Documents/Погода/data/weather_market_model_join.jsonl")
DEFAULT_REPORT_PATH = Path("/Users/mac/Documents/Погода/docs/weather_market_model_join.md")


ICAO_TO_CITY = {
    "UUWW": "Moscow",
    "LLBG": "Tel Aviv",
    "LTFM": "Istanbul",
    "EGLC": "London",
    "ZSPD": "Shanghai",
    "RJTT": "Tokyo",
    "EDDM": "Munich",
    "LFPG": "Paris",
    "EPWA": "Warsaw",
    "EHAM": "Amsterdam",
    "LEMD": "Madrid",
    "LTAC": "Ankara",
    "EFHK": "Helsinki",
}


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def load_forecast_history(path: Path) -> dict[str, list[dict[str, Any]]]:
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_city(city: str) -> str:
    return city.strip().lower()


def build_join_rows(
    market_rows: list[dict[str, Any]],
    forecast_history: dict[str, list[dict[str, Any]]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    history_index: dict[tuple[str, str], tuple[str, dict[str, Any]]] = {}
    coverage_by_city: Counter[str] = Counter()
    for icao, rows in forecast_history.items():
        city = ICAO_TO_CITY.get(icao)
        if not city:
            continue
        for row in rows:
            date = row.get("date")
            if not date:
                continue
            key = (normalize_city(city), date)
            history_index[key] = (icao, row)
            coverage_by_city[city] += 1

    joined: list[dict[str, Any]] = []
    unmatched_markets = 0
    matched_cities: Counter[str] = Counter()
    for market_row in market_rows:
        city = str(market_row.get("city") or "").strip()
        date_iso = market_row.get("contract_date_iso")
        if not city or not date_iso:
            unmatched_markets += 1
            continue
        key = (normalize_city(city), date_iso)
        history_match = history_index.get(key)
        if not history_match:
            unmatched_markets += 1
            continue

        icao, history_row = history_match
        joined_row = {
            "city": city,
            "icao": icao,
            "date": date_iso,
            "market_contract_date_label": market_row.get("contract_date"),
            "winning_bucket": market_row.get("winning_bucket"),
            "winning_position": market_row.get("winning_position"),
            "bucket_count": market_row.get("bucket_count"),
            "lower_tail_bucket": market_row.get("lower_tail_bucket"),
            "upper_tail_bucket": market_row.get("upper_tail_bucket"),
            "weather_real_max": history_row.get("real_max"),
            "weather_predicted_max": history_row.get("predicted_max"),
            "weather_error": history_row.get("error"),
            "weather_confidence": history_row.get("confidence"),
            "weather_decision": history_row.get("decision"),
            "weather_decision_reason": history_row.get("decision_reason"),
            "weather_edge_pct": history_row.get("edge_pct"),
            "weather_contract_label": history_row.get("contract_label"),
            "weather_consensus_status": history_row.get("consensus_status"),
            "weather_nowcast_status": history_row.get("nowcast_status"),
            "weather_boundary_risk_status": history_row.get("boundary_risk_status"),
            "weather_cloud_cover": history_row.get("cloud_cover"),
            "weather_humidity": history_row.get("humidity"),
        }
        joined.append(joined_row)
        matched_cities[city] += 1

    summary = {
        "market_rows": len(market_rows),
        "joined_rows": len(joined),
        "unmatched_market_rows": unmatched_markets,
        "history_rows_indexed": sum(len(rows) for rows in forecast_history.values()),
        "coverage_by_city": dict(coverage_by_city),
        "matched_cities": dict(matched_cities),
    }
    return joined, summary


def write_jsonl(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def build_report(summary: dict[str, Any], joined_rows: list[dict[str, Any]], market_path: Path, history_path: Path, output_path: Path) -> str:
    city_counts = Counter(row["city"] for row in joined_rows)
    position_counts = Counter(row["winning_position"] for row in joined_rows)

    lines = [
        "# Weather Market + Model Join",
        "",
        f"- Market dataset: `{market_path}`",
        f"- Forecast history: `{history_path}`",
        f"- Output joined dataset: `{output_path}`",
        f"- Market rows considered: `{summary['market_rows']}`",
        f"- Joined rows: `{summary['joined_rows']}`",
        f"- Unmatched market rows: `{summary['unmatched_market_rows']}`",
        "",
        "## What This Means",
        "",
        "- This is the first place where market history and our weather model history meet on the same city-day.",
        "- Today overlap is limited because our local weather history is still short.",
        "- But this schema is the one we need for true model-vs-market research.",
        "",
        "## Joined Cities",
        "",
    ]

    for city, count in city_counts.most_common():
        lines.append(f"- `{city}`: `{count}`")

    lines.extend([
        "",
        "## Winner Position In Joined Rows",
        "",
    ])
    for label, count in position_counts.most_common():
        lines.append(f"- `{label}`: `{count}`")

    lines.extend([
        "",
        "## Sample Joined Rows",
        "",
    ])
    for row in joined_rows[:20]:
        lines.append(
            f"- `{row['city']}` `{row['date']}`: winner `{row['winning_bucket']}` ({row['winning_position']}) | "
            f"real `{row['weather_real_max']}` | predicted `{row['weather_predicted_max']}` | error `{row['weather_error']}`"
        )

    lines.extend([
        "",
        "## Next Step",
        "",
        "- As forecast_history and snapshot history grow, this join will become the backbone for real NO-strategy backtesting.",
        "- Then we can test whether our model was good specifically at rejecting losing tail buckets, not just predicting raw max.",
    ])
    return "\n".join(lines) + "\n"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Join weather city-day market history with local weather model history.")
    parser.add_argument("--market-input", type=Path, default=DEFAULT_MARKET_PATH)
    parser.add_argument("--forecast-history", type=Path, default=DEFAULT_FORECAST_HISTORY_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.market_input.exists():
        raise SystemExit(f"Market dataset not found: {args.market_input}")
    if not args.forecast_history.exists():
        raise SystemExit(f"Forecast history not found: {args.forecast_history}")

    market_rows = load_jsonl(args.market_input)
    forecast_history = load_forecast_history(args.forecast_history)
    joined_rows, summary = build_join_rows(market_rows, forecast_history)
    write_jsonl(joined_rows, args.output)
    report = build_report(summary, joined_rows, args.market_input, args.forecast_history, args.output)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(report, encoding="utf-8")

    print(f"market_rows={summary['market_rows']}")
    print(f"joined_rows={summary['joined_rows']}")
    print(f"output={args.output}")
    print(f"report={args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
