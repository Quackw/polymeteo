#!/usr/bin/env python3
"""Shared local bucket-ladder shape guard for thermal-core strategies."""

from __future__ import annotations

import math
from typing import Any, Dict, Mapping, Optional, Sequence

UPPER_NO_TARGET_YES_CONFLICT = 0.85
UPPER_NO_ACTUAL_YES_CONFLICT = 0.50
UPPER_NO_ISOLATED_TARGET_YES = 0.85
UPPER_NO_LOW_NEIGHBOR_YES = 0.05
UPPER_NO_NEIGHBOR_CLIFF = 0.75


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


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


def side_price(row: Mapping[str, Any] | None, side: str) -> Optional[float]:
    if not row:
        return None
    normalized = side.upper()
    if normalized == "YES":
        price = safe_float(row.get("yes_price"))
        return price if price is not None else safe_float(row.get("price"))
    if normalized == "NO":
        price = safe_float(row.get("no_price"))
        return price if price is not None else safe_float(row.get("price"))
    return None


def local_bucket_ladder_shape(candidate: Mapping[str, Any], quote_rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    icao = str(candidate.get("icao") or "").strip().upper()
    local_date = str(candidate.get("local_date") or "").strip()
    target_bucket = safe_float(candidate.get("bucket_c"))
    actual_bucket = safe_float(candidate.get("actual_market_bucket"))
    current_bucket = safe_float(candidate.get("current_market_bucket"))
    if target_bucket is None:
        return {"market_shape_status": "missing_target_bucket"}

    bucket_rows: dict[float, Mapping[str, Any]] = {}
    for row in quote_rows:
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
    current_key = (
        next((bucket for bucket in buckets if bucket_label_matches(bucket, current_bucket)), None)
        if current_bucket is not None
        else None
    )
    lower_key = max((bucket for bucket in buckets if bucket < target_bucket), default=None)
    upper_key = min((bucket for bucket in buckets if bucket > target_bucket), default=None)

    target_row = bucket_rows.get(target_key) if target_key is not None else None
    actual_row = bucket_rows.get(actual_key) if actual_key is not None else None
    current_row = bucket_rows.get(current_key) if current_key is not None else None
    lower_row = bucket_rows.get(lower_key) if lower_key is not None else None
    upper_row = bucket_rows.get(upper_key) if upper_key is not None else None

    return {
        "market_shape_status": "ok" if target_row else "missing_target_bucket_quote",
        "market_shape_bucket_count": len(buckets),
        "market_shape_actual_bucket": actual_bucket,
        "market_shape_current_bucket": current_bucket,
        "market_shape_target_bucket": target_bucket,
        "market_shape_target_yes": side_price(target_row, "YES"),
        "market_shape_target_no": side_price(target_row, "NO"),
        "market_shape_actual_yes": side_price(actual_row, "YES"),
        "market_shape_current_yes": side_price(current_row, "YES"),
        "market_shape_lower_bucket": lower_key,
        "market_shape_lower_yes": side_price(lower_row, "YES"),
        "market_shape_upper_bucket": upper_key,
        "market_shape_upper_yes": side_price(upper_row, "YES"),
    }


def upper_no_shape_blocker(candidate: Mapping[str, Any], shape: Mapping[str, Any]) -> Optional[str]:
    if str(candidate.get("side") or "").upper() != "NO":
        return None
    if str(candidate.get("thermal_core_label") or "") not in {"post_peak_upper_NO", "pre_peak_stall_upper_NO"}:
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
        if target_yes >= UPPER_NO_TARGET_YES_CONFLICT and actual_yes >= UPPER_NO_ACTUAL_YES_CONFLICT:
            return f"upper_no_market_shape_conflict:target_yes={target_yes:.3f},actual_yes={actual_yes:.3f},gap={gap:g}"
    if target_yes >= UPPER_NO_ISOLATED_TARGET_YES:
        if lower_yes is not None and target_yes - lower_yes >= UPPER_NO_NEIGHBOR_CLIFF:
            return f"upper_no_neighbor_cliff:lower_yes={lower_yes:.3f},target_yes={target_yes:.3f}"
        if lower_yes is not None and upper_yes is not None:
            if lower_yes <= UPPER_NO_LOW_NEIGHBOR_YES and upper_yes <= UPPER_NO_LOW_NEIGHBOR_YES:
                return (
                    "upper_no_isolated_target_spike:"
                    f"lower_yes={lower_yes:.3f},target_yes={target_yes:.3f},upper_yes={upper_yes:.3f}"
                )
    return None


def yes_printed_bucket_shape_blocker(candidate: Mapping[str, Any], shape: Mapping[str, Any]) -> Optional[str]:
    if str(candidate.get("side") or "").upper() != "YES":
        return None
    if str(candidate.get("thermal_core_label") or "") not in {
        "confirmed_bucket_lag",
        "printed_bucket_market_lag",
        "yes_ladder_hot",
    }:
        return None
    if shape.get("market_shape_status") != "ok":
        return None
    target_bucket = safe_float(shape.get("market_shape_target_bucket"))
    actual_bucket = safe_float(shape.get("market_shape_actual_bucket"))
    current_bucket = safe_float(shape.get("market_shape_current_bucket"))
    target_yes = safe_float(shape.get("market_shape_target_yes"))
    lower_yes = safe_float(shape.get("market_shape_lower_yes"))
    upper_yes = safe_float(shape.get("market_shape_upper_yes"))
    if target_bucket is None or actual_bucket is None:
        return None
    if round(target_bucket) != round(actual_bucket):
        return "yes_shape_target_not_actual_bucket"
    if current_bucket is not None and round(current_bucket) < round(target_bucket):
        return "yes_shape_current_bucket_below_target"
    if target_yes is not None and lower_yes is not None and lower_yes - target_yes >= 0.75:
        return f"yes_shape_lower_cliff:lower_yes={lower_yes:.3f},target_yes={target_yes:.3f}"
    if target_yes is not None and upper_yes is not None and upper_yes - target_yes >= 0.75:
        return f"yes_shape_upper_cliff:target_yes={target_yes:.3f},upper_yes={upper_yes:.3f}"
    return None


def strategy_shape_blocker(candidate: Mapping[str, Any], shape: Mapping[str, Any]) -> Optional[str]:
    return upper_no_shape_blocker(candidate, shape) or yes_printed_bucket_shape_blocker(candidate, shape)

