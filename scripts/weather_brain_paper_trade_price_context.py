"""Price and pre-flip bucket-link helpers for the paper simulator.

Pure simulation diagnostics only: no file IO, no permission changes, no
Telegram/live/risk/order side effects.
"""

from __future__ import annotations

import math
from typing import Any, Mapping


DEFAULT_ENTRY_PRICE = 0.50
EXTREME_STRATEGY_PRICE_FLOOR = 0.01
EXTREME_STRATEGY_PRICE_CEIL = 0.99


def _safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def _bucket_int(value: Any) -> int | None:
    parsed = _safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def _market_has_signal_context(market: Mapping[str, Any]) -> bool:
    return any(
        market.get(key) not in (None, "", "—", "n/a")
        for key in (
            "candidate_core_probability",
            "candidate_probability_method",
            "candidate_market_verdict",
            "candidate_market_yes_price",
            "candidate_market_no_price",
            "candidate_core_confidence",
        )
    )


def raw_strategy_price(row: Mapping[str, Any]) -> float | None:
    price = _safe_float(row.get("strategy_price"))
    if price is None or price <= 0 or price >= 1:
        return None
    return price


def untrusted_strategy_price_reason(row: Mapping[str, Any]) -> str | None:
    price = raw_strategy_price(row)
    if price is None:
        return None
    source_board = str(row.get("source_board") or row.get("source") or "")
    strategy_code = str(row.get("strategy_code") or "")
    thermal_label = str(row.get("thermal_core_label") or "")
    is_thermal_candidate = (
        source_board == "thermal_core_candidate_generator"
        or strategy_code.startswith("THERMAL_CORE_")
        or bool(thermal_label)
    )
    if not is_thermal_candidate:
        return None
    if price <= EXTREME_STRATEGY_PRICE_FLOOR or price >= EXTREME_STRATEGY_PRICE_CEIL:
        return "untrusted_extreme_thermal_core_strategy_price"
    return None


def preflip_market(preflip: Mapping[str, Any]) -> Mapping[str, Any]:
    value = preflip.get("market_comparison")
    return value if isinstance(value, Mapping) else {}


def preflip_candidate_market(preflip: Mapping[str, Any]) -> Mapping[str, Any]:
    value = preflip.get("candidate_bucket_market_comparison")
    if isinstance(value, Mapping) and value:
        return value
    return preflip_market(preflip)


def preflip_strategy_alignment_market(preflip: Mapping[str, Any]) -> Mapping[str, Any]:
    value = preflip.get("strategy_alignment_market_comparison")
    candidate = preflip_candidate_market(preflip)
    if isinstance(value, Mapping):
        if _market_has_signal_context(value) or not _market_has_signal_context(candidate):
            return value
        merged = dict(candidate)
        for key, field_value in value.items():
            if key == "market_compare_status" or field_value not in (None, "", "—", "n/a"):
                merged[key] = field_value
        return merged
    return candidate


def market_for_strategy_bucket(row: Mapping[str, Any], preflip: Mapping[str, Any]) -> Mapping[str, Any]:
    strategy_bucket = _bucket_int(row.get("strategy_bucket"))
    if strategy_bucket is None:
        return preflip_market(preflip)
    candidate_bucket = _bucket_int(preflip.get("candidate_next_bucket"))
    strategy_alignment_bucket = _bucket_int(preflip.get("strategy_alignment_bucket"))
    primary_bucket = _bucket_int(preflip.get("primary_bucket"))
    candidate_source = str(preflip.get("candidate_bucket_source") or "")
    if strategy_alignment_bucket is not None and strategy_alignment_bucket == strategy_bucket:
        aligned = preflip_strategy_alignment_market(preflip)
        if aligned:
            return aligned
    if candidate_bucket is not None and candidate_bucket == strategy_bucket:
        linked = preflip_candidate_market(preflip)
        if linked:
            return linked
    if candidate_source == "bucket_hold_primary" and primary_bucket is not None and primary_bucket == strategy_bucket:
        return preflip_market(preflip)
    return preflip_market(preflip)


def market_price_from_preflip(row: Mapping[str, Any], preflip: Mapping[str, Any]) -> tuple[float | None, str]:
    if not preflip_bucket_matches_strategy(row, preflip):
        return None, ""
    market = market_for_strategy_bucket(row, preflip)
    side = str(row.get("side") or "").upper()
    yes = _safe_float(market.get("candidate_market_yes_price"))
    no = _safe_float(market.get("candidate_market_no_price"))
    if side == "YES" and yes is not None and 0 < yes < 1:
        return yes, "preflip_market_yes"
    if side == "NO":
        if no is not None and 0 < no < 1:
            return no, "preflip_market_no"
        if yes is not None and 0 < yes < 1:
            return round(1.0 - yes, 6), "preflip_market_no_from_yes_complement"
    return None, ""


def raw_entry_price(row: Mapping[str, Any], preflip: Mapping[str, Any] | None = None) -> float | None:
    price = raw_strategy_price(row)
    if price is not None:
        return price
    if isinstance(preflip, Mapping):
        price, _source = market_price_from_preflip(row, preflip)
        if price is not None:
            return price
    return None


def entry_price_source(row: Mapping[str, Any], preflip: Mapping[str, Any] | None = None) -> str:
    if raw_strategy_price(row) is not None:
        return "strategy_price"
    if isinstance(preflip, Mapping):
        price, source = market_price_from_preflip(row, preflip)
        if price is not None:
            return source
    return "default_entry_price"


def entry_price(row: Mapping[str, Any], preflip: Mapping[str, Any] | None = None) -> float:
    price = raw_entry_price(row, preflip)
    return price if price is not None else DEFAULT_ENTRY_PRICE


def has_fresh_bucket_and_price(row: Mapping[str, Any], preflip: Mapping[str, Any] | None = None) -> bool:
    return (
        _bucket_int(row.get("strategy_bucket")) is not None
        and raw_entry_price(row, preflip) is not None
        and bool(str(row.get("local_date") or "").strip())
    )


def preflip_bucket_matches_strategy(row: Mapping[str, Any], preflip: Mapping[str, Any]) -> bool:
    link = preflip_bucket_link(row, preflip)
    return (
        link["preflip_bucket_used_for_link"] is not None
        and link["preflip_bucket_used_for_link"] == _bucket_int(row.get("strategy_bucket"))
        and str(link["preflip_bucket_link_status"]) in {"candidate_aligned", "bucket_hold_primary_aligned"}
    )


def preflip_bucket_link(row: Mapping[str, Any], preflip: Mapping[str, Any]) -> dict[str, Any]:
    strategy_bucket = _bucket_int(row.get("strategy_bucket"))
    candidate_bucket = _bucket_int(preflip.get("candidate_next_bucket"))
    primary_bucket = _bucket_int(preflip.get("primary_bucket"))
    source = str(preflip.get("candidate_bucket_source") or "")
    status = str(preflip.get("candidate_bucket_link_status") or "")

    if candidate_bucket is not None:
        used_bucket = candidate_bucket
        used_source = source or "candidate_next_bucket"
    elif source == "bucket_hold_primary" and primary_bucket is not None:
        used_bucket = primary_bucket
        used_source = "bucket_hold_primary"
    elif primary_bucket is not None:
        used_bucket = primary_bucket
        used_source = "primary_fallback"
    else:
        used_bucket = None
        used_source = "missing_candidate"

    if not status:
        if strategy_bucket is None:
            status = "missing_strategy_bucket"
        elif candidate_bucket is not None and candidate_bucket == strategy_bucket:
            status = "candidate_aligned"
        elif source == "bucket_hold_primary" and primary_bucket is not None and primary_bucket == strategy_bucket:
            status = "bucket_hold_primary_aligned"
        elif candidate_bucket is not None and strategy_bucket > candidate_bucket:
            status = "strategy_above_candidate"
        elif candidate_bucket is not None:
            status = "primary_fallback_mismatch"
        elif primary_bucket is not None and primary_bucket == strategy_bucket:
            status = "primary_fallback_aligned"
        elif primary_bucket is not None:
            status = "primary_fallback_mismatch"
        else:
            status = "missing_candidate"

    return {
        "preflip_bucket_used_for_link": used_bucket,
        "preflip_bucket_used_source": used_source,
        "preflip_bucket_link_status": status,
    }


def strategy_bucket_for_diagnostic(
    row: Mapping[str, Any],
    *,
    side: str,
    preflip_link: Mapping[str, Any],
) -> tuple[int | None, str]:
    explicit_bucket = _bucket_int(row.get("strategy_bucket"))
    if explicit_bucket is not None:
        return explicit_bucket, "strategy_alignment"
    if side not in {"YES", "NO"}:
        return None, "missing_non_trade_diagnostic"
    linked_bucket = _bucket_int(preflip_link.get("preflip_bucket_used_for_link"))
    if linked_bucket is not None:
        return linked_bucket, f"recovered_from_preflip:{preflip_link.get('preflip_bucket_link_status') or 'unknown'}"
    return None, "missing_trade_gap"
