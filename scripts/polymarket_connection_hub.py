#!/usr/bin/env python3
"""Build a read-only Polymarket connection cache and health report.

This is the shared bridge layer between Polymarket discovery and strategy code:
topology watchdog output -> normalized quote cache -> connection health.
It never places orders and never changes live flags.
"""

from __future__ import annotations

import csv
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
TOPOLOGY_JSON = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.json"
OUTPUT_JSON = ANALYSIS_DIR / "polymarket_connection_hub.json"
OUTPUT_MD = ANALYSIS_DIR / "polymarket_connection_hub.md"
OUTPUT_CSV = ANALYSIS_DIR / "polymarket_connection_hub_quote_cache.csv"
QUOTE_CACHE_JSON = data_file("polymarket_connection_quote_cache.json")
LAST_GOOD_QUOTE_CACHE_JSON = data_file("polymarket_connection_quote_cache.last_good.json")
HEALTH_JSON = data_file("polymarket_connection_health.json")

MAX_TOPOLOGY_AGE_SEC = 180


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def parse_dt(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def rows_from_payload(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, Mapping)]
    return []


def extract_bucket(value: Any) -> Optional[int]:
    text = str(value or "")
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    parsed = safe_float(match.group(0)) if match else safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def quote_key(*, icao: str, local_date: str, side: str, bucket: Any) -> str:
    bucket_value = safe_float(bucket)
    bucket_text = "" if bucket_value is None else str(int(round(bucket_value)))
    return "|".join([icao.upper(), local_date, side.upper(), bucket_text])


def build_quote_cache(topology_rows: Sequence[Mapping[str, Any]], *, generated_at_utc: str) -> list[Dict[str, Any]]:
    quotes: list[Dict[str, Any]] = []
    for event in topology_rows:
        icao = str(event.get("icao") or "").upper()
        local_date = str(event.get("local_date") or "")
        if not icao or not local_date:
            continue
        event_url = f"https://polymarket.com/event/{event.get('event_slug') or event.get('slug')}"
        children = event.get("child_markets") if isinstance(event.get("child_markets"), list) else []
        for child in children:
            if not isinstance(child, Mapping):
                continue
            bucket = extract_bucket(child.get("bucket_c") or child.get("label") or child.get("raw_title") or child.get("question"))
            yes_price = safe_float(child.get("yes_price"))
            no_price = safe_float(child.get("no_price"), 1.0 - yes_price if yes_price is not None else None)
            if bucket is None or yes_price is None or no_price is None:
                continue
            common = {
                "timestamp_utc": generated_at_utc,
                "icao": icao,
                "city": event.get("city"),
                "city_slug": event.get("city_slug"),
                "local_date": local_date,
                "bucket_c": bucket,
                "bucket_label": child.get("label") or child.get("raw_title"),
                "market_unit": child.get("unit") or event.get("unit"),
                "event_slug": event.get("event_slug") or event.get("slug"),
                "event_url": event_url,
                "market_slug": child.get("slug"),
                "condition_id": child.get("condition_id"),
                "yes_token_id": child.get("yes_token_id"),
                "no_token_id": child.get("no_token_id"),
                "yes_price": yes_price,
                "no_price": no_price,
                "liquidity": safe_float(child.get("liquidity")),
                "volume": safe_float(child.get("volume")),
                "min_tick": safe_float(child.get("min_tick")),
                "order_min_size": safe_float(child.get("order_min_size")),
                "active": child.get("active"),
                "closed": child.get("closed"),
                "accepting_orders": child.get("accepting_orders"),
                "quote_source": "polymarket_connection_hub",
            }
            quotes.append(
                {
                    **common,
                    "quote_key": quote_key(icao=icao, local_date=local_date, side="YES", bucket=bucket),
                    "side": "YES",
                    "price": yes_price,
                    "token_id": child.get("yes_token_id"),
                }
            )
            quotes.append(
                {
                    **common,
                    "quote_key": quote_key(icao=icao, local_date=local_date, side="NO", bucket=bucket),
                    "side": "NO",
                    "price": no_price,
                    "token_id": child.get("no_token_id"),
                }
            )
    quotes.sort(key=lambda row: (str(row.get("local_date") or ""), str(row.get("icao") or ""), float(row.get("bucket_c") or 0), str(row.get("side") or "")))
    return quotes


def age_seconds(value: Any, *, now: datetime) -> Optional[float]:
    parsed = parse_dt(value)
    if parsed is None:
        return None
    return max(0.0, (now - parsed).total_seconds())


def build_health(
    *,
    topology_payload: Mapping[str, Any],
    topology_rows: Sequence[Mapping[str, Any]],
    quote_rows: Sequence[Mapping[str, Any]],
    generated_at_utc: str,
    max_topology_age_sec: int,
) -> Dict[str, Any]:
    now = parse_dt(generated_at_utc) or datetime.now(timezone.utc)
    topology_generated = topology_payload.get("generated_at_utc")
    topology_age = age_seconds(topology_generated, now=now)
    summary = topology_payload.get("summary") if isinstance(topology_payload.get("summary"), Mapping) else {}
    open_child = int(summary.get("open_child_markets") or sum(int(row.get("open_child_market_count") or 0) for row in topology_rows))
    tokenized = int(summary.get("tokenized_child_markets") or sum(int(row.get("tokenized_child_market_count") or 0) for row in topology_rows))
    quote_side_counts = Counter(str(row.get("side") or "unknown") for row in quote_rows)
    quote_city_count = len({str(row.get("icao") or "") for row in quote_rows if row.get("icao")})
    unmapped_open_rows = [
        row
        for row in topology_rows
        if not str(row.get("icao") or "").strip()
        and int(row.get("open_child_market_count") or 0) > 0
    ]
    unmapped_open_child_markets = sum(
        int(row.get("open_child_market_count") or 0) for row in unmapped_open_rows
    )
    issues = []
    if not topology_payload:
        issues.append("topology_missing")
    if summary.get("topology_last_good_used"):
        issues.append("using_last_good_topology")
    if not topology_rows:
        issues.append("topology_rows_empty")
    if topology_age is None:
        issues.append("topology_generated_at_missing")
    elif topology_age > max_topology_age_sec:
        issues.append("topology_stale")
    if open_child <= 0:
        issues.append("open_child_markets_empty")
    if not quote_rows:
        issues.append("quote_cache_empty")
    if quote_side_counts.get("YES", 0) != quote_side_counts.get("NO", 0):
        issues.append("quote_side_imbalance")
    if unmapped_open_rows:
        issues.append("open_weather_event_unmapped")
    if not issues:
        status = "ok"
    elif {"topology_stale"} == set(issues):
        status = "stale"
    elif "using_last_good_topology" in issues:
        status = "degraded"
    elif "open_child_markets_empty" in issues or "quote_cache_empty" in issues:
        status = "empty"
    else:
        status = "degraded"
    return {
        "status": status,
        "issues": issues,
        "generated_at_utc": generated_at_utc,
        "topology_generated_at_utc": topology_generated,
        "topology_age_sec": round(topology_age, 2) if topology_age is not None else None,
        "max_topology_age_sec": max_topology_age_sec,
        "validated_slugs": summary.get("validated_slugs", len(topology_rows)),
        "open_child_markets": open_child,
        "tokenized_child_markets": tokenized,
        "quote_rows": len(quote_rows),
        "quote_city_count": quote_city_count,
        "unmapped_open_event_rows": len(unmapped_open_rows),
        "unmapped_open_child_markets": unmapped_open_child_markets,
        "unmapped_open_event_slugs": [
            str(row.get("event_slug") or row.get("slug") or "")
            for row in unmapped_open_rows
        ],
        "quote_side_counts": dict(quote_side_counts),
        "listing_discovery_failed": bool(summary.get("listing_discovery_failed")),
        "visible_page_status": summary.get("visible_page_status"),
        "topology_last_good_used": bool(summary.get("topology_last_good_used")),
        "topology_last_good_generated_at_utc": summary.get("topology_last_good_generated_at_utc"),
        "hidden_api_slugs": summary.get("hidden_api_slugs"),
        "generated_station_slugs": summary.get("generated_station_slugs"),
    }


def build_payload(
    *,
    topology_json: Path = TOPOLOGY_JSON,
    generated_at_utc: Optional[str] = None,
    max_topology_age_sec: int = MAX_TOPOLOGY_AGE_SEC,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    topology_payload = read_json(topology_json, {})
    topology_rows = rows_from_payload(topology_payload if isinstance(topology_payload, Mapping) else {})
    quote_rows = build_quote_cache(topology_rows, generated_at_utc=generated)
    health = build_health(
        topology_payload=topology_payload if isinstance(topology_payload, Mapping) else {},
        topology_rows=topology_rows,
        quote_rows=quote_rows,
        generated_at_utc=generated,
        max_topology_age_sec=max_topology_age_sec,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "polymarket_connection_hub",
        "read_only": True,
        "source_paths": {"polymarket_weather_topology_watchdog": str(topology_json)},
        "health": health,
        "summary": {
            "status": health.get("status"),
            "quote_rows": len(quote_rows),
            "quote_city_count": health.get("quote_city_count"),
            "open_child_markets": health.get("open_child_markets"),
            "tokenized_child_markets": health.get("tokenized_child_markets"),
            "topology_age_sec": health.get("topology_age_sec"),
            "issues": health.get("issues"),
        },
        "rows": quote_rows,
    }


def cache_rows_from_payload(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, Mapping)]
    return []


def apply_last_good_cache_guard(
    payload: Dict[str, Any],
    *,
    quote_cache_json: Path,
    last_good_quote_cache_json: Path,
) -> Dict[str, Any]:
    rows = cache_rows_from_payload(payload)
    if rows:
        return payload

    fallback_payload = read_json(last_good_quote_cache_json, {})
    fallback_source = "last_good_quote_cache"
    fallback_rows = cache_rows_from_payload(fallback_payload if isinstance(fallback_payload, Mapping) else {})
    if not fallback_rows:
        fallback_payload = read_json(quote_cache_json, {})
        fallback_source = "previous_quote_cache"
        fallback_rows = cache_rows_from_payload(fallback_payload if isinstance(fallback_payload, Mapping) else {})
    if not fallback_rows:
        return payload

    guarded = dict(payload)
    guarded["rows"] = [dict(row) for row in fallback_rows]
    health = dict(guarded.get("health") if isinstance(guarded.get("health"), Mapping) else {})
    issues = list(health.get("issues") if isinstance(health.get("issues"), list) else [])
    if "using_last_good_quote_cache" not in issues:
        issues.append("using_last_good_quote_cache")
    health.update(
        {
            "status": "degraded",
            "issues": issues,
            "quote_rows": len(fallback_rows),
            "quote_city_count": len({str(row.get("icao") or "") for row in fallback_rows if row.get("icao")}),
            "quote_side_counts": dict(Counter(str(row.get("side") or "unknown") for row in fallback_rows)),
            "last_good_cache_used": True,
            "last_good_cache_source": fallback_source,
            "last_good_generated_at_utc": fallback_payload.get("generated_at_utc")
            if isinstance(fallback_payload, Mapping)
            else None,
            "refresh_quote_rows": 0,
        }
    )
    guarded["health"] = health
    summary = dict(guarded.get("summary") if isinstance(guarded.get("summary"), Mapping) else {})
    summary.update(
        {
            "status": health.get("status"),
            "quote_rows": len(fallback_rows),
            "quote_city_count": health.get("quote_city_count"),
            "issues": health.get("issues"),
            "last_good_cache_used": True,
            "last_good_cache_source": fallback_source,
            "last_good_generated_at_utc": health.get("last_good_generated_at_utc"),
            "refresh_quote_rows": 0,
        }
    )
    guarded["summary"] = summary
    return guarded


def render_markdown(payload: Mapping[str, Any]) -> str:
    health = payload.get("health") if isinstance(payload.get("health"), Mapping) else {}
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    lines = [
        "# Polymarket Connection Hub",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only connection cache**. No orders, no live flags.",
        "",
        "## Health",
        "",
        f"- Status: **{health.get('status')}**",
        f"- Issues: `{health.get('issues')}`",
        f"- Topology age sec: **{health.get('topology_age_sec')}** / max **{health.get('max_topology_age_sec')}**",
        f"- Open child markets: **{health.get('open_child_markets')}**",
        f"- Tokenized child markets: **{health.get('tokenized_child_markets')}**",
        f"- Quote rows: **{health.get('quote_rows')}**",
        f"- Quote cities: **{health.get('quote_city_count')}**",
        f"- Last-good cache used: **{health.get('last_good_cache_used', False)}**",
        "",
        "## Sample Quotes",
        "",
        "| City | Date | Side | Bucket | Price | Token | Market |",
        "|---|---:|---|---:|---:|---|---|",
    ]
    for row in rows[:80]:
        token = str(row.get("token_id") or "")
        lines.append(
            f"| {row.get('city')}/{row.get('icao')} | {row.get('local_date')} | {row.get('side')} | "
            f"{row.get('bucket_c')} {row.get('market_unit') or ''} | {row.get('price')} | "
            f"`{token[:10]}...` | `{row.get('market_slug')}` |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_polymarket_connection_hub(
    *,
    topology_json: Path = TOPOLOGY_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    quote_cache_json: Path = QUOTE_CACHE_JSON,
    last_good_quote_cache_json: Path = LAST_GOOD_QUOTE_CACHE_JSON,
    health_json: Path = HEALTH_JSON,
    max_topology_age_sec: int = MAX_TOPOLOGY_AGE_SEC,
) -> Dict[str, Any]:
    payload = build_payload(topology_json=topology_json, max_topology_age_sec=max_topology_age_sec)
    fresh_rows = cache_rows_from_payload(payload)
    payload = apply_last_good_cache_guard(
        payload,
        quote_cache_json=quote_cache_json,
        last_good_quote_cache_json=last_good_quote_cache_json,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") if isinstance(payload.get("rows"), list) else [],
        [
            "quote_key",
            "timestamp_utc",
            "icao",
            "city",
            "local_date",
            "side",
            "bucket_c",
            "bucket_label",
            "market_unit",
            "price",
            "yes_price",
            "no_price",
            "token_id",
            "yes_token_id",
            "no_token_id",
            "condition_id",
            "market_slug",
            "event_url",
            "liquidity",
            "volume",
        ],
    )
    cache_payload = {"generated_at_utc": payload.get("generated_at_utc"), "rows": payload.get("rows") or []}
    write_json(quote_cache_json, cache_payload)
    if fresh_rows:
        write_json(last_good_quote_cache_json, cache_payload)
    write_json(health_json, payload.get("health") if isinstance(payload.get("health"), Mapping) else {})
    return payload


def main() -> int:
    payload = run_polymarket_connection_hub()
    health = payload.get("health") if isinstance(payload.get("health"), Mapping) else {}
    print(
        "polymarket_connection_hub "
        f"status={health.get('status')} "
        f"quotes={health.get('quote_rows')} "
        f"open_child={health.get('open_child_markets')} "
        f"age_sec={health.get('topology_age_sec')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
