from __future__ import annotations

"""Tmax settlement routing and bucket helpers for Paris dual readiness."""

import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from legacy.paris_dual_readiness.io_format import _safe_float, json_list, temp_bucket_sort_key


def load_tmax_events(directory: Path) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    if not directory.exists():
        return events
    for path in sorted(directory.glob("highest-temperature-in-paris-on-*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, list):
            events.extend(item for item in payload if isinstance(item, dict))
        elif isinstance(payload, dict):
            events.append(payload)
    return events


def build_tmax_settlement_verification(
    tmax_rows: Sequence[Dict[str, Any]],
    events: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    by_date = {str(row.get("date") or ""): row for row in tmax_rows}
    rows: List[Dict[str, Any]] = []
    for event in sorted(events, key=lambda item: str(item.get("eventDate") or "")):
        event_date = str(event.get("eventDate") or "")[:10]
        if not event_date:
            continue
        tmax_row = by_date.get(event_date, {})
        markets = [market for market in event.get("markets") or [] if isinstance(market, dict)]
        winning_bucket = winning_bucket_from_markets(markets)
        actual = _safe_float(tmax_row.get("tmax_lfpb"))
        support_actual = _safe_float(tmax_row.get("tmax_lfpg"))
        buckets = market_buckets_from_markets(markets)
        actual_bucket = tmax_bucket(actual, buckets) if actual is not None else ""
        support_bucket = tmax_bucket(support_actual, buckets) if support_actual is not None else ""
        closed = bool(event.get("closed"))
        lfpb_match = "yes" if closed and winning_bucket and actual_bucket == winning_bucket else ""
        if closed and winning_bucket and actual_bucket and actual_bucket != winning_bucket:
            lfpb_match = "no"
        lfpg_match = "yes" if closed and winning_bucket and support_bucket == winning_bucket else ""
        if closed and winning_bucket and support_bucket and support_bucket != winning_bucket:
            lfpg_match = "no"
        resolution_source = tmax_resolution_source(event, markets)
        station_from_notes = infer_station_from_resolution(resolution_source)
        source_bucket = support_bucket if station_from_notes == "LFPG" else actual_bucket if station_from_notes == "LFPB" else ""
        source_match = "yes" if closed and winning_bucket and source_bucket == winning_bucket else ""
        if closed and winning_bucket and source_bucket and source_bucket != winning_bucket:
            source_match = "no"
        rows.append(
            {
                "date": event_date,
                "event_slug": event.get("slug") or "",
                "event_closed": str(closed),
                "status": "closed_resolved_bucket" if closed and winning_bucket else ("closed_unresolved_or_no_winner" if closed else "open_or_pending"),
                "our_tmax_lfpb": tmax_row.get("tmax_lfpb", ""),
                "our_bucket_lfpb": actual_bucket,
                "our_tmax_lfpg": tmax_row.get("tmax_lfpg", ""),
                "our_bucket_lfpg": support_bucket,
                "market_bucket_won": winning_bucket,
                "match_lfpb": lfpb_match,
                "match_lfpg": lfpg_match,
                "match_settlement_source": source_match,
                "settlement_station_from_notes": station_from_notes,
                "resolution_note_status": f"confirmed_{station_from_notes.lower()}" if station_from_notes in {"LFPG", "LFPB"} else "needs_manual_resolution_note_audit",
                "resolution_source": resolution_source,
            }
        )
    return rows


def build_tmax_settlement_router(events: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for event in sorted(events, key=lambda item: str(item.get("eventDate") or "")):
        event_date = str(event.get("eventDate") or "")[:10]
        if not event_date:
            continue
        markets = [market for market in event.get("markets") or [] if isinstance(market, dict)]
        resolution_source = tmax_resolution_source(event, markets)
        station = infer_station_from_resolution(resolution_source)
        buckets = market_buckets_from_markets(markets)
        rows.append(
            {
                "date": event_date,
                "event_slug": event.get("slug") or "",
                "closed": str(bool(event.get("closed"))),
                "settlement_station": station,
                "station_role": "primary_market_truth" if station in {"LFPG", "LFPB"} else "manual_review",
                "actual_source_field": "tmax_lfpg" if station == "LFPG" else "tmax_lfpb" if station == "LFPB" else "",
                "support_source_field": "tmax_lfpb" if station == "LFPG" else "tmax_lfpg" if station == "LFPB" else "",
                "market_buckets": ",".join(buckets),
                "router_status": "routable" if station in {"LFPG", "LFPB"} else "manual_review",
                "resolution_source_excerpt": resolution_source[:500],
            }
        )
    return rows


def build_tmax_source_aligned_daily_series(
    tmax_rows: Sequence[Dict[str, Any]],
    router_rows: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    router_by_date = {str(row.get("date") or ""): row for row in router_rows}
    output: List[Dict[str, Any]] = []
    for row in tmax_rows:
        date_text = str(row.get("date") or "")
        route = router_by_date.get(date_text, {})
        station = str(route.get("settlement_station") or "NO_MARKET_NOTE")
        actual_field = str(route.get("actual_source_field") or "")
        support_field = str(route.get("support_source_field") or "")
        actual = row.get(actual_field, "") if actual_field else ""
        support = row.get(support_field, "") if support_field else ""
        market_buckets = [bucket for bucket in str(route.get("market_buckets") or "").split(",") if bucket]
        source_bucket = ""
        if actual:
            # Bucket mapping is event-specific. For non-market-note archive rows we keep
            # the source-aligned value but leave bucket resolution to the event router.
            source_bucket = tmax_bucket(_safe_float(actual), market_buckets) if market_buckets else ""
        item = dict(row)
        item.update(
            {
                "market_event_slug": route.get("event_slug", ""),
                "market_event_closed": route.get("closed", ""),
                "router_status": route.get("router_status", ""),
                "settlement_station": station,
                "source_aligned_tmax": actual,
                "support_tmax": support,
                "source_aligned_bucket": source_bucket,
                "source_aligned_status": "ready" if station in {"LFPG", "LFPB"} and actual else ("no_market_note" if station == "NO_MARKET_NOTE" else "manual_review"),
            }
        )
        output.append(item)
    return output


def tmax_resolution_source(event: Dict[str, Any], markets: Sequence[Dict[str, Any]]) -> str:
    candidates = [
        event.get("resolutionSource"),
        event.get("resolutionSourceUrl"),
        event.get("description"),
        event.get("rules"),
    ]
    for market in markets[:1]:
        candidates.extend([market.get("resolutionSource"), market.get("resolutionSourceUrl"), market.get("description"), market.get("rules")])
    seen = set()
    unique = []
    for item in candidates:
        text = str(item or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        unique.append(text)
    return " | ".join(unique)[:1200]


def infer_station_from_resolution(text: str) -> str:
    low = str(text or "").lower()
    if "lfpg" in low or "charles de gaulle" in low or "de gaulle airport" in low:
        return "LFPG"
    if "lfpb" in low or "le bourget" in low or "bonneuil" in low:
        return "LFPB"
    if "montsouris" in low:
        return "MONTSOURIS"
    return "UNKNOWN"


def market_buckets_from_markets(markets: Sequence[Dict[str, Any]]) -> List[str]:
    buckets = []
    for market in markets:
        label = normalize_temp_market_label(market.get("groupItemTitle") or market.get("question") or market.get("slug"))
        if label:
            buckets.append(label)
    return sorted(set(buckets), key=temp_bucket_sort_key)


def winning_bucket_from_markets(markets: Sequence[Dict[str, Any]]) -> str:
    winners = []
    for market in markets:
        yes = yes_price_from_market(market)
        label = normalize_temp_market_label(market.get("groupItemTitle") or market.get("question") or market.get("slug"))
        if yes is not None and yes >= 0.99 and label:
            winners.append(label)
    winners.sort(key=temp_bucket_sort_key)
    return winners[0] if len(winners) == 1 else ""


def normalize_temp_market_label(text: Any) -> str:
    raw = str(text or "").strip()
    low = raw.lower().replace("°c", "").replace("degrees celsius", "").strip()
    match = re.search(r"-?\d+", low)
    if ("or below" in low or "or lower" in low or "or less" in low) and match:
        return f"≤{match.group(0)}"
    if ("or higher" in low or "or above" in low or "or more" in low) and match:
        return f"≥{match.group(0)}"
    if match:
        return match.group(0)
    return ""


def tmax_bucket(value: Optional[float], buckets: Sequence[str]) -> str:
    if value is None:
        return ""
    rounded = round_half_up(value)
    exacts: List[int] = []
    lower: Optional[int] = None
    upper: Optional[int] = None
    for bucket in buckets:
        if bucket.startswith("≤"):
            lower = int(bucket[1:])
        elif bucket.startswith("≥"):
            upper = int(bucket[1:])
        else:
            try:
                exacts.append(int(bucket))
            except ValueError:
                pass
    if lower is not None and rounded <= lower:
        return f"≤{lower}"
    if upper is not None and rounded >= upper:
        return f"≥{upper}"
    if rounded in exacts:
        return str(rounded)
    return str(rounded)


def round_half_up(value: float) -> int:
    return int(math.floor(value + 0.5))


def yes_price_from_market(market: Dict[str, Any]) -> Optional[float]:
    outcomes = json_list(market.get("outcomes"))
    prices = json_list(market.get("outcomePrices"))
    if "Yes" in outcomes:
        idx = outcomes.index("Yes")
        return _safe_float(prices[idx] if idx < len(prices) else None)
    if prices:
        return _safe_float(prices[0])
    return _safe_float(market.get("lastTradePrice"))
