#!/usr/bin/env python3
from __future__ import annotations

"""Refresh Los Angeles/KLAX Polymarket weather city-days from Gamma.

Evidence-only: this updates local research datasets and raw event snapshots,
but it does not enable alerts or execution.
"""

import argparse
import csv
import json
import sys
import urllib.parse
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analysis.weather_market_research import build_research_rows
from market.project_polymarket_client import GAMMA_API_BASE
from project_paths import BASE_DIR
from core.project_runtime import fetch_text


SERIES_SLUG = "los-angeles-daily-weather"
CITY = "Los Angeles"
CITY_ALIASES = {"LA", "Los Angeles"}
DEFAULT_SINCE_DATE = date(2026, 4, 14)

CITY_DAYS_PATH = BASE_DIR / "data" / "weather_city_days.jsonl"
RESEARCH_PATH = BASE_DIR / "data" / "weather_city_day_research.jsonl"
RAW_EVENTS_PATH = BASE_DIR / "data" / "los_angeles" / "raw" / "polymarket_los_angeles_series_events.json"
REFRESH_CSV_PATH = BASE_DIR / "reports" / "analysis" / "los_angeles_market_history_refresh.csv"
REFRESH_REPORT_PATH = BASE_DIR / "reports" / "analysis" / "los_angeles_market_history_refresh.md"

FetchFn = Callable[[str], Optional[str]]

MONTH_NAMES = {
    1: "January",
    2: "February",
    3: "March",
    4: "April",
    5: "May",
    6: "June",
    7: "July",
    8: "August",
    9: "September",
    10: "October",
    11: "November",
    12: "December",
}


def default_fetcher(url: str) -> Optional[str]:
    return fetch_text(
        url,
        timeout=20,
        user_agent="PolymeteoLAMarketRefresh/1.0",
        accept="application/json,text/plain,*/*",
        retries=1,
        retry_delay=1,
        source="LAMarketRefresh",
    )


def gamma_events_url(*, limit: int, offset: int) -> str:
    params = {"series_slug": SERIES_SLUG, "limit": str(limit), "offset": str(offset)}
    return f"{GAMMA_API_BASE}/events?{urllib.parse.urlencode(params)}"


def fetch_los_angeles_events(
    *,
    fetcher: Optional[FetchFn] = None,
    limit: int = 200,
    max_pages: int = 8,
) -> List[Dict[str, Any]]:
    fetcher = fetcher or default_fetcher
    events: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for page in range(max_pages):
        raw = fetcher(gamma_events_url(limit=limit, offset=page * limit))
        if not raw:
            break
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            break
        if isinstance(payload, dict):
            items = payload.get("events") if isinstance(payload.get("events"), list) else []
        elif isinstance(payload, list):
            items = payload
        else:
            items = []
        page_events = [item for item in items if isinstance(item, dict)]
        if not page_events:
            break
        for event in page_events:
            key = str(event.get("id") or event.get("slug") or "")
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            events.append(event)
        if len(page_events) < limit:
            break
    return events


def json_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
        return parsed if isinstance(parsed, list) else []
    return []


def safe_float(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def yes_price(market: Dict[str, Any]) -> Optional[float]:
    outcomes = [str(item) for item in json_list(market.get("outcomes"))]
    prices = json_list(market.get("outcomePrices"))
    if "Yes" in outcomes:
        idx = outcomes.index("Yes")
        return safe_float(prices[idx] if idx < len(prices) else None)
    return safe_float(prices[0] if prices else market.get("lastTradePrice"))


def market_sort_key(market: Dict[str, Any]) -> tuple[int, int]:
    threshold = safe_float(market.get("groupItemThreshold"))
    if threshold is not None:
        return (0, int(threshold))
    label = str(market.get("groupItemTitle") or market.get("question") or market.get("slug") or "")
    marker = ""
    for char in label:
        if char == "-" or char.isdigit():
            marker += char
        elif marker:
            break
    try:
        return (1, int(marker))
    except ValueError:
        return (9, 999)


def event_local_date(event: Dict[str, Any]) -> Optional[str]:
    for key in ("eventDate", "endDateIso", "endDate"):
        value = str(event.get(key) or "")
        if len(value) >= 10 and value[:4].isdigit():
            return value[:10]
    for market in event.get("markets") or []:
        if not isinstance(market, dict):
            continue
        for key in ("endDateIso", "endDate"):
            value = str(market.get(key) or "")
            if len(value) >= 10 and value[:4].isdigit():
                return value[:10]
    return None


def contract_date_label(local_date: str) -> str:
    parsed = date.fromisoformat(local_date)
    return f"{MONTH_NAMES[parsed.month]} {parsed.day}"


def source_hints_for_event(event: Dict[str, Any], markets: Sequence[Dict[str, Any]]) -> List[str]:
    haystack = " ".join(
        [
            str(event.get("description") or ""),
            str(event.get("resolutionSource") or ""),
            " ".join(str(market.get("description") or "") for market in markets),
            " ".join(str(market.get("resolutionSource") or "") for market in markets),
        ]
    ).lower()
    hints: List[str] = []
    if "wunderground" in haystack or "wunderground.com" in haystack:
        hints.append("wunderground")
    if "klax" in haystack:
        hints.append("klax")
    if "los angeles international" in haystack or "lax" in haystack:
        hints.append("lax")
    if "fahrenheit" in haystack or "whole degrees" in haystack:
        hints.append("whole_degree_fahrenheit")
    return hints


def event_to_city_day(event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not bool(event.get("closed")):
        return None
    local_date = event_local_date(event)
    if not local_date:
        return None
    markets = [market for market in event.get("markets") or [] if isinstance(market, dict)]
    markets = sorted(markets, key=market_sort_key)
    if not markets:
        return None

    bucket_labels = [str(market.get("groupItemTitle") or market.get("question") or market.get("slug") or "") for market in markets]
    slugs = [str(market.get("slug") or "") for market in markets]
    winners = [(market, price) for market in markets if (price := yes_price(market)) is not None and price >= 0.99]
    winning_market = winners[0][0] if len(winners) == 1 else None
    winning_bucket = (
        str(winning_market.get("groupItemTitle") or winning_market.get("question") or winning_market.get("slug") or "")
        if winning_market
        else None
    )
    winning_slug = str(winning_market.get("slug") or "") if winning_market else None

    return {
        "city": CITY,
        "contract_date": contract_date_label(local_date),
        "contract_date_iso": local_date,
        "bucket_count": len(markets),
        "winning_bucket": winning_bucket,
        "winning_slug": winning_slug,
        "yes_count": len(winners),
        "no_count": sum(1 for market in markets if (yes_price(market) is not None and yes_price(market) <= 0.01)),
        "unknown_count": sum(1 for market in markets if yes_price(market) is None or 0.01 < float(yes_price(market) or 0.0) < 0.99),
        "source_hints": source_hints_for_event(event, markets),
        "bucket_labels": bucket_labels,
        "slugs": slugs,
    }


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if not path.exists():
        return rows
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if text:
                rows.append(json.loads(text))
    return rows


def write_jsonl(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def load_cached_events(path: Path = RAW_EVENTS_PATH) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(payload, list):
        return []
    return [item for item in payload if isinstance(item, dict)]


def write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "city",
        "contract_date",
        "contract_date_iso",
        "bucket_count",
        "winning_bucket",
        "winning_slug",
        "yes_count",
        "no_count",
        "unknown_count",
        "source_hints",
        "bucket_labels",
        "slugs",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: json.dumps(row.get(field), ensure_ascii=False) if isinstance(row.get(field), list) else row.get(field, "") for field in fields})


def is_los_angeles_after_since(row: Dict[str, Any], since_date: date) -> bool:
    if str(row.get("city") or row.get("raw_city") or "") not in CITY_ALIASES:
        return False
    try:
        return date.fromisoformat(str(row.get("contract_date_iso") or "")) > since_date
    except ValueError:
        return False


def merge_city_days(existing_rows: Sequence[Dict[str, Any]], refreshed_rows: Sequence[Dict[str, Any]], *, since_date: date) -> List[Dict[str, Any]]:
    filtered = [row for row in existing_rows if not is_los_angeles_after_since(row, since_date)]
    fresh = sorted([row for row in refreshed_rows if is_los_angeles_after_since(row, since_date)], key=lambda row: str(row.get("contract_date_iso") or ""))
    return [*filtered, *fresh]


def build_report(summary: Dict[str, Any], rows: Sequence[Dict[str, Any]], since_date: date) -> str:
    latest = max((str(row.get("contract_date_iso") or "") for row in rows), default="")
    return "\n".join(
        [
            "# LA Market History Refresh",
            "",
            f"- Series: `{SERIES_SLUG}`.",
            f"- Since date: `{since_date.isoformat()}`.",
            f"- Gamma events fetched: `{summary['events_fetched']}`.",
            f"- Used cached events: `{str(summary.get('used_cached_events', False)).lower()}`.",
            f"- Closed city-days parsed: `{summary['closed_city_days']}`.",
            f"- Rows after since date: `{summary['rows_after_since']}`.",
            f"- Latest refreshed date: `{latest}`.",
            f"- Main city-day dataset: `{CITY_DAYS_PATH}`.",
            f"- Main research dataset: `{RESEARCH_PATH}`.",
            "- This is evidence-only; no live alerts or execution rules were changed.",
            "",
        ]
    )


def refresh_los_angeles_market_history(*, since_date: date = DEFAULT_SINCE_DATE, fetcher: Optional[FetchFn] = None) -> Dict[str, Any]:
    events = fetch_los_angeles_events(fetcher=fetcher)
    used_cached_events = False
    if not events:
        events = load_cached_events()
        used_cached_events = bool(events)
    if not events:
        raise RuntimeError("No LA Gamma events fetched and no cached events found; refusing to rewrite local market history.")
    if not used_cached_events:
        write_json(RAW_EVENTS_PATH, events)

    city_day_rows = [row for event in events if (row := event_to_city_day(event))]
    after_since_rows = [row for row in city_day_rows if is_los_angeles_after_since(row, since_date)]
    write_csv(REFRESH_CSV_PATH, after_since_rows)

    merged_city_days = merge_city_days(load_jsonl(CITY_DAYS_PATH), city_day_rows, since_date=since_date)
    write_jsonl(CITY_DAYS_PATH, merged_city_days)

    refreshed_research = build_research_rows(city_day_rows)
    merged_research = merge_city_days(load_jsonl(RESEARCH_PATH), refreshed_research, since_date=since_date)
    write_jsonl(RESEARCH_PATH, merged_research)

    summary = {
        "events_fetched": len(events),
        "used_cached_events": used_cached_events,
        "closed_city_days": len(city_day_rows),
        "rows_after_since": len(after_since_rows),
        "latest_after_since": max((row.get("contract_date_iso") for row in after_since_rows), default=""),
    }
    REFRESH_REPORT_PATH.write_text(build_report(summary, after_since_rows, since_date), encoding="utf-8")
    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh LA Gamma market history into local research datasets.")
    parser.add_argument("--since-date", type=date.fromisoformat, default=DEFAULT_SINCE_DATE)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    summary = refresh_los_angeles_market_history(since_date=args.since_date)
    print(
        "LA market history refresh OK: "
        f"events={summary['events_fetched']} "
        f"closed={summary['closed_city_days']} "
        f"after_since={summary['rows_after_since']} "
        f"latest={summary['latest_after_since']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
