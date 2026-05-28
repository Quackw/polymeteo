#!/usr/bin/env python3
"""Read-only watchdog for Polymarket high-temperature market topology.

Polymarket weather markets can change at the page/event/child-market layer.
This watchdog deliberately treats the event page as discovery only and validates
tradability at child-market level: event -> child markets -> token ids -> CLOB
metadata. It never places orders and never changes live flags.
"""

from __future__ import annotations

import ast
import csv
import json
import re
import sys
import urllib.parse
from collections import Counter
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from market.project_polymarket_client import (  # noqa: E402
    GAMMA_API_BASE,
    PolymarketWeatherEventTopology,
    extract_visible_event_slugs_from_weather_page,
    fetch_weather_topology_by_slug,
    make_weather_slug,
)
from core.time_oracle import TimeOracle  # noqa: E402
from project_paths import BASE_DIR, data_file  # noqa: E402
from project_runtime import fetch_text  # noqa: E402


WEATHER_PAGE_URL = "https://polymarket.com/weather/high-temperature"
RUNTIME_PATH = BASE_DIR / "polymeteo_unified.py"
ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.json"
OUTPUT_MD = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.md"
OUTPUT_CSV = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.csv"
FROZEN_COHORT_JSON = BASE_DIR / "data" / "polymarket_weather_closed_vanished_cohorts.json"
LAST_GOOD_TOPOLOGY_JSON = data_file("polymarket_weather_topology_watchdog.last_good.json")
LAST_GOOD_QUOTE_CACHE_JSON = data_file("polymarket_connection_quote_cache.last_good.json")
FROZEN_COHORT_DATES = (date(2026, 5, 17), date(2026, 5, 18), date(2026, 5, 19))

CSV_FIELDS = [
    "slug",
    "event_slug",
    "local_date",
    "icao",
    "city_slug",
    "city",
    "mapped_station",
    "discovery_source",
    "event_active",
    "event_closed",
    "child_market_count",
    "tokenized_child_market_count",
    "open_child_market_count",
    "zero_liquidity_shell_count",
    "unit",
    "wu_station",
    "min_tick_missing",
    "order_min_size_missing",
    "recommended_mode",
    "topology_status",
    "issues",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json_text(raw: str) -> Any:
    try:
        return json.loads(raw)
    except Exception:
        return None


def read_json_file(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def open_child_markets(payload: Mapping[str, Any]) -> int:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    if summary.get("open_child_markets") is not None:
        try:
            return int(summary.get("open_child_markets") or 0)
        except (TypeError, ValueError):
            return 0
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    return sum(int(row.get("open_child_market_count") or 0) for row in rows if isinstance(row, Mapping))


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
    last_good_quote_cache_json: Path = LAST_GOOD_QUOTE_CACHE_JSON,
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


def literalish(node: ast.AST) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return [literalish(elt) for elt in node.elts]
    if isinstance(node, ast.Dict):
        return {literalish(k): literalish(v) for k, v in zip(node.keys, node.values)}
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        value = literalish(node.operand)
        return -value if isinstance(value, (int, float)) else value
    raise ValueError("unsupported literal")


def read_station_assignments(path: Path = RUNTIME_PATH) -> dict[str, Any]:
    source = path.read_text(encoding="utf-8")
    module = ast.parse(source)
    values: dict[str, Any] = {}
    for node in module.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id in {"STATIONS", "TELEGRAM_ALERT_ICAOS"}:
                try:
                    values[target.id] = literalish(node.value)
                except ValueError:
                    pass
    return values


def default_fetcher(url: str) -> Optional[str]:
    accept = "text/html" if "polymarket.com/weather/high-temperature" in url else "application/json"
    return fetch_text(
        url,
        timeout=8,
        user_agent="PolymeteoTopologyWatchdog/1.0",
        accept=accept,
        retries=1,
        retry_delay=1,
        source="PolymarketTopologyWatchdog",
        log_failures=False,
    )


def decode_events(raw: Optional[str]) -> list[dict[str, Any]]:
    payload = read_json_text(raw or "")
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        if isinstance(payload.get("events"), list):
            return [item for item in payload["events"] if isinstance(item, dict)]
        return [payload]
    return []


def discover_visible_slugs(fetcher: Callable[[str], Optional[str]]) -> tuple[list[str], str]:
    raw = fetcher(WEATHER_PAGE_URL)
    if not raw:
        return [], "fetch_failed"
    slugs = [
        slug
        for slug in extract_visible_event_slugs_from_weather_page(raw)
        if slug.startswith("highest-temperature-in-") and "/" not in slug
    ]
    return slugs, "ok"


def discover_hidden_api_slugs(fetcher: Callable[[str], Optional[str]]) -> tuple[list[str], list[str]]:
    urls = [
        f"{GAMMA_API_BASE}/events?active=true&closed=false&limit=200&tag=weather",
        f"{GAMMA_API_BASE}/events?active=true&closed=false&limit=200&tag_slug=weather",
        f"{GAMMA_API_BASE}/events?active=true&closed=false&limit=200&search=highest%20temperature",
    ]
    slugs: list[str] = []
    errors: list[str] = []
    for url in urls:
        raw = fetcher(url)
        if not raw:
            errors.append(f"{url}:fetch_failed")
            continue
        events = decode_events(raw)
        if not events:
            errors.append(f"{url}:no_events")
            continue
        for event in events:
            slug = str(event.get("slug") or "").strip()
            haystack = " ".join(
                str(event.get(key) or "") for key in ("slug", "title", "question", "description")
            ).lower()
            if (
                slug
                and "/" not in slug
                and "temperature" in haystack
                and ("highest" in haystack or "high-temperature" in haystack)
            ):
                if slug not in slugs:
                    slugs.append(slug)
    return slugs, errors


def city_slug_from_event_slug(slug: str) -> str:
    text = str(slug or "").lower()
    match = re.match(r"highest-temperature-in-(.+)-on-[a-z]+-\d{1,2}-\d{4}$", text)
    return match.group(1) if match else ""


def local_date_from_event_slug(slug: str) -> str:
    text = str(slug or "").lower()
    match = re.search(r"-on-([a-z]+)-(\d{1,2})-(\d{4})$", text)
    if not match:
        return ""
    try:
        parsed = datetime.strptime("-".join(match.groups()), "%B-%d-%Y").date()
    except ValueError:
        return ""
    return parsed.isoformat()


def unit_from_station(cfg: Mapping[str, Any]) -> str:
    note = " ".join(str(cfg.get(key) or "") for key in ("resolution_note", "source", "source_url")).lower()
    if "fahrenheit" in note:
        return "F"
    if "celsius" in note:
        return "C"
    return "unknown"


def build_station_indexes(stations: Mapping[str, Any]) -> tuple[dict[str, str], dict[str, Mapping[str, Any]]]:
    city_to_icao: dict[str, str] = {}
    cfg_by_icao: dict[str, Mapping[str, Any]] = {}
    for icao, cfg in stations.items():
        if not isinstance(cfg, Mapping):
            continue
        code = str(icao).upper()
        cfg_by_icao[code] = cfg
        city_slug = str(cfg.get("polymarket_city") or "").strip().lower()
        if city_slug:
            city_to_icao[city_slug] = code
    return city_to_icao, cfg_by_icao


def station_market_local_date(
    icao: str,
    cfg: Mapping[str, Any],
    *,
    current_utc: datetime,
    day_offset: int = 0,
) -> date:
    local_dt = TimeOracle.get_local_time(
        icao,
        now_utc=current_utc,
        timezone_name=str(cfg.get("timezone") or cfg.get("tz") or "") or None,
        fallback_utc_offset=cfg.get("utc_offset"),
    )
    return local_dt.date() + timedelta(days=int(day_offset))


def discover_generated_station_slugs(
    stations: Mapping[str, Any],
    *,
    current_utc: datetime,
    day_offsets: Sequence[int] = (0,),
) -> list[dict[str, Any]]:
    """Build deterministic known-city slugs when Polymarket listing discovery is weak.

    Page/API search is discovery only; this fallback validates the exact event
    slug that Polymarket uses for our configured city/date pair before any
    child-market tradability decision.
    """
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for icao, cfg in stations.items():
        if not isinstance(cfg, Mapping):
            continue
        code = str(icao).upper()
        city_slug = str(cfg.get("polymarket_city") or "").strip().lower()
        if not city_slug:
            continue
        for offset in day_offsets:
            local_day = station_market_local_date(code, cfg, current_utc=current_utc, day_offset=int(offset))
            slug = make_weather_slug(city_slug, local_day)
            if slug in seen:
                continue
            seen.add(slug)
            source = "generated_station_today" if int(offset) == 0 else f"generated_station_day_offset_{int(offset):+d}"
            rows.append(
                {
                    "slug": slug,
                    "source": source,
                    "icao": code,
                    "city_slug": city_slug,
                    "local_date": local_day.isoformat(),
                }
            )
    return rows


def add_slug_sources(target: dict[str, set[str]], slugs: Iterable[str], source: str) -> None:
    for slug in slugs:
        text = str(slug or "").strip()
        if not text:
            continue
        target.setdefault(text, set()).add(source)


def classify_row(row: Mapping[str, Any], issues: Sequence[str]) -> str:
    if "frozen_legacy_date_visible" in issues:
        return "frozen_legacy_visible"
    if (
        "event_not_found" in issues
        or "fetch_failed" in issues
        or "fetch_skipped_after_generated_probe_failed" in issues
    ):
        return "vanished_or_404"
    if "no_child_markets" in issues:
        return "broken_event_shell"
    if row.get("open_child_market_count"):
        return "child_market_open"
    if row.get("tokenized_child_market_count"):
        return "tokenized_but_closed_or_paused"
    return "untradable_shell"


def recommended_mode(*, mapped: bool, trade_alert: bool, issues: Sequence[str]) -> str:
    if "frozen_legacy_date_visible" in issues:
        return "frozen_no_live_use"
    if not mapped:
        return "shadow_only_new_or_unmapped_city"
    if (
        "event_not_found" in issues
        or "fetch_failed" in issues
        or "fetch_skipped_after_generated_probe_failed" in issues
        or "no_child_markets" in issues
    ):
        return "shadow_only_topology_repair"
    if not trade_alert:
        return "shadow_only_existing_policy"
    return "existing_policy_only"


def flatten_topology_row(
    *,
    slug: str,
    source: str,
    topology: Any,
    city_to_icao: Mapping[str, str],
    cfg_by_icao: Mapping[str, Mapping[str, Any]],
    alert_icaos: set[str],
) -> dict[str, Any]:
    city_slug = city_slug_from_event_slug(slug)
    local_date = local_date_from_event_slug(slug)
    icao = city_to_icao.get(city_slug, "")
    cfg = cfg_by_icao.get(icao, {})
    children = list(getattr(topology, "child_markets", []) or [])
    units = [child.unit for child in children if getattr(child, "unit", "unknown") != "unknown"]
    unit = units[0] if units else unit_from_station(cfg)
    min_tick_missing = sum(1 for child in children if child.min_tick is None)
    order_min_missing = sum(1 for child in children if child.order_min_size is None)

    issues: list[str] = []
    if getattr(topology, "error", None):
        issues.append(str(topology.error))
    if not children and not getattr(topology, "error", None):
        issues.append("no_child_markets")
    if not icao:
        issues.append("unmapped_city")
    if local_date in {item.isoformat() for item in FROZEN_COHORT_DATES}:
        issues.append("frozen_legacy_date_visible")
    if unit == "unknown":
        issues.append("unknown_unit")
    if any(child.zero_liquidity_shell for child in children):
        issues.append("zero_liquidity_shell")
    if any(not child.tokenized for child in children):
        issues.append("untokenized_child_market")
    if min_tick_missing:
        issues.append("min_tick_missing")
    if order_min_missing:
        issues.append("order_min_size_missing")

    row = {
        "slug": slug,
        "event_slug": getattr(topology, "slug", slug),
        "local_date": local_date,
        "icao": icao,
        "city_slug": city_slug,
        "city": cfg.get("name") if cfg else city_slug,
        "mapped_station": bool(icao),
        "discovery_source": source,
        "event_active": getattr(topology, "active", None),
        "event_closed": getattr(topology, "closed", None),
        "child_market_count": getattr(topology, "child_market_count", 0),
        "tokenized_child_market_count": getattr(topology, "tokenized_child_market_count", 0),
        "open_child_market_count": getattr(topology, "open_child_market_count", 0),
        "zero_liquidity_shell_count": getattr(topology, "zero_liquidity_shell_count", 0),
        "unit": unit,
        "wu_station": str(cfg.get("wu_location") or icao or ""),
        "min_tick_missing": min_tick_missing,
        "order_min_size_missing": order_min_missing,
        "issues": issues,
        "child_markets": [asdict(child) for child in children],
    }
    row["topology_status"] = classify_row(row, issues)
    row["recommended_mode"] = recommended_mode(mapped=bool(icao), trade_alert=icao in alert_icaos, issues=issues)
    return row


def build_frozen_cohorts(stations: Mapping[str, Any], *, generated_at_utc: str) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for icao, cfg in stations.items():
        if not isinstance(cfg, Mapping):
            continue
        city_slug = str(cfg.get("polymarket_city") or "").strip()
        if not city_slug:
            continue
        for frozen_date in FROZEN_COHORT_DATES:
            rows.append(
                {
                    "icao": str(icao).upper(),
                    "city": cfg.get("name") or str(icao).upper(),
                    "city_slug": city_slug,
                    "local_date": frozen_date.isoformat(),
                    "slug": make_weather_slug(city_slug, frozen_date),
                    "cohort": "may_17_19_closed_or_vanished",
                    "status": "frozen_no_live_use",
                }
            )
    return {
        "generated_at_utc": generated_at_utc,
        "mode": "frozen_closed_vanished_weather_cohorts",
        "schema_version": 1,
        "rows": rows,
        "summary": {
            "dates": [item.isoformat() for item in FROZEN_COHORT_DATES],
            "rows": len(rows),
            "policy": "Never use these old May 17-19 slugs as live discovery targets; keep them as closed/vanished cohorts.",
        },
    }


def build_payload(
    *,
    runtime_path: Path = RUNTIME_PATH,
    fetcher: Optional[Callable[[str], Optional[str]]] = None,
    max_validate_slugs: int = 80,
    current_utc: Optional[datetime] = None,
    generated_day_offsets: Sequence[int] = (0,),
    max_generated_fetch_failures_before_skip: int = 0,
) -> dict[str, Any]:
    fetcher = fetcher or default_fetcher
    generated_at = now_utc()
    current_utc = current_utc or datetime.now(timezone.utc)
    assignments = read_station_assignments(runtime_path)
    stations = assignments.get("STATIONS") if isinstance(assignments.get("STATIONS"), Mapping) else {}
    alert_icaos = {str(item).upper() for item in assignments.get("TELEGRAM_ALERT_ICAOS", [])}
    city_to_icao, cfg_by_icao = build_station_indexes(stations)

    visible_slugs, visible_status = discover_visible_slugs(fetcher)
    hidden_slugs, hidden_errors = discover_hidden_api_slugs(fetcher)
    generated_rows = discover_generated_station_slugs(
        stations,
        current_utc=current_utc,
        day_offsets=generated_day_offsets,
    )
    generated_slugs = [str(row.get("slug") or "") for row in generated_rows if row.get("slug")]
    slug_sources: dict[str, set[str]] = {}
    add_slug_sources(slug_sources, generated_slugs, "generated_station")
    for row in generated_rows:
        slug = str(row.get("slug") or "")
        source = str(row.get("source") or "generated_station")
        if slug:
            slug_sources.setdefault(slug, set()).add(source)
    add_slug_sources(slug_sources, visible_slugs, "weather_page")
    add_slug_sources(slug_sources, hidden_slugs, "gamma_api")
    all_slugs = list(dict.fromkeys(generated_slugs + visible_slugs + hidden_slugs))
    if max_validate_slugs > 0:
        all_slugs = all_slugs[:max_validate_slugs]

    rows: list[dict[str, Any]] = []
    generated_fetch_failures = 0
    generated_skipped_after_probe_failed = 0
    for slug in all_slugs:
        source_parts = sorted(slug_sources.get(slug) or {"unknown"})
        is_generated = any(part.startswith("generated_station") for part in source_parts)
        if (
            is_generated
            and max_generated_fetch_failures_before_skip > 0
            and generated_fetch_failures >= max_generated_fetch_failures_before_skip
        ):
            generated_skipped_after_probe_failed += 1
            topology = PolymarketWeatherEventTopology(
                slug=slug,
                event_url=f"https://polymarket.com/event/{slug}",
                error="fetch_skipped_after_generated_probe_failed",
            )
        else:
            topology = fetch_weather_topology_by_slug(slug, fetcher=fetcher)
            if is_generated and getattr(topology, "error", None) == "fetch_failed":
                generated_fetch_failures += 1
        rows.append(
            flatten_topology_row(
                slug=slug,
                source="+".join(source_parts) or "unknown",
                topology=topology,
                city_to_icao=city_to_icao,
                cfg_by_icao=cfg_by_icao,
                alert_icaos=alert_icaos,
            )
        )

    status_counts = Counter(str(row.get("topology_status")) for row in rows)
    issue_counts = Counter(issue for row in rows for issue in row.get("issues", []))
    unit_counts = Counter(str(row.get("unit") or "unknown") for row in rows)
    date_counts = Counter(str(row.get("local_date") or "unknown") for row in rows)
    source_counts = Counter(str(row.get("discovery_source") or "unknown") for row in rows)
    generated_validated_rows = [
        row
        for row in rows
        if "generated_station" in str(row.get("discovery_source") or "")
        and row.get("topology_status") != "vanished_or_404"
    ]
    summary = {
        "visible_page_status": visible_status,
        "visible_slugs": len(visible_slugs),
        "hidden_api_slugs": len(hidden_slugs),
        "generated_station_slugs": len(generated_slugs),
        "validated_slugs": len(rows),
        "generated_fetch_failures": generated_fetch_failures,
        "generated_skipped_after_probe_failed": generated_skipped_after_probe_failed,
        "hidden_api_errors": hidden_errors[:10],
        "status_counts": dict(sorted(status_counts.items())),
        "issue_counts": dict(sorted(issue_counts.items())),
        "unit_counts": dict(sorted(unit_counts.items())),
        "date_counts": dict(sorted(date_counts.items())),
        "discovery_source_counts": dict(sorted(source_counts.items())),
        "generated_station_validated_rows": len(generated_validated_rows),
        "listing_discovery_failed": bool(
            visible_status == "fetch_failed" and not visible_slugs and not hidden_slugs
        ),
        "listing_discovery_recovered_by_generated_slugs": bool(generated_validated_rows),
        "frozen_legacy_visible_rows": issue_counts.get("frozen_legacy_date_visible", 0),
        "event_closed_true": sum(1 for row in rows if row.get("event_closed") is True),
        "tokenized_child_markets": sum(int(row.get("tokenized_child_market_count") or 0) for row in rows),
        "open_child_markets": sum(int(row.get("open_child_market_count") or 0) for row in rows),
        "zero_liquidity_shells": sum(int(row.get("zero_liquidity_shell_count") or 0) for row in rows),
        "unmapped_or_new_city_slugs": sum(1 for row in rows if not row.get("mapped_station")),
        "shadow_only_new_city_rows": sum(
            1 for row in rows if row.get("recommended_mode") == "shadow_only_new_or_unmapped_city"
        ),
        "policy": {
            "event_closed_is_metadata_only": True,
            "final_gate": "child_market_open + token ids + CLOB/order metadata",
            "new_cities_default": "shadow_only",
            "legacy_may_17_19": str(FROZEN_COHORT_JSON),
        },
    }
    return {
        "generated_at_utc": generated_at,
        "mode": "read_only_polymarket_weather_topology_watchdog",
        "schema_version": 1,
        "source_urls": {
            "weather_page": WEATHER_PAGE_URL,
            "gamma_events_slug_validation": f"{GAMMA_API_BASE}/events/slug/<slug>",
            "generated_station_slug_fallback": (
                "STATIONS.polymarket_city + TimeOracle local date + events/slug validation"
            ),
        },
        "summary": summary,
        "rows": rows,
        "frozen_cohorts": build_frozen_cohorts(stations, generated_at_utc=generated_at),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    lines = [
        "# Polymarket Weather Topology Watchdog",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only topology audit: page discovery -> events/slug validation -> child markets -> token ids.",
        "",
        "## Summary",
        "",
        f"- Visible page slugs: **{summary.get('visible_slugs')}** (`{summary.get('visible_page_status')}`)",
        f"- Hidden API slugs: **{summary.get('hidden_api_slugs')}**",
        f"- Generated station slugs: **{summary.get('generated_station_slugs')}**",
        f"- Validated slugs: **{summary.get('validated_slugs')}**",
        f"- Generated validated rows: **{summary.get('generated_station_validated_rows')}**",
        f"- Generated fetch failures/skips: **{summary.get('generated_fetch_failures')}** / **{summary.get('generated_skipped_after_probe_failed')}**",
        f"- Open child markets: **{summary.get('open_child_markets')}**",
        f"- Tokenized child markets: **{summary.get('tokenized_child_markets')}**",
        f"- Last-good topology used: **{summary.get('topology_last_good_used', False)}**",
        f"- Zero-liquidity shells: **{summary.get('zero_liquidity_shells')}**",
        f"- New/unmapped shadow-only rows: **{summary.get('shadow_only_new_city_rows')}**",
        f"- Frozen May 17-19 still visible: **{summary.get('frozen_legacy_visible_rows')}**",
        f"- Discovery source counts: `{summary.get('discovery_source_counts')}`",
        f"- Unit counts: `{summary.get('unit_counts')}`",
        f"- Date counts: `{summary.get('date_counts')}`",
        "",
        "## Rows",
        "",
        "| Slug | Date | City | Event closed | Child markets | Tokenized | Open | Unit | Mode | Status | Issues |",
        "|---|---:|---|---:|---:|---:|---:|---|---|---|---|",
    ]
    for row in rows[:80]:
        issues = ",".join(row.get("issues") or [])
        lines.append(
            f"| `{row.get('slug')}` | {row.get('local_date') or '-'} | "
            f"{row.get('city') or row.get('city_slug')} `{row.get('icao') or '-'}` | "
            f"{row.get('event_closed')} | {row.get('child_market_count')} | "
            f"{row.get('tokenized_child_market_count')} | {row.get('open_child_market_count')} | "
            f"{row.get('unit')} | `{row.get('recommended_mode')}` | `{row.get('topology_status')}` | `{issues}` |"
        )
    return "\n".join(lines).rstrip() + "\n"


def write_outputs(
    payload: Mapping[str, Any],
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    frozen_cohort_json: Path = FROZEN_COHORT_JSON,
) -> None:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for row in payload.get("rows") or []:
            flat = {field: row.get(field) for field in CSV_FIELDS}
            flat["issues"] = "|".join(row.get("issues") or [])
            writer.writerow(flat)
    frozen = payload.get("frozen_cohorts") if isinstance(payload.get("frozen_cohorts"), Mapping) else {}
    frozen_cohort_json.parent.mkdir(parents=True, exist_ok=True)
    frozen_cohort_json.write_text(json.dumps(frozen, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def run_polymarket_weather_topology_watchdog(
    *,
    runtime_path: Path = RUNTIME_PATH,
    fetcher: Optional[Callable[[str], Optional[str]]] = None,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    frozen_cohort_json: Path = FROZEN_COHORT_JSON,
    last_good_topology_json: Path = LAST_GOOD_TOPOLOGY_JSON,
    last_good_quote_cache_json: Path = LAST_GOOD_QUOTE_CACHE_JSON,
    max_validate_slugs: int = 80,
    current_utc: Optional[datetime] = None,
    generated_day_offsets: Sequence[int] = (0,),
) -> Dict[str, Any]:
    payload = build_payload(
        runtime_path=runtime_path,
        fetcher=fetcher,
        max_validate_slugs=max_validate_slugs,
        current_utc=current_utc,
        generated_day_offsets=generated_day_offsets,
    )
    fresh_open_child = open_child_markets(payload)
    payload = apply_last_good_topology_guard(
        payload,
        last_good_topology_json=last_good_topology_json,
        last_good_quote_cache_json=last_good_quote_cache_json,
    )
    write_outputs(
        payload,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        frozen_cohort_json=frozen_cohort_json,
    )
    if fresh_open_child > 0 and not payload.get("topology_last_good_used"):
        last_good_topology_json.parent.mkdir(parents=True, exist_ok=True)
        last_good_topology_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_polymarket_weather_topology_watchdog()
    summary = payload.get("summary") or {}
    print(
        "polymarket_weather_topology_watchdog "
        f"visible={summary.get('visible_slugs')} "
        f"hidden={summary.get('hidden_api_slugs')} "
        f"generated={summary.get('generated_station_slugs')} "
        f"validated={summary.get('validated_slugs')} "
        f"open_child={summary.get('open_child_markets')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
