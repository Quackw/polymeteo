#!/usr/bin/env python3
"""Audit Polymarket connection channels and fallback safety.

Read-only: no orders and no live flags. This report checks whether the project
can see Polymarket through page discovery, Gamma API, known event slugs, CLOB
books, and the local hub/cache layer.
"""

from __future__ import annotations

import csv
import json
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Sequence

import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from market.project_polymarket_client import GAMMA_API_BASE  # noqa: E402
from project_paths import BASE_DIR, data_file  # noqa: E402
from core.project_runtime import fetch_text  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
TOPOLOGY_JSON = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.json"
HUB_JSON = ANALYSIS_DIR / "polymarket_connection_hub.json"
QUOTE_CACHE_JSON = data_file("polymarket_connection_quote_cache.json")
LAST_GOOD_QUOTE_CACHE_JSON = data_file("polymarket_connection_quote_cache.last_good.json")
OUTPUT_JSON = ANALYSIS_DIR / "polymarket_connection_booster_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "polymarket_connection_booster_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "polymarket_connection_booster_audit.csv"

WEATHER_PAGE_URL = "https://polymarket.com/weather/high-temperature"
CLOB_API_BASE = "https://clob.polymarket.com"
MAX_FALLBACK_PAPER_AGE_SEC = 15 * 60
MAX_FALLBACK_LIVE_AGE_SEC = 3 * 60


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


def age_seconds(value: Any, *, now: datetime) -> Optional[float]:
    parsed = parse_dt(value)
    if parsed is None:
        return None
    return max(0.0, (now - parsed).total_seconds())


def rows_from_payload(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def timed_fetch(
    name: str,
    url: str,
    *,
    fetcher: Callable[[str], Optional[str]],
    expected: Callable[[Optional[str]], bool],
) -> Dict[str, Any]:
    started = time.monotonic()
    error: Optional[str] = None
    raw: Optional[str] = None
    try:
        raw = fetcher(url)
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        error = f"{type(exc).__name__}: {exc}"
    latency_ms = round((time.monotonic() - started) * 1000.0, 2)
    ok = bool(error is None and expected(raw))
    return {
        "channel": name,
        "url": url,
        "ok": ok,
        "latency_ms": latency_ms,
        "bytes": len(raw.encode("utf-8")) if isinstance(raw, str) else 0,
        "error": error if error else (None if ok else "unexpected_or_empty_response"),
    }


def fetch_default(url: str) -> Optional[str]:
    accept = "text/html" if "polymarket.com/weather/high-temperature" in url else "application/json"
    return fetch_text(
        url,
        timeout=8,
        user_agent="PolymeteoConnectionBooster/1.0",
        accept=accept,
        retries=1,
        retry_delay=1,
        source="PolymarketConnectionBooster",
        log_failures=False,
    )


def first_event_slug(topology: Mapping[str, Any], quote_rows: Sequence[Mapping[str, Any]]) -> Optional[str]:
    for row in rows_from_payload(topology):
        slug = str(row.get("event_slug") or row.get("slug") or "").strip()
        if slug:
            return slug
    for row in quote_rows:
        slug = str(row.get("event_slug") or "").strip()
        if slug:
            return slug
    return None


def sample_tokens(quote_rows: Sequence[Mapping[str, Any]], limit: int = 3) -> list[str]:
    tokens: list[str] = []
    for row in quote_rows:
        token = str(row.get("token_id") or "").strip()
        if token and token not in tokens:
            tokens.append(token)
        if len(tokens) >= limit:
            break
    return tokens


def parse_book(raw: Optional[str]) -> tuple[bool, Optional[float], Optional[float]]:
    if not raw:
        return False, None, None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return False, None, None
    asks = data.get("asks") or (data.get("book") or {}).get("asks") or []
    bids = data.get("bids") or (data.get("book") or {}).get("bids") or []
    book_rows = asks if isinstance(asks, list) else []
    parsed: list[tuple[float, float]] = []
    for item in book_rows:
        if not isinstance(item, Mapping):
            continue
        try:
            price = float(item.get("price") or item.get("p"))
            size = float(item.get("size") or item.get("s"))
        except (TypeError, ValueError):
            continue
        parsed.append((price, size))
    best_ask = min((price for price, _size in parsed), default=None)
    depth = sum(price * size for price, size in parsed) if parsed else None
    return bool(parsed or bids), best_ask, depth


def clob_probe_rows(tokens: Sequence[str], *, fetcher: Callable[[str], Optional[str]]) -> list[Dict[str, Any]]:
    rows: list[Dict[str, Any]] = []
    for token in tokens:
        url = f"{CLOB_API_BASE}/book?token_id={urllib.parse.quote(token, safe='')}"
        started = time.monotonic()
        error: Optional[str] = None
        raw: Optional[str] = None
        try:
            raw = fetcher(url)
        except Exception as exc:  # pragma: no cover - defensive runtime guard
            error = f"{type(exc).__name__}: {exc}"
        latency_ms = round((time.monotonic() - started) * 1000.0, 2)
        ok, best_ask, depth = parse_book(raw)
        rows.append(
            {
                "channel": "clob_book",
                "token_id": token,
                "url": url,
                "ok": bool(error is None and ok),
                "latency_ms": latency_ms,
                "best_ask": best_ask,
                "depth_usd": round(depth, 4) if depth is not None else None,
                "bytes": len(raw.encode("utf-8")) if isinstance(raw, str) else 0,
                "error": error if error else (None if ok else "empty_or_unparseable_book"),
            }
        )
    return rows


def local_cache_status(
    *,
    topology: Mapping[str, Any],
    hub: Mapping[str, Any],
    quote_cache: Mapping[str, Any],
    last_good_quote_cache: Mapping[str, Any],
    generated_at_utc: str,
) -> Dict[str, Any]:
    now = parse_dt(generated_at_utc) or datetime.now(timezone.utc)
    topology_summary = topology.get("summary") if isinstance(topology.get("summary"), Mapping) else {}
    hub_health = hub.get("health") if isinstance(hub.get("health"), Mapping) else {}
    quote_rows = rows_from_payload(quote_cache)
    last_good_rows = rows_from_payload(last_good_quote_cache)
    fallback_age = age_seconds(hub_health.get("topology_last_good_generated_at_utc") or last_good_quote_cache.get("generated_at_utc"), now=now)
    return {
        "topology_generated_at_utc": topology.get("generated_at_utc"),
        "hub_generated_at_utc": hub.get("generated_at_utc"),
        "quote_cache_generated_at_utc": quote_cache.get("generated_at_utc"),
        "last_good_quote_cache_generated_at_utc": last_good_quote_cache.get("generated_at_utc"),
        "topology_last_good_used": bool(topology_summary.get("topology_last_good_used") or hub_health.get("topology_last_good_used")),
        "topology_last_good_source": topology_summary.get("topology_last_good_source"),
        "fallback_age_sec": round(fallback_age, 2) if fallback_age is not None else None,
        "hub_status": hub_health.get("status"),
        "hub_issues": hub_health.get("issues") or [],
        "quote_rows": len(quote_rows),
        "last_good_quote_rows": len(last_good_rows),
        "open_child_markets": hub_health.get("open_child_markets") or topology_summary.get("open_child_markets"),
        "tokenized_child_markets": hub_health.get("tokenized_child_markets") or topology_summary.get("tokenized_child_markets"),
    }


def verdict(*, channel_rows: Sequence[Mapping[str, Any]], clob_rows: Sequence[Mapping[str, Any]], cache: Mapping[str, Any]) -> Dict[str, Any]:
    direct_ok = any(row.get("ok") for row in channel_rows)
    clob_ok = any(row.get("ok") for row in clob_rows)
    quote_rows = int(cache.get("quote_rows") or 0)
    open_child = int(cache.get("open_child_markets") or 0)
    fallback_used = bool(cache.get("topology_last_good_used"))
    fallback_age = cache.get("fallback_age_sec")
    fallback_age_float = float(fallback_age) if fallback_age is not None else None

    if direct_ok and clob_ok and quote_rows and open_child and not fallback_used:
        trust = "direct_fresh"
        paper = "ok"
        live = "review_allowed"
        reason = "direct discovery and CLOB are available"
    elif quote_rows and open_child and fallback_used and (fallback_age_float is None or fallback_age_float <= MAX_FALLBACK_PAPER_AGE_SEC):
        trust = "fallback_visible"
        paper = "ok"
        live = "blocked_until_direct_fresh" if fallback_age_float is None or fallback_age_float > MAX_FALLBACK_LIVE_AGE_SEC else "manual_review_only"
        reason = "market remains visible through fallback, but direct discovery is degraded"
    elif quote_rows:
        trust = "quote_cache_only"
        paper = "shadow_only"
        live = "blocked"
        reason = "quote cache exists but topology/open child confidence is weak or stale"
    else:
        trust = "blind"
        paper = "blocked"
        live = "blocked"
        reason = "no usable Polymarket cache"
    return {
        "trust_level": trust,
        "paper_permission": paper,
        "live_permission": live,
        "reason": reason,
        "direct_channel_ok": direct_ok,
        "clob_ok": clob_ok,
    }


def build_payload(
    *,
    fetcher: Callable[[str], Optional[str]] = fetch_default,
    topology_json: Path = TOPOLOGY_JSON,
    hub_json: Path = HUB_JSON,
    quote_cache_json: Path = QUOTE_CACHE_JSON,
    last_good_quote_cache_json: Path = LAST_GOOD_QUOTE_CACHE_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    topology = read_json(topology_json, {})
    hub = read_json(hub_json, {})
    quote_cache = read_json(quote_cache_json, {})
    last_good_quote_cache = read_json(last_good_quote_cache_json, {})
    quote_rows = rows_from_payload(quote_cache) or rows_from_payload(last_good_quote_cache)
    slug = first_event_slug(topology if isinstance(topology, Mapping) else {}, quote_rows)
    channel_rows = [
        timed_fetch("weather_page", WEATHER_PAGE_URL, fetcher=fetcher, expected=lambda raw: bool(raw and "highest-temperature" in raw)),
        timed_fetch(
            "gamma_events_weather",
            f"{GAMMA_API_BASE}/events?active=true&closed=false&limit=20&tag=weather",
            fetcher=fetcher,
            expected=lambda raw: bool(raw and ("highest" in raw.lower() or "temperature" in raw.lower())),
        ),
    ]
    if slug:
        channel_rows.append(
            timed_fetch(
                "gamma_event_slug",
                f"{GAMMA_API_BASE}/events/slug/{urllib.parse.quote(slug, safe='')}",
                fetcher=fetcher,
                expected=lambda raw: bool(raw and slug in raw),
            )
        )
    clob_rows = clob_probe_rows(sample_tokens(quote_rows), fetcher=fetcher)
    cache = local_cache_status(
        topology=topology if isinstance(topology, Mapping) else {},
        hub=hub if isinstance(hub, Mapping) else {},
        quote_cache=quote_cache if isinstance(quote_cache, Mapping) else {},
        last_good_quote_cache=last_good_quote_cache if isinstance(last_good_quote_cache, Mapping) else {},
        generated_at_utc=generated,
    )
    v = verdict(channel_rows=channel_rows, clob_rows=clob_rows, cache=cache)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "polymarket_connection_booster_audit",
        "read_only": True,
        "source_paths": {
            "topology": str(topology_json),
            "hub": str(hub_json),
            "quote_cache": str(quote_cache_json),
            "last_good_quote_cache": str(last_good_quote_cache_json),
        },
        "summary": {
            **v,
            "quote_rows": cache.get("quote_rows"),
            "open_child_markets": cache.get("open_child_markets"),
            "tokenized_child_markets": cache.get("tokenized_child_markets"),
            "topology_last_good_used": cache.get("topology_last_good_used"),
            "fallback_age_sec": cache.get("fallback_age_sec"),
            "channel_ok": sum(1 for row in channel_rows if row.get("ok")),
            "clob_ok": sum(1 for row in clob_rows if row.get("ok")),
        },
        "cache_status": cache,
        "channel_rows": channel_rows,
        "clob_rows": clob_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    cache = payload.get("cache_status") if isinstance(payload.get("cache_status"), Mapping) else {}
    lines = [
        "# Polymarket Connection Booster Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only connection diagnostics**. No orders, no live flags.",
        "",
        "## Verdict",
        "",
        f"- Trust level: **{summary.get('trust_level')}**",
        f"- Paper permission: **{summary.get('paper_permission')}**",
        f"- Live permission: **{summary.get('live_permission')}**",
        f"- Reason: {summary.get('reason')}",
        f"- Channels OK: **{summary.get('channel_ok')}**",
        f"- CLOB probes OK: **{summary.get('clob_ok')}**",
        f"- Quote rows: **{summary.get('quote_rows')}**",
        f"- Open child markets: **{summary.get('open_child_markets')}**",
        f"- Last-good topology used: **{summary.get('topology_last_good_used')}**",
        f"- Fallback age sec: **{summary.get('fallback_age_sec')}**",
        "",
        "## Local Cache",
        "",
        f"- Hub status: **{cache.get('hub_status')}**",
        f"- Hub issues: `{cache.get('hub_issues')}`",
        f"- Topology source: **{cache.get('topology_last_good_source')}**",
        "",
        "## Channels",
        "",
        "| Channel | OK | Latency ms | Bytes | Error |",
        "|---|---:|---:|---:|---|",
    ]
    for row in payload.get("channel_rows") or []:
        lines.append(f"| {row.get('channel')} | {row.get('ok')} | {row.get('latency_ms')} | {row.get('bytes')} | {row.get('error')} |")
    lines.extend(
        [
            "",
            "## CLOB Books",
            "",
            "| Token | OK | Latency ms | Best ask | Depth | Error |",
            "|---|---:|---:|---:|---:|---|",
        ]
    )
    for row in payload.get("clob_rows") or []:
        token = str(row.get("token_id") or "")
        lines.append(
            f"| `{token[:12]}...` | {row.get('ok')} | {row.get('latency_ms')} | "
            f"{row.get('best_ask')} | {row.get('depth_usd')} | {row.get('error')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for row in payload.get("channel_rows") or []:
        rows.append({**dict(row), "token_id": "", "best_ask": "", "depth_usd": ""})
    for row in payload.get("clob_rows") or []:
        rows.append(dict(row))
    fields = ["channel", "ok", "latency_ms", "bytes", "token_id", "best_ask", "depth_usd", "error", "url"]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def run_polymarket_connection_booster_audit(
    *,
    fetcher: Callable[[str], Optional[str]] = fetch_default,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(fetcher=fetcher)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload)
    return payload


def main() -> int:
    payload = run_polymarket_connection_booster_audit()
    summary = payload.get("summary") or {}
    print(
        "polymarket_connection_booster_audit "
        f"trust={summary.get('trust_level')} "
        f"paper={summary.get('paper_permission')} "
        f"live={summary.get('live_permission')} "
        f"channels_ok={summary.get('channel_ok')} "
        f"clob_ok={summary.get('clob_ok')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
