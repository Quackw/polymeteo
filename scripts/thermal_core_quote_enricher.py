#!/usr/bin/env python3
"""Attach fresh Polymarket quotes to thermal-core candidates.

Read-only. Fetches Gamma/CLOB data for candidates produced by
thermal_core_candidate_generator and marks which ones are reviewable.
It does not place orders and does not change live flags.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from project_paths import runtime_file  # noqa: E402
from scripts.quant_intel.liquidity_profiler import CITY_SLUGS, fetch_live_market_quote, safe_float  # noqa: E402


INPUT_JSON = BASE_DIR / "reports" / "analysis" / "thermal_core_candidate_generator.json"
RUNTIME_TRADE_FEED_JSON = runtime_file("polytrade_signals.json")
TOPOLOGY_JSON = BASE_DIR / "reports" / "analysis" / "polymarket_weather_topology_watchdog.json"
CONNECTION_QUOTE_CACHE_JSON = data_file("polymarket_connection_quote_cache.json")
CONNECTION_HUB_REPORT_JSON = BASE_DIR / "reports" / "analysis" / "polymarket_connection_hub.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "thermal_core_quote_enricher.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "thermal_core_quote_enricher.md"
def env_int(name: str, default: int) -> int:
    try:
        parsed = int(str(os.getenv(name, "")).strip())
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


DEFAULT_MAX_ROWS = env_int("POLYMETEO_THERMAL_CORE_QUOTE_MAX_ROWS", 48)
OK_QUOTE_STATUSES = {"ok", "runtime_live_odds", "connection_hub_quote_cache"}
MAX_NO_REVIEW_PRICE = 0.55
MAX_YES_REVIEW_PRICE = 0.35
MAX_CONFIRMED_LAG_REVIEW_PRICE = 0.35
MAX_YES_LADDER_HOT_REVIEW_PRICE = 0.55
MAX_FAST_WARM_TOUCH_ENTRY_PRICE = 0.12
MIN_FAST_WARM_60M_RATE_C_H = 3.0
MIN_PRICE = 0.01
UPPER_NO_SHAPE_TARGET_YES_CONFLICT = 0.85
UPPER_NO_SHAPE_ACTUAL_YES_CONFLICT = 0.50
UPPER_NO_SHAPE_ISOLATED_TARGET_YES = 0.85
UPPER_NO_SHAPE_LOW_NEIGHBOR_YES = 0.05
UPPER_NO_SHAPE_NEIGHBOR_CLIFF = 0.75

QuoteFetcher = Callable[..., Awaitable[Any]]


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


def quote_field(quote: Any, name: str) -> Any:
    return quote.get(name) if isinstance(quote, Mapping) else getattr(quote, name, None)


def quote_error(quote: Any) -> Optional[str]:
    value = quote_field(quote, "error")
    return str(value) if value else None


def quote_ok(quote: Any) -> bool:
    return bool(quote_field(quote, "ok")) or str(quote_field(quote, "status") or "") in {
        "ok",
        "runtime_live_odds",
    }


def quote_as_dict(quote: Any) -> Dict[str, Any]:
    if isinstance(quote, Mapping):
        return dict(quote)
    fields = (
        "ok",
        "status",
        "event_url",
        "condition_id",
        "yes_token_id",
        "no_token_id",
        "best_yes_ask",
        "best_no_ask",
        "yes_price",
        "no_price",
        "source",
        "error",
        "topology_error",
        "updated_at_utc",
        "liquidity",
        "pool_size",
        "no_pool_size",
    )
    return {field: quote_field(quote, field) for field in fields if quote_field(quote, field) is not None}


def bucket_label_matches(label: Any, bucket: Any) -> bool:
    bucket_value = safe_float(bucket)
    if bucket_value is None:
        return False
    text = str(label or "").strip().lower()
    text = (
        text.replace("°f", "")
        .replace("°c", "")
        .replace("degrees", "")
        .replace("degree", "")
        .replace("fahrenheit", "")
        .replace("celsius", "")
        .replace(" ", "")
    )
    text = text.replace("orhigher", "+").replace("orabove", "+").replace("andhigher", "+")
    if not text:
        return False
    try:
        if text.startswith(("≥", ">=")):
            return bucket_value >= float(text.lstrip("≥>="))
        if text.endswith("+"):
            return bucket_value >= float(text.rstrip("+"))
        if text.startswith(("≤", "<=")):
            return bucket_value <= float(text.lstrip("≤<="))
        if "-" in text:
            low, high = text.split("-", 1)
            return float(low) <= bucket_value <= float(high)
        return round(float(text)) == round(bucket_value)
    except (TypeError, ValueError):
        return False


def topology_token_match(
    candidate: Mapping[str, Any],
    *,
    topology_path: Path = TOPOLOGY_JSON,
) -> tuple[Optional[Dict[str, Any]], str]:
    payload = read_json(topology_path, {})
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    if not rows:
        return None, "topology_report_missing_or_empty"
    icao = str(candidate.get("icao") or "").strip().upper()
    local_date = str(candidate.get("local_date") or "").strip()
    matched_rows: list[Mapping[str, Any]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if icao and str(row.get("icao") or "").strip().upper() != icao:
            continue
        if local_date and str(row.get("local_date") or "").strip() != local_date:
            continue
        matched_rows.append(row)
    if not matched_rows:
        return None, "topology_row_not_found"
    saw_fetch_failed = any("fetch_failed" in {str(item) for item in (row.get("issues") or [])} for row in matched_rows)
    saw_children = False
    saw_bucket = False
    for row in matched_rows:
        children = row.get("child_markets") if isinstance(row.get("child_markets"), list) else []
        if children:
            saw_children = True
        for child in children:
            if not isinstance(child, Mapping):
                continue
            labels = (
                child.get("label"),
                child.get("raw_title"),
                child.get("question"),
                child.get("slug"),
            )
            if not any(bucket_label_matches(label, candidate.get("bucket_c")) for label in labels):
                continue
            saw_bucket = True
            yes_token = child.get("yes_token_id")
            no_token = child.get("no_token_id")
            if not yes_token or not no_token:
                return None, "topology_child_tokens_missing"
            return (
                {
                    "event_url": f"https://polymarket.com/event/{row.get('event_slug') or row.get('slug')}",
                    "condition_id": child.get("condition_id"),
                    "yes_token_id": yes_token,
                    "no_token_id": no_token,
                    "yes_price": child.get("yes_price"),
                    "no_price": child.get("no_price"),
                    "liquidity": child.get("liquidity"),
                    "source": "topology_watchdog_tokens",
                    "token_bridge_label": child.get("label") or child.get("raw_title"),
                    "token_bridge_market_slug": child.get("slug"),
                },
                "attached",
            )
    if saw_bucket:
        return None, "topology_child_tokens_missing"
    if saw_children:
        return None, "topology_bucket_not_found"
    if saw_fetch_failed:
        return None, "topology_fetch_failed"
    return None, "topology_child_markets_missing"


def connection_hub_token_match(
    candidate: Mapping[str, Any],
    *,
    quote_cache_path: Path = CONNECTION_QUOTE_CACHE_JSON,
) -> tuple[Optional[Dict[str, Any]], str]:
    payload = read_json(quote_cache_path, {})
    if not isinstance(payload.get("rows"), list) or not payload.get("rows"):
        payload = read_json(CONNECTION_HUB_REPORT_JSON, {})
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    if not rows:
        return None, "connection_hub_quote_cache_missing_or_empty"
    icao = str(candidate.get("icao") or "").strip().upper()
    local_date = str(candidate.get("local_date") or "").strip()
    bucket = candidate.get("bucket_c")
    matched = [
        row
        for row in rows
        if isinstance(row, Mapping)
        and str(row.get("icao") or "").strip().upper() == icao
        and str(row.get("local_date") or "").strip() == local_date
        and bucket_label_matches(row.get("bucket_c"), bucket)
    ]
    if not matched:
        return None, "connection_hub_quote_not_found"
    yes = next((row for row in matched if str(row.get("side") or "").upper() == "YES"), None)
    no = next((row for row in matched if str(row.get("side") or "").upper() == "NO"), None)
    if not yes or not no:
        return None, "connection_hub_side_quote_missing"
    yes_token = yes.get("yes_token_id") or yes.get("token_id")
    no_token = no.get("no_token_id") or no.get("token_id")
    if not yes_token or not no_token:
        return None, "connection_hub_tokens_missing"
    return (
        {
            "event_url": yes.get("event_url") or no.get("event_url"),
            "condition_id": yes.get("condition_id") or no.get("condition_id"),
            "yes_token_id": yes_token,
            "no_token_id": no_token,
            "yes_price": yes.get("yes_price") if yes.get("yes_price") is not None else yes.get("price"),
            "no_price": no.get("no_price") if no.get("no_price") is not None else no.get("price"),
            "liquidity": yes.get("liquidity") or no.get("liquidity"),
            "source": "polymarket_connection_hub",
            "token_bridge_label": yes.get("bucket_c"),
            "token_bridge_market_slug": yes.get("market_slug") or no.get("market_slug"),
        },
        "attached",
    )


def connection_hub_quote(
    candidate: Mapping[str, Any],
    *,
    quote_cache_path: Path = CONNECTION_QUOTE_CACHE_JSON,
) -> Optional[Dict[str, Any]]:
    match, status = connection_hub_token_match(candidate, quote_cache_path=quote_cache_path)
    if not match:
        return None
    return {
        "ok": True,
        "status": "connection_hub_quote_cache",
        "event_url": match.get("event_url"),
        "condition_id": match.get("condition_id"),
        "yes_token_id": match.get("yes_token_id"),
        "no_token_id": match.get("no_token_id"),
        "best_yes_ask": match.get("yes_price"),
        "best_no_ask": match.get("no_price"),
        "yes_price": match.get("yes_price"),
        "no_price": match.get("no_price"),
        "liquidity": match.get("liquidity"),
        "source": match.get("source"),
        "token_bridge_status": "attached",
        "token_bridge_source": match.get("source"),
        "token_bridge_label": match.get("token_bridge_label"),
        "token_bridge_market_slug": match.get("token_bridge_market_slug"),
        "topology_error": status,
    }


def side_price(row: Mapping[str, Any], side: str) -> Optional[float]:
    normalized = side.upper()
    if normalized == "YES":
        price = safe_float(row.get("yes_price"))
        return price if price is not None else safe_float(row.get("price"))
    if normalized == "NO":
        price = safe_float(row.get("no_price"))
        return price if price is not None else safe_float(row.get("price"))
    return None


def bucket_quote_shape(
    candidate: Mapping[str, Any],
    *,
    quote_cache_path: Path = CONNECTION_QUOTE_CACHE_JSON,
) -> Dict[str, Any]:
    payload = read_json(quote_cache_path, {})
    if not isinstance(payload.get("rows"), list) or not payload.get("rows"):
        payload = read_json(CONNECTION_HUB_REPORT_JSON, {})
    cache_rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    icao = str(candidate.get("icao") or "").strip().upper()
    local_date = str(candidate.get("local_date") or "").strip()
    target_bucket = safe_float(candidate.get("bucket_c"))
    actual_bucket = safe_float(candidate.get("actual_market_bucket"))
    if target_bucket is None:
        return {"market_shape_status": "missing_target_bucket"}
    bucket_rows: dict[float, Mapping[str, Any]] = {}
    for row in cache_rows:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("icao") or "").strip().upper() != icao:
            continue
        if str(row.get("local_date") or "").strip() != local_date:
            continue
        if str(row.get("side") or "").upper() != "YES":
            continue
        bucket = safe_float(row.get("bucket_c"))
        if bucket is None:
            continue
        bucket_rows[round(bucket, 6)] = row
    if not bucket_rows:
        return {"market_shape_status": "missing_city_date_quote_ladder"}

    buckets = sorted(bucket_rows)
    target_key = next((bucket for bucket in buckets if bucket_label_matches(bucket, target_bucket)), None)
    actual_key = (
        next((bucket for bucket in buckets if bucket_label_matches(bucket, actual_bucket)), None)
        if actual_bucket is not None
        else None
    )
    lower_key = max((bucket for bucket in buckets if bucket < target_bucket), default=None)
    upper_key = min((bucket for bucket in buckets if bucket > target_bucket), default=None)
    target_row = bucket_rows.get(target_key) if target_key is not None else None
    actual_row = bucket_rows.get(actual_key) if actual_key is not None else None
    lower_row = bucket_rows.get(lower_key) if lower_key is not None else None
    upper_row = bucket_rows.get(upper_key) if upper_key is not None else None

    return {
        "market_shape_status": "ok" if target_row else "missing_target_bucket_quote",
        "market_shape_bucket_count": len(buckets),
        "market_shape_actual_bucket": actual_bucket,
        "market_shape_target_bucket": target_bucket,
        "market_shape_target_yes": side_price(target_row, "YES") if target_row else None,
        "market_shape_target_no": side_price(target_row, "NO") if target_row else None,
        "market_shape_actual_yes": side_price(actual_row, "YES") if actual_row else None,
        "market_shape_lower_bucket": lower_key,
        "market_shape_lower_yes": side_price(lower_row, "YES") if lower_row else None,
        "market_shape_upper_bucket": upper_key,
        "market_shape_upper_yes": side_price(upper_row, "YES") if upper_row else None,
    }


def upper_no_market_shape_blocker(candidate: Mapping[str, Any], shape: Mapping[str, Any]) -> Optional[str]:
    if str(candidate.get("side") or "").upper() != "NO":
        return None
    if str(candidate.get("thermal_core_label") or "") != "post_peak_upper_NO":
        return None
    if shape.get("market_shape_status") != "ok":
        return None
    target_bucket = safe_float(shape.get("market_shape_target_bucket"))
    actual_bucket = safe_float(shape.get("market_shape_actual_bucket"))
    target_yes = safe_float(shape.get("market_shape_target_yes"))
    actual_yes = safe_float(shape.get("market_shape_actual_yes"))
    lower_yes = safe_float(shape.get("market_shape_lower_yes"))
    upper_yes = safe_float(shape.get("market_shape_upper_yes"))
    if target_bucket is None or actual_bucket is None or target_yes is None:
        return None
    gap = target_bucket - actual_bucket
    if gap <= 0:
        return "upper_no_target_not_above_actual_bucket"
    if gap >= 2 and actual_yes is not None:
        if target_yes >= UPPER_NO_SHAPE_TARGET_YES_CONFLICT and actual_yes >= UPPER_NO_SHAPE_ACTUAL_YES_CONFLICT:
            return f"upper_no_market_shape_conflict:target_yes={target_yes:.3f},actual_yes={actual_yes:.3f},gap={gap:g}"
    if target_yes >= UPPER_NO_SHAPE_ISOLATED_TARGET_YES:
        if lower_yes is not None and target_yes - lower_yes >= UPPER_NO_SHAPE_NEIGHBOR_CLIFF:
            return f"upper_no_neighbor_cliff:lower_yes={lower_yes:.3f},target_yes={target_yes:.3f}"
        if (
            lower_yes is not None
            and upper_yes is not None
            and lower_yes <= UPPER_NO_SHAPE_LOW_NEIGHBOR_YES
            and upper_yes <= UPPER_NO_SHAPE_LOW_NEIGHBOR_YES
        ):
            return f"upper_no_isolated_target_spike:lower_yes={lower_yes:.3f},target_yes={target_yes:.3f},upper_yes={upper_yes:.3f}"
    return None


def attach_topology_tokens(
    candidate: Mapping[str, Any],
    quote: Any,
    *,
    topology_path: Path = TOPOLOGY_JSON,
    connection_quote_cache_path: Path = CONNECTION_QUOTE_CACHE_JSON,
) -> Dict[str, Any]:
    data = quote_as_dict(quote)
    if data.get("yes_token_id") and data.get("no_token_id"):
        data.setdefault("token_bridge_status", "quote_tokens_present")
        return data
    match, status = connection_hub_token_match(candidate, quote_cache_path=connection_quote_cache_path)
    if not match:
        match, status = topology_token_match(candidate, topology_path=topology_path)
    if not match:
        data["token_bridge_status"] = "missing"
        data["token_bridge_error"] = status
        data["topology_error"] = status
        return data
    for key in ("event_url", "condition_id", "yes_token_id", "no_token_id", "liquidity"):
        if not data.get(key) and match.get(key) is not None:
            data[key] = match.get(key)
    if data.get("yes_price") is None and data.get("best_yes_ask") is None and match.get("yes_price") is not None:
        data["yes_price"] = match.get("yes_price")
    if data.get("no_price") is None and data.get("best_no_ask") is None and match.get("no_price") is not None:
        data["no_price"] = match.get("no_price")
    data["token_bridge_status"] = "attached"
    data["token_bridge_source"] = match.get("source")
    data["token_bridge_label"] = match.get("token_bridge_label")
    data["token_bridge_market_slug"] = match.get("token_bridge_market_slug")
    source = str(data.get("source") or "")
    if "topology_watchdog_tokens" not in source:
        data["source"] = f"{source}+topology_watchdog_tokens" if source else "topology_watchdog_tokens"
    return data


def runtime_live_odds_quote(
    candidate: Mapping[str, Any],
    *,
    runtime_path: Path = RUNTIME_TRADE_FEED_JSON,
    fallback_error: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    payload = read_json(runtime_path, {})
    rows = payload.get("cities") if isinstance(payload.get("cities"), list) else []
    icao = str(candidate.get("icao") or "").upper()
    for city in rows:
        if str(city.get("icao") or "").upper() != icao:
            continue
        live_odds = city.get("live_odds") if isinstance(city.get("live_odds"), Mapping) else {}
        for label, yes_price in live_odds.items():
            yes = safe_float(yes_price)
            if yes is None or not bucket_label_matches(label, candidate.get("bucket_c")):
                continue
            return {
                "ok": True,
                "status": "runtime_live_odds",
                "event_url": candidate.get("polymarket_url"),
                "yes_token_id": None,
                "no_token_id": None,
                "best_yes_ask": round(yes, 6),
                "best_no_ask": round(max(0.0, 1.0 - yes), 6),
                "yes_price": round(yes, 6),
                "no_price": round(max(0.0, 1.0 - yes), 6),
                "source": "runtime_polytrade_signals_live_odds",
                "topology_error": fallback_error,
                "updated_at_utc": city.get("updated_at_utc") or payload.get("generated_at_utc"),
            }
    return None


def price_for_side(candidate: Mapping[str, Any], quote: Any) -> Optional[float]:
    side = str(candidate.get("side") or "").upper()
    if side == "NO":
        price = safe_float(quote_field(quote, "best_no_ask"))
        if price is None:
            price = safe_float(quote_field(quote, "no_price"))
    else:
        price = safe_float(quote_field(quote, "best_yes_ask"))
        if price is None:
            price = safe_float(quote_field(quote, "yes_price"))
    if price is not None and 0.0 < price < 1.0:
        return round(price, 6)
    return None


def review_gate(candidate: Mapping[str, Any], price: Optional[float], quote: Any) -> tuple[bool, str]:
    side = str(candidate.get("side") or "").upper()
    label = str(candidate.get("thermal_core_label") or "")
    if not quote_ok(quote):
        return False, quote_error(quote) or "quote_unavailable"
    if not quote_field(quote, "yes_token_id") or not quote_field(quote, "no_token_id"):
        topology_error = quote_field(quote, "topology_error")
        return False, f"missing_token_id:{topology_error}" if topology_error else "missing_token_id"
    if price is None:
        return False, "missing_fresh_side_price"
    if price < MIN_PRICE:
        return False, f"price_below_tick:{price:.3f}<{MIN_PRICE:.3f}"
    candidate_side_price = safe_float(candidate.get("candidate_side_price"))
    if candidate_side_price is None:
        candidate_side_price = safe_float(candidate.get("price"))

    def above_cap_reason(prefix: str, cap: float) -> str:
        reason = f"{prefix}:{price:.3f}>{cap:.3f}"
        if candidate_side_price is not None and candidate_side_price <= cap:
            reason += f";market_repriced_before_review:{candidate_side_price:.3f}->{price:.3f}"
        return reason

    if side == "NO":
        if label not in {"post_peak_upper_NO", "pre_peak_stall_upper_NO"}:
            return False, f"no_label_not_live_reviewable:{label}"
        if price > MAX_NO_REVIEW_PRICE:
            return False, above_cap_reason("no_price_above_review_cap", MAX_NO_REVIEW_PRICE)
        if label == "pre_peak_stall_upper_NO":
            return True, "fresh_pre_peak_stall_upper_no_shadow_review"
        return True, "fresh_post_peak_upper_no_review"
    if side == "YES":
        if label == "fast_warm_breakout":
            warm60 = safe_float(candidate.get("thermal_core_warm_rate_60m_c_h")) or 0.0
            current_bucket = safe_float(candidate.get("current_market_bucket"))
            bucket = safe_float(candidate.get("bucket_c"))
            thermal_class = str(candidate.get("thermal_core_class") or "")
            if "post_peak_stall" in thermal_class:
                return False, "yes_fast_warm_touch_blocked_post_peak_stall"
            if warm60 < MIN_FAST_WARM_60M_RATE_C_H:
                return False, f"yes_fast_warm_touch_warm_rate_low:{warm60:.3f}"
            if current_bucket is not None and bucket is not None and bucket > current_bucket + 1.05:
                return False, "yes_fast_warm_touch_not_next_bucket"
            if price <= MAX_FAST_WARM_TOUCH_ENTRY_PRICE:
                return True, "fresh_fast_warm_touch_exit_review"
            return False, (
                above_cap_reason("yes_fast_warm_touch_price_above_cap", MAX_FAST_WARM_TOUCH_ENTRY_PRICE)
            )
        if label in {"confirmed_bucket_lag", "printed_bucket_market_lag"}:
            actual_bucket = safe_float(candidate.get("actual_market_bucket"))
            current_bucket = safe_float(candidate.get("current_market_bucket"))
            bucket = safe_float(candidate.get("bucket_c"))
            upper_yes = safe_float(candidate.get("thermal_core_upper_neighbor_yes_probability"))
            lower_yes = safe_float(candidate.get("thermal_core_lower_neighbor_yes_probability"))
            if bucket is None or actual_bucket is None or round(bucket) != round(actual_bucket):
                return False, "confirmed_lag_actual_bucket_not_printed"
            if current_bucket is not None and round(current_bucket) < round(bucket):
                return False, "confirmed_lag_current_bucket_below_target"
            upper_overpriced = upper_yes is not None and upper_yes >= 0.20
            lower_overpriced = lower_yes is not None and lower_yes >= 0.60
            if label == "confirmed_bucket_lag" and not (upper_overpriced or lower_overpriced):
                return False, "confirmed_lag_missing_overpriced_neighbor"
            if price <= MAX_CONFIRMED_LAG_REVIEW_PRICE:
                if label == "printed_bucket_market_lag":
                    return True, "fresh_printed_bucket_market_lag_review"
                return True, "fresh_confirmed_bucket_lag_review"
            return False, above_cap_reason(f"{label}_yes_price_above_review_cap", MAX_CONFIRMED_LAG_REVIEW_PRICE)
        if label == "yes_ladder_hot":
            actual_bucket = safe_float(candidate.get("actual_market_bucket"))
            current_bucket = safe_float(candidate.get("current_market_bucket"))
            bucket = safe_float(candidate.get("bucket_c"))
            if bucket is None or actual_bucket is None or round(bucket) != round(actual_bucket):
                return False, "yes_ladder_hot_bucket_not_printed"
            if current_bucket is None or round(current_bucket) < round(bucket):
                return False, "yes_ladder_hot_current_bucket_below_target"
            if price <= MAX_YES_LADDER_HOT_REVIEW_PRICE:
                return True, "fresh_yes_ladder_hot_review"
            return False, above_cap_reason("yes_ladder_hot_price_above_review_cap", MAX_YES_LADDER_HOT_REVIEW_PRICE)
        # Other YES branches still require closeout proof; keep as priority shadow.
        if price > MAX_YES_REVIEW_PRICE:
            return False, above_cap_reason("yes_price_above_shadow_cap", MAX_YES_REVIEW_PRICE)
        return False, f"yes_{label}_shadow_only"
    return False, f"side_not_reviewable:{side or 'missing'}"


async def enrich_candidates(
    candidates: Sequence[Mapping[str, Any]],
    *,
    max_rows: int = DEFAULT_MAX_ROWS,
    quote_fetcher: QuoteFetcher = fetch_live_market_quote,
    runtime_json: Path = RUNTIME_TRADE_FEED_JSON,
    topology_json: Path = TOPOLOGY_JSON,
    connection_quote_cache_json: Path = CONNECTION_QUOTE_CACHE_JSON,
) -> List[Dict[str, Any]]:
    enriched: List[Dict[str, Any]] = []
    for source in candidates[:max_rows]:
        row = dict(source)
        icao = str(row.get("icao") or "").upper()
        city_slug = CITY_SLUGS.get(icao)
        if not city_slug:
            row.update(
                {
                    "quote_status": "unavailable",
                    "quote_error": f"missing_city_slug:{icao}",
                    "fresh_price": None,
                    "scanner_live_eligible": False,
                    "scanner_block_reason": f"missing_city_slug:{icao}",
                }
            )
            enriched.append(row)
            continue
        try:
            quote = await quote_fetcher(
                icao=icao,
                city_slug=city_slug,
                target_local_date=row.get("local_date"),
                target_strike=row.get("bucket_c"),
                market_kind="tmax",
            )
        except Exception as exc:  # pragma: no cover - network guard.
            quote = runtime_live_odds_quote(row, runtime_path=runtime_json) or {
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
            }
        fallback_error = quote_error(quote)
        if not quote_ok(quote) or price_for_side(row, quote) is None:
            quote = (
                connection_hub_quote(row, quote_cache_path=connection_quote_cache_json)
                or runtime_live_odds_quote(row, runtime_path=runtime_json, fallback_error=fallback_error)
                or quote
            )
        quote = attach_topology_tokens(row, quote, topology_path=topology_json, connection_quote_cache_path=connection_quote_cache_json)
        price = price_for_side(row, quote)
        reviewable, reason = review_gate(row, price, quote)
        market_shape = bucket_quote_shape(row, quote_cache_path=connection_quote_cache_json)
        market_shape_blocker = upper_no_market_shape_blocker(row, market_shape)
        if market_shape_blocker:
            reviewable = False
            reason = market_shape_blocker
        row.update(
            {
                "quote_status": quote_field(quote, "status"),
                "quote_error": quote_error(quote),
                "quote_updated_at_utc": quote_field(quote, "updated_at_utc"),
                "polymarket_url": quote_field(quote, "event_url") or row.get("polymarket_url"),
                "condition_id": quote_field(quote, "condition_id"),
                "yes_token_id": quote_field(quote, "yes_token_id"),
                "no_token_id": quote_field(quote, "no_token_id"),
                "fresh_yes_price": quote_field(quote, "best_yes_ask") or quote_field(quote, "yes_price"),
                "fresh_no_price": quote_field(quote, "best_no_ask") or quote_field(quote, "no_price"),
                "fresh_price": price,
                "candidate_side_price": row.get("candidate_side_price"),
                "candidate_yes_price": row.get("candidate_yes_price"),
                "candidate_no_price": row.get("candidate_no_price"),
                "candidate_market_price_timestamp_utc": row.get("candidate_market_price_timestamp_utc"),
                "price": price if price is not None else row.get("price"),
                "yes_probability": (
                    quote_field(quote, "best_yes_ask")
                    or quote_field(quote, "yes_price")
                    or row.get("yes_probability")
                ),
                "no_price": (
                    quote_field(quote, "best_no_ask")
                    or quote_field(quote, "no_price")
                    or row.get("no_price")
                ),
                "liquidity": quote_field(quote, "liquidity"),
                "pool_size": quote_field(quote, "pool_size"),
                "no_pool_size": quote_field(quote, "no_pool_size"),
                "quote_source": quote_field(quote, "source"),
                "token_bridge_status": quote_field(quote, "token_bridge_status"),
                "token_bridge_error": quote_field(quote, "token_bridge_error"),
                "token_bridge_label": quote_field(quote, "token_bridge_label"),
                "token_bridge_market_slug": quote_field(quote, "token_bridge_market_slug"),
                "scanner_live_eligible": False,
                "thermal_core_review_eligible": reviewable,
                "thermal_core_review_reason": reason,
                "scanner_block_reason": (
                    "thermal_core_requires_manual_live_promotion"
                    if reviewable
                    else reason
                ),
                **market_shape,
                "market_shape_blocker": market_shape_blocker,
                "source": "thermal_core_quote_enricher",
            }
        )
        enriched.append(row)
    return enriched


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    return {
        "rows": len(rows),
        "review_eligible": sum(1 for row in rows if row.get("thermal_core_review_eligible")),
        "by_label": {
            label: sum(1 for row in rows if row.get("thermal_core_label") == label)
            for label in sorted({str(row.get("thermal_core_label") or "unknown") for row in rows})
        },
        "by_side": {
            side: sum(1 for row in rows if row.get("side") == side)
            for side in sorted({str(row.get("side") or "unknown") for row in rows})
        },
        "quote_errors": sum(
            1
            for row in rows
            if row.get("quote_error") or row.get("quote_status") not in OK_QUOTE_STATUSES
        ),
        "token_bridge_attached": sum(1 for row in rows if row.get("token_bridge_status") == "attached"),
        "missing_token_id": sum(1 for row in rows if "missing_token_id" in str(row.get("thermal_core_review_reason") or "")),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    lines = [
        "# Thermal Core Quote Enricher",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only quote/review enrichment**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Rows: **{payload.get('summary', {}).get('rows')}**",
        f"- Review eligible: **{payload.get('summary', {}).get('review_eligible')}**",
        f"- By label: `{payload.get('summary', {}).get('by_label')}`",
        "",
        "| Review | Class | Side | City | Bucket | Fresh price | YES | NO | Reason |",
        "|---|---|---|---|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('thermal_core_review_eligible')} | {row.get('thermal_core_label')} | "
            f"{row.get('side')} | {row.get('city')} / {row.get('icao')} | {row.get('bucket_c')} | "
            f"{row.get('fresh_price')} | {row.get('fresh_yes_price')} | {row.get('fresh_no_price')} | "
            f"{row.get('thermal_core_review_reason') or row.get('scanner_block_reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def build_payload(
    *,
    input_json: Path = INPUT_JSON,
    max_rows: int = DEFAULT_MAX_ROWS,
) -> Dict[str, Any]:
    payload = read_json(input_json, {})
    candidates = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    rows = asyncio.run(enrich_candidates(candidates, max_rows=max_rows))
    return {
        "generated_at_utc": now_utc(),
        "mode": "thermal_core_quote_enricher",
        "schema_version": 1,
        "source_paths": {
            "thermal_core_candidate_generator": str(input_json),
        },
        "summary": summarize(rows),
        "rows": rows,
    }


def run_thermal_core_quote_enricher(
    *,
    input_json: Path = INPUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    max_rows: int = DEFAULT_MAX_ROWS,
) -> Dict[str, Any]:
    payload = build_payload(input_json=input_json, max_rows=max_rows)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_thermal_core_quote_enricher()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_quote_enricher "
        f"rows={summary.get('rows')} "
        f"review_eligible={summary.get('review_eligible')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
