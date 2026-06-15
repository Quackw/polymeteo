"""Market context helpers for pre-flip diagnostics.

Pure lookup/classification helpers only. They do not decide Telegram
eligibility, paper permissions, live flags, risk limits, or orders.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from scripts.weather_brain_pre_flip_io import bucket_int, safe_float


def market_comparison(
    *,
    market_rows: Sequence[Mapping[str, Any]],
    local_date: Any,
    primary: int | None,
    candidate_bucket: Any,
) -> dict[str, Any]:
    candidate = bucket_int(candidate_bucket)
    date_text = str(local_date or "")

    def find_bucket(bucket: int | None) -> Mapping[str, Any]:
        if bucket is None:
            return {}
        same_day = [
            row
            for row in market_rows
            if str(row.get("local_date") or "") == date_text and bucket_int(row.get("bucket") or row.get("bucket_c")) == bucket
        ]
        if same_day:
            same_day.sort(key=lambda row: str(row.get("quote_timestamp_utc") or row.get("timestamp_utc") or ""), reverse=True)
            return same_day[0]
        any_day = [row for row in market_rows if bucket_int(row.get("bucket") or row.get("bucket_c")) == bucket]
        return any_day[0] if any_day else {}

    primary_row = find_bucket(primary)
    candidate_row = find_bucket(candidate)
    row = candidate_row or primary_row
    yes = safe_float(candidate_row.get("market_yes_price") or candidate_row.get("yes_price"))
    no = safe_float(candidate_row.get("market_no_price") or candidate_row.get("no_price"))
    core_probability = safe_float(candidate_row.get("core_probability"))
    edge = safe_float(candidate_row.get("core_minus_yes_edge") or candidate_row.get("edge"))
    primary_yes = safe_float(primary_row.get("market_yes_price") or primary_row.get("yes_price"))
    if candidate is None:
        stance = "no_candidate_bucket"
    elif not candidate_row:
        stance = "candidate_not_quoted"
    elif yes is None:
        stance = "candidate_quote_missing_price"
    elif yes >= 0.85:
        stance = "market_already_prices_candidate_high"
    elif yes >= 0.55:
        stance = "market_leaning_to_candidate"
    elif yes >= 0.25:
        stance = "market_watching_candidate"
    else:
        stance = "market_not_pricing_candidate_yet"
    return {
        "market_compare_status": stance,
        "market_unit": row.get("market_unit"),
        "market_event_url": row.get("event_url") or row.get("polymarket_url"),
        "candidate_market_yes_price": yes,
        "candidate_market_no_price": no,
        "candidate_core_probability": core_probability,
        "candidate_core_minus_yes_edge": edge,
        "candidate_market_verdict": candidate_row.get("market_verdict"),
        "candidate_probability_method": candidate_row.get("probability_method"),
        "candidate_core_confidence": candidate_row.get("core_confidence"),
        "candidate_weather_trust_verdict": candidate_row.get("weather_trust_verdict"),
        "candidate_core_bucket_posture": candidate_row.get("core_bucket_posture"),
        "candidate_quote_timestamp_utc": candidate_row.get("quote_timestamp_utc") or candidate_row.get("timestamp_utc"),
        "candidate_quote_active": candidate_row.get("quote_active") if "quote_active" in candidate_row else candidate_row.get("active"),
        "candidate_quote_closed": candidate_row.get("quote_closed") if "quote_closed" in candidate_row else candidate_row.get("closed"),
        "candidate_recent_lift_move": candidate_row.get("recent_lift_move"),
        "candidate_recent_price_path": candidate_row.get("recent_price_path"),
        "primary_market_yes_price": primary_yes,
    }
