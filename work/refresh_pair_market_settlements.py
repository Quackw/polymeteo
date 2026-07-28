#!/usr/bin/env python3
"""Refresh settlement outcomes for completed paper pair markets."""
from __future__ import annotations

import argparse
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from pair_settlement import CACHE_NAME, event_slug


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
CANONICAL = re.compile(r"weather_strategy_arbiter_\d{4}-\d{2}-\d{2}\.json")
WEATHERBUCK_STATE_FILES = (
    "weatherbuck_state.json",
    "weatherbuck_market_hybrid_state.json",
    "weatherbuck_market_first_state.json",
)
COMPACT_SOURCE_FILES = (
    ("COMPACT_STRATEGY_PORTFOLIO_SHADOW.json", "selected"),
    ("compact_portfolio_execution_shadow_state.json", "orders"),
)


def row_event_slug(row: dict[str, Any]) -> str:
    return event_slug(row.get("event_url")) or str(row.get("event_slug") or "").strip("/")


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
        return parsed if isinstance(parsed, list) else []
    return []


def fetch(slug: str) -> dict[str, Any]:
    url = "https://gamma-api.polymarket.com/events?" + urllib.parse.urlencode({"slug": slug})
    request = urllib.request.Request(url, headers={"User-Agent": "polymeteo-pair-settlement/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return {"resolution_status": "fetch_error", "error": str(exc), "checked_at_utc": now_utc()}
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
        return {"resolution_status": "event_unavailable", "checked_at_utc": now_utc()}
    token_settlements: dict[str, float] = {}
    closed_times = []
    unresolved = False
    for market in payload[0].get("markets") or []:
        if not isinstance(market, dict):
            continue
        tokens = [str(value) for value in json_list(market.get("clobTokenIds"))]
        prices = json_list(market.get("outcomePrices"))
        market_resolved = (
            market.get("closed") is True
            and str(market.get("umaResolutionStatus") or "").lower() == "resolved"
        )
        if not market_resolved:
            unresolved = True
        for index, token in enumerate(tokens):
            try:
                price = float(prices[index])
            except (IndexError, TypeError, ValueError):
                continue
            if price in {0.0, 1.0}:
                token_settlements[token] = price
        if market.get("closedTime"):
            closed_times.append(str(market["closedTime"]))
    return {
        "resolution_status": "open_or_unconfirmed" if unresolved else "resolved",
        "checked_at_utc": now_utc(),
        "closed_time": max(closed_times) if closed_times else None,
        "token_settlements": token_settlements,
    }


def candidate_slugs(out: Path, today: date) -> set[str]:
    slugs = set()
    for path in sorted(out.glob("weather_strategy_arbiter_*.json")):
        if not CANONICAL.fullmatch(path.name):
            continue
        for row in read(path).get("rows", []):
            if not isinstance(row, dict) or row.get("mode") not in {"ADJACENT_EXCLUSION_PAIR", "FACT_CONFIRMED_PAIR"}:
                continue
            if row.get("shadow_permission") != "SHADOW_PAPER_ONLY" or row.get("status") == "paper_tp_closed":
                continue
            try:
                market_day = date.fromisoformat(str(row.get("date")))
            except ValueError:
                continue
            slug = row_event_slug(row)
            if slug and market_day < today:
                slugs.add(slug)
    for filename in WEATHERBUCK_STATE_FILES:
        cases = read(out / filename).get("cases", {})
        values = cases.values() if isinstance(cases, dict) else []
        for row in values:
            if not isinstance(row, dict):
                continue
            try:
                market_day = date.fromisoformat(str(row.get("date")))
            except ValueError:
                continue
            slug = row_event_slug(row)
            if slug and market_day < today:
                slugs.add(slug)
    for filename, rows_key in COMPACT_SOURCE_FILES:
        for row in read(out / filename).get(rows_key, []):
            if not isinstance(row, dict):
                continue
            try:
                market_day = date.fromisoformat(str(row.get("date") or row.get("market_date")))
            except ValueError:
                continue
            slug = row_event_slug(row)
            if slug and market_day < today:
                slugs.add(slug)
    return slugs


def refresh(out: Path, *, max_fetch: int = 50) -> dict[str, Any]:
    cache_path = out / CACHE_NAME
    cache = read(cache_path)
    slugs = sorted(candidate_slugs(out, datetime.now(timezone.utc).date()))
    unresolved = [
        slug for slug in slugs
        if (cache.get(slug) or {}).get("resolution_status") != "resolved"
    ]
    fetched = unresolved[:max(0, max_fetch)]
    for slug in fetched:
        cache[slug] = fetch(slug)
    incoming = cache_path.with_name(cache_path.name + ".incoming")
    incoming.write_text(json.dumps(cache, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, cache_path)
    summary = {
        "generated_at_utc": now_utc(),
        "candidate_events": len(slugs),
        "resolved_events": sum((cache.get(slug) or {}).get("resolution_status") == "resolved" for slug in slugs),
        "open_or_unconfirmed_events": sum((cache.get(slug) or {}).get("resolution_status") != "resolved" for slug in slugs),
        "fetched_this_run": len(fetched),
        "deferred_fetches": max(0, len(unresolved) - len(fetched)),
    }
    health_path = out / "PAIR_SETTLEMENT_HEALTH.json"
    health_incoming = health_path.with_name(health_path.name + ".incoming")
    health_incoming.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(health_incoming, health_path)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--max-fetch", type=int, default=50)
    args = parser.parse_args()
    print(json.dumps(refresh(args.outputs, max_fetch=args.max_fetch), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
