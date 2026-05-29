#!/usr/bin/env python3
"""Combine weather-core state, bucket-ladder shape, and price into one verdict."""

from __future__ import annotations

import math
from typing import Any, Dict, Mapping, Optional


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def weather_core_blocker(row: Mapping[str, Any]) -> Optional[str]:
    label = str(row.get("thermal_core_label") or "")
    side = str(row.get("side") or "").upper()
    bucket = safe_float(row.get("bucket_c"))
    actual = safe_float(row.get("actual_market_bucket"))
    current = safe_float(row.get("current_market_bucket"))
    thermal_class = str(row.get("thermal_core_class") or "").lower()
    freshness = str(row.get("thermal_core_freshness_status") or "").lower()
    source_risk = str(row.get("thermal_core_source_risk") or row.get("source_audit_status") or "").lower()

    if freshness and freshness not in {"fresh", "ok", "normal"}:
        return f"core_freshness_not_ok:{freshness}"
    if "critical" in source_risk:
        return "core_source_critical"
    if bucket is None:
        return "core_missing_target_bucket"

    if label == "post_peak_upper_NO":
        if side != "NO":
            return "core_side_not_no"
        if actual is None:
            return "core_missing_actual_bucket"
        if bucket <= actual:
            return f"core_target_not_above_actual:{bucket:g}<={actual:g}"
        if "post_peak" not in thermal_class and "stall" not in thermal_class:
            return f"core_phase_not_post_peak:{thermal_class or 'missing'}"
        return None

    if label == "pre_peak_stall_upper_NO":
        if side != "NO":
            return "core_side_not_no"
        if actual is None:
            return "core_missing_actual_bucket"
        if bucket <= actual:
            return f"core_target_not_above_actual:{bucket:g}<={actual:g}"
        if "stall" not in thermal_class and "pre_peak" not in thermal_class:
            return f"core_phase_not_pre_peak_stall:{thermal_class or 'missing'}"
        return None

    if label in {"confirmed_bucket_lag", "printed_bucket_market_lag", "yes_ladder_hot"}:
        if side != "YES":
            return "core_side_not_yes"
        if actual is None:
            return "core_missing_actual_bucket"
        if round(bucket) != round(actual):
            return f"core_target_not_actual_bucket:{bucket:g}!={actual:g}"
        if current is not None and round(current) < round(bucket):
            return f"core_current_below_target:{current:g}<{bucket:g}"
        return None

    if label == "fast_warm_breakout":
        warm60 = safe_float(row.get("thermal_core_warm_rate_60m_c_h")) or 0.0
        if warm60 <= 0:
            return "core_missing_warm_rate"
        return None

    return None


def price_blocker(row: Mapping[str, Any]) -> Optional[str]:
    if row.get("thermal_core_review_eligible") is True:
        return None
    reason = str(row.get("thermal_core_review_reason") or row.get("scanner_block_reason") or "").strip()
    return f"price_or_quote_not_reviewable:{reason or 'unknown'}"


def build_trade_verdict(row: Mapping[str, Any]) -> Dict[str, Any]:
    core_blocker = weather_core_blocker(row)
    shape_blocker = str(row.get("market_shape_blocker") or "").strip() or None
    price_reason = price_blocker(row)
    blockers = [item for item in (core_blocker, shape_blocker, price_reason) if item]
    core_ok = core_blocker is None
    shape_ok = shape_blocker is None
    price_ok = price_reason is None
    allowed = core_ok and shape_ok and price_ok
    if allowed:
        verdict = "review_allowed"
    elif not core_ok:
        verdict = "blocked_core"
    elif not shape_ok:
        verdict = "blocked_shape"
    elif not price_ok:
        verdict = "blocked_price_or_quote"
    else:
        verdict = "blocked"
    return {
        "trade_verdict": verdict,
        "trade_allowed": allowed,
        "trade_core_ok": core_ok,
        "trade_shape_ok": shape_ok,
        "trade_price_ok": price_ok,
        "trade_blockers": blockers,
        "trade_core_blocker": core_blocker,
        "trade_shape_blocker": shape_blocker,
        "trade_price_blocker": price_reason,
    }

