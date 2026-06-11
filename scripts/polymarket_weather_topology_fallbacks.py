#!/usr/bin/env python3
"""Last-good fallback helpers for Polymarket weather topology watchdog."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from scripts.polymarket_weather_topology_io import now_utc, open_child_markets, read_json_file


def topology_payload_from_quote_cache(
    quote_cache_payload: Mapping[str, Any],
    *,
    generated_at_utc: str,
) -> dict[str, Any]:
    quote_rows = quote_cache_payload.get("rows") if isinstance(quote_cache_payload.get("rows"), list) else []
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    children: dict[tuple[str, str, str, int], dict[str, Any]] = {}
    for quote in quote_rows:
        if not isinstance(quote, Mapping):
            continue
        icao = str(quote.get("icao") or "").upper()
        local_date = str(quote.get("local_date") or "")
        event_slug = str(quote.get("event_slug") or "")
        side = str(quote.get("side") or "").upper()
        bucket_raw = quote.get("bucket_c")
        try:
            bucket = int(round(float(bucket_raw)))
        except (TypeError, ValueError):
            continue
        if not icao or not local_date or not event_slug or side not in {"YES", "NO"}:
            continue
        event_key = (icao, local_date, event_slug)
        event = grouped.setdefault(
            event_key,
            {
                "slug": event_slug,
                "event_slug": event_slug,
                "local_date": local_date,
                "icao": icao,
                "city_slug": quote.get("city_slug"),
                "city": quote.get("city") or icao,
                "mapped_station": True,
                "discovery_source": "last_good_quote_cache",
                "event_active": True,
                "event_closed": False,
                "unit": quote.get("market_unit") or "unknown",
                "wu_station": icao,
                "min_tick_missing": 0,
                "order_min_size_missing": 0,
                "issues": ["reconstructed_from_last_good_quote_cache"],
                "child_markets": [],
            },
        )
        child_key = (icao, local_date, event_slug, bucket)
        child = children.setdefault(
            child_key,
            {
                "label": quote.get("bucket_label") or str(bucket),
                "bucket_c": bucket,
                "slug": quote.get("market_slug"),
                "condition_id": quote.get("condition_id"),
                "unit": quote.get("market_unit") or event.get("unit"),
                "liquidity": quote.get("liquidity"),
                "volume": quote.get("volume"),
                "min_tick": quote.get("min_tick"),
                "order_min_size": quote.get("order_min_size"),
                "active": quote.get("active"),
                "closed": quote.get("closed"),
                "accepting_orders": quote.get("accepting_orders"),
                "zero_liquidity_shell": False,
                "tokenized": True,
            },
        )
        if side == "YES":
            child["yes_price"] = quote.get("price")
            child["yes_token_id"] = quote.get("token_id") or quote.get("yes_token_id")
        else:
            child["no_price"] = quote.get("price")
            child["no_token_id"] = quote.get("token_id") or quote.get("no_token_id")
    for (icao, local_date, event_slug, _bucket), child in children.items():
        grouped[(icao, local_date, event_slug)]["child_markets"].append(child)
    rows = []
    for event in grouped.values():
        event_children = event.get("child_markets") if isinstance(event.get("child_markets"), list) else []
        tokenized = sum(1 for child in event_children if child.get("yes_token_id") and child.get("no_token_id"))
        open_children = sum(
            1
            for child in event_children
            if child.get("closed") is not True and child.get("active") is not False and child.get("accepting_orders") is not False
        )
        event.update(
            {
                "child_market_count": len(event_children),
                "tokenized_child_market_count": tokenized,
                "open_child_market_count": open_children,
                "zero_liquidity_shell_count": 0,
                "topology_status": "child_market_open" if open_children else "tokenized_but_closed_or_paused",
                "recommended_mode": "shadow_only_topology_repair",
            }
        )
        rows.append(event)
    rows.sort(key=lambda row: (str(row.get("local_date") or ""), str(row.get("icao") or "")))
    return {
        "generated_at_utc": generated_at_utc,
        "mode": "read_only_polymarket_weather_topology_watchdog",
        "schema_version": 1,
        "summary": {
            "validated_slugs": len(rows),
            "open_child_markets": sum(int(row.get("open_child_market_count") or 0) for row in rows),
            "tokenized_child_markets": sum(int(row.get("tokenized_child_market_count") or 0) for row in rows),
            "visible_page_status": "fetch_failed",
            "visible_slugs": 0,
            "hidden_api_slugs": 0,
            "generated_station_slugs": 0,
            "listing_discovery_failed": True,
            "listing_discovery_recovered_by_generated_slugs": False,
        },
        "rows": rows,
    }


def apply_last_good_topology_guard(
    payload: dict[str, Any],
    *,
    last_good_topology_json: Path,
    last_good_quote_cache_json: Path,
) -> dict[str, Any]:
    if open_child_markets(payload) > 0:
        return payload

    topology_fallback = read_json_file(last_good_topology_json, {})
    quote_cache = read_json_file(last_good_quote_cache_json, {})
    quote_fallback: Mapping[str, Any] = {}
    if isinstance(quote_cache, Mapping):
        quote_fallback = topology_payload_from_quote_cache(
            quote_cache,
            generated_at_utc=str(payload.get("generated_at_utc") or now_utc()),
        )
    topology_open = open_child_markets(topology_fallback) if isinstance(topology_fallback, Mapping) else 0
    quote_open = open_child_markets(quote_fallback) if isinstance(quote_fallback, Mapping) else 0
    if topology_open <= 0 and quote_open <= 0:
        return payload
    if quote_open > topology_open:
        fallback = quote_fallback
        fallback_source = "last_good_quote_cache_as_topology"
    else:
        fallback = topology_fallback
        fallback_source = "last_good_topology"

    guarded = dict(payload)
    fallback_rows = fallback.get("rows") if isinstance(fallback.get("rows"), list) else []
    guarded["rows"] = [dict(row) for row in fallback_rows if isinstance(row, Mapping)]
    summary = dict(guarded.get("summary") if isinstance(guarded.get("summary"), Mapping) else {})
    fallback_summary = fallback.get("summary") if isinstance(fallback.get("summary"), Mapping) else {}
    current_open_child = summary.get("open_child_markets")
    summary.update(
        {
            "topology_last_good_used": True,
            "topology_last_good_source": fallback_source,
            "topology_last_good_generated_at_utc": fallback.get("generated_at_utc"),
            "refresh_open_child_markets": current_open_child,
            "refresh_validated_slugs": summary.get("validated_slugs"),
            "open_child_markets": fallback_summary.get("open_child_markets", open_child_markets(fallback)),
            "tokenized_child_markets": fallback_summary.get("tokenized_child_markets"),
            "validated_slugs": fallback_summary.get("validated_slugs", len(guarded["rows"])),
        }
    )
    issues = list(summary.get("issues") if isinstance(summary.get("issues"), list) else [])
    if "using_last_good_topology" not in issues:
        issues.append("using_last_good_topology")
    if fallback_source == "last_good_quote_cache_as_topology" and "using_last_good_quote_cache_as_topology" not in issues:
        issues.append("using_last_good_quote_cache_as_topology")
    summary["issues"] = issues
    guarded["summary"] = summary
    guarded["topology_last_good_used"] = True
    return guarded
