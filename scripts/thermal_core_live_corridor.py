#!/usr/bin/env python3
"""Build a practical live-corridor verdict for thermal-core candidates.

Read-only: no orders, no live flag edits.  This is the "would trade / would
block / would shadow" layer between thermal-core review and the execution bot.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.time_oracle import TimeOracle  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402
from project_thermal_core import MAX_LIVE_ACTUAL_TEMP_AGE_MIN  # noqa: E402


INPUT_JSON = BASE_DIR / "reports" / "analysis" / "thermal_core_quote_enricher.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "thermal_core_live_corridor.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "thermal_core_live_corridor.md"
ACTIVE_WINDOW_JSON = BASE_DIR / "reports" / "analysis" / "thermal_core_active_window_audit.json"
RUNTIME_MINUTE_STATE_JSON = BASE_DIR / "runtime" / "polymeteo_minute_state.json"
FORECAST_HISTORY_JSON = BASE_DIR / "forecast_history.json"
FORECAST_HISTORY_FALLBACK_JSON = BASE_DIR / "data" / "forecast_history.json"
STATION_ALIASES = {
    "LFPB": ("LFPG",),
    "LFPG": ("LFPB",),
}

MIN_PRICE = 0.01
BASE_MAX_NO_LIVE_PRICE = 0.22
A_PLUS_MAX_NO_LIVE_PRICE = 0.30
MAX_NO_LIVE_PRICE = BASE_MAX_NO_LIVE_PRICE
MAX_CONFIRMED_LAG_REPRICING_YES_PRICE = 0.35
MAX_PRINTED_BUCKET_MARKET_LAG_SHADOW_YES_PRICE = 0.35
MAX_PRE_PEAK_STALL_SHADOW_NO_PRICE = 0.35
MAX_CONFIRMED_LAG_SHADOW_YES_PRICE = 0.40
MAX_YES_LADDER_HOT_SHADOW_YES_PRICE = 0.55
MAX_FAST_WARM_TOUCH_PRICE = 0.12
MIN_POST_PEAK_NO_SCORE = 45.0
MIN_POST_PEAK_A_PLUS_NO_SCORE = 80.0
MIN_POST_PEAK_NO_LOCAL_HOUR = 12.0
MIN_US_F_POST_PEAK_NO_LOCAL_HOUR = 13.0
MIN_POST_PEAK_STALL_H = 0.5
MIN_CONFIRMED_LAG_SCORE = 20.0
MIN_CONFIRMED_LAG_UPPER_NEIGHBOR_YES = 0.20
MIN_CONFIRMED_LAG_LOWER_NEIGHBOR_YES = 0.60
MAX_CONFIRMED_LAG_REMAINING_GAIN_C = 0.7
MAX_CONFIRMED_LAG_WARM60_C_H = 1.2
MIN_FAST_WARM_RATE_C_H = 3.0
MAX_LIVE_MODEL_SPREAD_C = 2.5
WARN_MODEL_SPREAD_C = 1.8


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_utc_datetime(value: Optional[str]) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return datetime.now(timezone.utc)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def fmt_local_hhmm(dt: datetime) -> str:
    return f"{dt.hour:02d}:{dt.minute:02d}"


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


def lower(value: Any) -> str:
    return str(value or "").strip().lower()


def has_token_for_side(row: Mapping[str, Any], side: str) -> bool:
    if side == "NO":
        return bool(row.get("no_token_id"))
    if side == "YES":
        return bool(row.get("yes_token_id"))
    return False


def side_price(row: Mapping[str, Any], side: str) -> Optional[float]:
    if side == "NO":
        return safe_float(row.get("fresh_no_price"), safe_float(row.get("fresh_price"), safe_float(row.get("price"))))
    if side == "YES":
        return safe_float(row.get("fresh_yes_price"), safe_float(row.get("fresh_price"), safe_float(row.get("price"))))
    return safe_float(row.get("fresh_price"), safe_float(row.get("price")))


def model_spread_from_history_row(row: Mapping[str, Any]) -> Optional[float]:
    range_value = row.get("model_range")
    if isinstance(range_value, Sequence) and not isinstance(range_value, (str, bytes)) and len(range_value) >= 2:
        values = [safe_float(item) for item in range_value]
        values = [item for item in values if item is not None]
        if len(values) >= 2:
            return round(max(values) - min(values), 3)
    model_maxes = row.get("model_maxes")
    if isinstance(model_maxes, Mapping):
        values = [safe_float(item) for item in model_maxes.values()]
        values = [item for item in values if item is not None]
        if len(values) >= 2:
            return round(max(values) - min(values), 3)
    return safe_float(row.get("model_spread_c"), safe_float(row.get("consensus_spread")))


def latest_model_context(history: Mapping[str, Any], *, icao: str, local_date: str) -> Dict[str, Any]:
    rows = history.get(icao)
    source_icao = icao
    if not isinstance(rows, list):
        for alias in STATION_ALIASES.get(icao, ()):
            alias_rows = history.get(alias)
            if isinstance(alias_rows, list):
                rows = alias_rows
                source_icao = alias
                break
    if not isinstance(rows, list):
        return {"status": "missing_forecast_history"}
    selected: Optional[Mapping[str, Any]] = None
    if local_date:
        for row in reversed(rows):
            if isinstance(row, Mapping) and str(row.get("date") or row.get("local_date") or "") == local_date:
                selected = row
                break
    if selected is None:
        for row in reversed(rows):
            if isinstance(row, Mapping):
                selected = row
                break
    if selected is None:
        return {"status": "missing_forecast_history_row"}
    spread = model_spread_from_history_row(selected)
    return {
        "status": "ok" if spread is not None else "missing_model_spread",
        "model_spread_c": spread,
        "model_context_date": selected.get("date") or selected.get("local_date"),
        "model_context_source": "forecast_history",
        "model_context_icao": source_icao,
        "model_count": len(selected.get("model_maxes") or {}) if isinstance(selected.get("model_maxes"), Mapping) else None,
    }


def model_context_index(
    rows: Sequence[Mapping[str, Any]],
    *,
    forecast_history_json: Path = FORECAST_HISTORY_JSON,
) -> Dict[str, Dict[str, Any]]:
    history = read_json(forecast_history_json, {})
    if not history and forecast_history_json != FORECAST_HISTORY_FALLBACK_JSON:
        history = read_json(FORECAST_HISTORY_FALLBACK_JSON, {})
    if not isinstance(history, Mapping):
        return {}
    output: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").strip().upper()
        if not icao or icao in output:
            continue
        inline_spread = safe_float(row.get("model_spread_c"), safe_float(row.get("consensus_spread")))
        if inline_spread is not None:
            output[icao] = {
                "status": "ok",
                "model_spread_c": inline_spread,
                "model_context_date": row.get("local_date"),
                "model_context_source": "thermal_core_row",
                "model_count": row.get("model_count"),
            }
            continue
        output[icao] = latest_model_context(
            history,
            icao=icao,
            local_date=str(row.get("local_date") or "").strip(),
        )
    return output


def model_spread_gate_blockers(model_context: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    status = lower(model_context.get("status"))
    spread = safe_float(model_context.get("model_spread_c"))
    if status != "ok" or spread is None:
        blockers.append(f"model_spread_unavailable:{status or 'missing'}")
    elif spread >= MAX_LIVE_MODEL_SPREAD_C:
        blockers.append(f"model_spread_too_wide:{spread:.2f}c>{MAX_LIVE_MODEL_SPREAD_C:.2f}c")
    elif spread >= WARN_MODEL_SPREAD_C:
        warnings.append(f"model_spread_wide_warning:{spread:.2f}c")
    return blockers, warnings


def post_peak_no_live_price_cap(
    row: Mapping[str, Any],
    *,
    score: float,
    model_context: Mapping[str, Any],
    blockers_before_price: Sequence[str],
) -> tuple[float, str]:
    """Return the live price cap for post-peak NO.

    The wider cap is intentionally narrow: it only applies after the normal
    source, time, token, post-peak/stall, and model gates are already clean.
    """

    blockers = [str(item) for item in blockers_before_price]
    hard_prefixes = (
        "actual_temp_stale_for_live",
        "active_window_",
        "city_passport_degraded",
        "model_spread_",
        "post_peak_",
        "quote_",
        "review_verdict_",
    )
    hard_exact = {
        "missing_side_price",
        "missing_side_token_id",
        "thermal_source_conflict",
        "quote_unavailable",
        "missing_fresh_side_price",
    }
    if score < MIN_POST_PEAK_A_PLUS_NO_SCORE:
        return BASE_MAX_NO_LIVE_PRICE, "base_score"
    if any(item in hard_exact or item.startswith(hard_prefixes) for item in blockers):
        return BASE_MAX_NO_LIVE_PRICE, "base_gate_not_clean"
    if lower(row.get("thermal_core_city_passport_status")) == "degraded_actual_bucket_required":
        return BASE_MAX_NO_LIVE_PRICE, "base_city_degraded"
    if lower(row.get("thermal_core_freshness_status")) == "stale_for_live":
        return BASE_MAX_NO_LIVE_PRICE, "base_stale_actual"
    spread = safe_float(model_context.get("model_spread_c"), safe_float(row.get("model_spread_c")))
    if spread is None or spread >= MAX_LIVE_MODEL_SPREAD_C:
        return BASE_MAX_NO_LIVE_PRICE, "base_model_spread"
    return A_PLUS_MAX_NO_LIVE_PRICE, "a_plus_clean_post_peak"


def same_bucket(left: Any, right: Any) -> bool:
    left_value = safe_float(left)
    right_value = safe_float(right)
    if left_value is None or right_value is None:
        return False
    return round(left_value) == round(right_value)


def parse_local_hour(value: Any) -> Optional[float]:
    text = str(value or "").strip()
    if not text or ":" not in text:
        return None
    try:
        hour_text, minute_text = text.split(":", 1)
        return int(hour_text) + int(minute_text[:2]) / 60.0
    except (TypeError, ValueError):
        return None


def active_window_index(path: Path = ACTIVE_WINDOW_JSON) -> Dict[str, Mapping[str, Any]]:
    payload = read_json(path, {})
    rows = payload.get("rows") if isinstance(payload, Mapping) else None
    if not isinstance(rows, list):
        return {}
    output: Dict[str, Mapping[str, Any]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        icao = str(row.get("icao") or "").strip().upper()
        source_icao = str(row.get("source_icao") or "").strip().upper()
        if icao:
            output[icao] = row
        if source_icao:
            output[source_icao] = row
    return output


def active_window_blockers(row: Mapping[str, Any], window: Optional[Mapping[str, Any]]) -> tuple[list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    label = str(row.get("thermal_core_label") or "")
    local_hour = parse_local_hour(row.get("thermal_core_last_local"))
    if not window:
        warnings.append("active_window_missing")
        return blockers, warnings
    if local_hour is None:
        blockers.append("active_window_local_time_missing")
        return blockers, warnings

    def bound(name: str) -> Optional[float]:
        return safe_float(window.get(name))

    if label == "post_peak_upper_NO":
        start = bound("post_peak_review_start_hour")
        end = bound("post_peak_review_end_hour")
        window_name = "post_peak_review"
    elif label == "pre_peak_stall_upper_NO":
        start = bound("active_warm_start_hour")
        end = bound("post_peak_review_start_hour")
        window_name = "pre_peak_stall_active_to_post"
    elif label == "confirmed_bucket_lag":
        start = bound("peak_plateau_start_hour")
        end = bound("post_peak_review_end_hour")
        window_name = "confirmed_lag_peak_to_post"
    elif label == "printed_bucket_market_lag":
        start = bound("active_warm_start_hour")
        end = bound("post_peak_review_end_hour")
        window_name = "printed_bucket_market_lag_active_to_post"
    elif label == "fast_warm_breakout":
        start = bound("active_warm_start_hour")
        end = bound("active_warm_end_hour")
        window_name = "active_warm"
    elif label == "yes_ladder_hot":
        start = bound("active_warm_start_hour")
        end = bound("post_peak_review_end_hour")
        window_name = "yes_ladder_hot_active_to_post"
    else:
        return blockers, warnings

    if start is None or end is None:
        warnings.append(f"active_window_bounds_missing:{window_name}")
        return blockers, warnings
    if local_hour < start:
        blockers.append(f"active_window_too_early:{label}:{local_hour:.2f}<{start:.2f}")
    elif local_hour > end:
        blockers.append(f"active_window_too_late:{label}:{local_hour:.2f}>{end:.2f}")
    return blockers, warnings


def post_peak_temporal_blockers(row: Mapping[str, Any]) -> list[str]:
    blockers: list[str] = []
    icao = str(row.get("icao") or "").strip().upper()
    unit = str(row.get("market_unit") or row.get("bucket_unit") or "").strip().upper()
    last_hour = parse_local_hour(row.get("thermal_core_last_local"))
    peak_hour = safe_float(row.get("thermal_core_peak_hour"))
    stall_h = safe_float(row.get("thermal_core_post_peak_stall_h"))
    thermal_class = lower(row.get("thermal_core_class"))
    min_hour = MIN_US_F_POST_PEAK_NO_LOCAL_HOUR if unit == "F" or icao.startswith("K") else MIN_POST_PEAK_NO_LOCAL_HOUR
    if last_hour is None:
        blockers.append("post_peak_local_time_missing")
    elif last_hour < min_hour:
        blockers.append(f"post_peak_too_early_local:{last_hour:.2f}<{min_hour:.2f}")
    if "post_peak_stall" not in thermal_class:
        blockers.append("post_peak_stall_not_confirmed")
    if peak_hour is None:
        blockers.append("post_peak_peak_time_missing")
    if stall_h is None or stall_h < MIN_POST_PEAK_STALL_H:
        blockers.append(f"post_peak_stall_too_short:{0.0 if stall_h is None else stall_h:.2f}h<{MIN_POST_PEAK_STALL_H:.2f}h")
    return blockers


def opportunity_timing(price: Optional[float], *, side: str, label: str) -> tuple[str, str]:
    side = str(side or "").upper()
    label = str(label or "")
    if price is None:
        return "quote_missing", "side price is missing"
    if price < MIN_PRICE:
        return "missed_repricing_too_late", "market already repriced below tradable floor"
    if label == "post_peak_upper_NO" and side == "NO" and price > BASE_MAX_NO_LIVE_PRICE:
        return "too_expensive_now", "NO is still above live cap"
    if label == "pre_peak_stall_upper_NO" and side == "NO" and price > MAX_PRE_PEAK_STALL_SHADOW_NO_PRICE:
        return "too_expensive_now", "pre-peak stall NO is above shadow cap"
    if label == "confirmed_bucket_lag" and side == "YES" and price > MAX_CONFIRMED_LAG_SHADOW_YES_PRICE:
        return "too_expensive_now", "confirmed-lag YES is above shadow cap"
    if label == "printed_bucket_market_lag" and side == "YES" and price > MAX_PRINTED_BUCKET_MARKET_LAG_SHADOW_YES_PRICE:
        return "too_expensive_now", "printed-bucket market-lag YES is above shadow cap"
    if label == "fast_warm_breakout" and side == "YES" and price > MAX_FAST_WARM_TOUCH_PRICE:
        return "too_expensive_now", "fast-warm YES is above touch-exit cap"
    if label == "yes_ladder_hot" and side == "YES" and price > MAX_YES_LADDER_HOT_SHADOW_YES_PRICE:
        return "too_expensive_now", "YES ladder-hot is above shadow cap"
    return "tradable_now", "price is inside this corridor"


def market_repriced_blocker(row: Mapping[str, Any], price: Optional[float], cap: float, label: str) -> Optional[str]:
    candidate_price = safe_float(row.get("candidate_side_price"))
    if candidate_price is None or price is None:
        return None
    if candidate_price <= cap < price:
        return f"market_repriced_before_corridor:{label}:{candidate_price:.3f}->{price:.3f}"
    return None


def base_blockers(row: Mapping[str, Any], price: Optional[float], *, model_context: Mapping[str, Any]) -> list[str]:
    blockers: list[str] = []
    if lower(row.get("quote_status")) not in {"ok", "runtime_live_odds", "connection_hub_quote_cache", ""}:
        blockers.append(f"quote_not_ok:{row.get('quote_status')}")
    if price is None:
        blockers.append("missing_side_price")
    elif price < MIN_PRICE:
        blockers.append(f"price_below_tick:{price:.3f}<{MIN_PRICE:.3f}")
    if "source_conflict" in lower(row.get("thermal_core_source_risk")) or "source_conflict" in lower(
        row.get("thermal_core_class")
    ):
        blockers.append("thermal_source_conflict")
    temp_age = safe_float(row.get("thermal_core_actual_temp_age_min"))
    if temp_age is not None and temp_age > MAX_LIVE_ACTUAL_TEMP_AGE_MIN:
        blockers.append(f"actual_temp_stale_for_live:{temp_age:.1f}m>{MAX_LIVE_ACTUAL_TEMP_AGE_MIN:.1f}m")
    if lower(row.get("thermal_core_freshness_status")) == "stale_for_live":
        blocker = "actual_temp_stale_for_live"
        if blocker not in blockers:
            blockers.append(blocker)
    if lower(row.get("thermal_core_city_passport_status")) == "degraded_actual_bucket_required":
        blockers.append("city_passport_degraded_actual_bucket_required")
    if lower(row.get("thermal_core_review_reason")) in {"quote_unavailable", "missing_fresh_side_price"}:
        blockers.append(str(row.get("thermal_core_review_reason")))
    return blockers


def runtime_models_stale(runtime_json: Path = RUNTIME_MINUTE_STATE_JSON) -> bool:
    payload = read_json(runtime_json, {})
    issues = payload.get("issues") if isinstance(payload, Mapping) else {}
    if isinstance(issues, Mapping) and "models" in {str(item) for item in (issues.get("stale_sources") or [])}:
        return True
    sources = payload.get("sources") if isinstance(payload, Mapping) else {}
    models = sources.get("models") if isinstance(sources, Mapping) else {}
    if not isinstance(models, Mapping):
        return False
    status = lower(models.get("status"))
    health = lower(models.get("health_state"))
    publish = models.get("publish_eligible")
    return status == "stale" or health == "stale" or publish is False


def inferred_review_verdict(row: Mapping[str, Any]) -> str:
    verdict = str(row.get("thermal_core_live_review_verdict") or "").strip()
    if verdict:
        return verdict
    label = str(row.get("thermal_core_label") or "")
    side = str(row.get("side") or "").strip().upper()
    if row.get("thermal_core_review_eligible") and label == "post_peak_upper_NO" and side == "NO":
        return "operator_review"
    if row.get("thermal_core_review_eligible") and label == "pre_peak_stall_upper_NO" and side == "NO":
        return "pre_peak_stall_review"
    if row.get("thermal_core_review_eligible") and label == "confirmed_bucket_lag" and side == "YES":
        return "confirmed_lag_review"
    if row.get("thermal_core_review_eligible") and label == "printed_bucket_market_lag" and side == "YES":
        return "printed_bucket_market_lag_review"
    if row.get("thermal_core_review_eligible") and label == "fast_warm_breakout" and side == "YES":
        return "touch_exit_review"
    if row.get("thermal_core_review_eligible") and label == "yes_ladder_hot" and side == "YES":
        return "yes_ladder_hot_review"
    return "shadow_only"


def classify_row(
    row: Mapping[str, Any],
    *,
    models_stale: bool = False,
    model_context: Optional[Mapping[str, Any]] = None,
    active_window: Optional[Mapping[str, Any]] = None,
    generated_at_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    item = dict(row)
    resolved_model_context = dict(model_context or {})
    icao = str(item.get("icao") or "").strip().upper()
    if not item.get("thermal_core_last_local") and icao:
        local_dt = TimeOracle.get_local_time(icao, now_utc=generated_at_dt or datetime.now(timezone.utc))
        item["thermal_core_last_local"] = fmt_local_hhmm(local_dt)
        item["thermal_core_last_local_source"] = "live_corridor_time_oracle"
    side = str(item.get("side") or "").strip().upper()
    label = str(item.get("thermal_core_label") or "")
    verdict = inferred_review_verdict(item)
    price = side_price(item, side)
    timing_status, timing_reason = opportunity_timing(price, side=side, label=label)
    score = safe_float(item.get("thermal_core_live_review_score"), safe_float(item.get("priority_score"), 0.0) or 0.0) or 0.0
    model_blockers, model_warnings = model_spread_gate_blockers(resolved_model_context)
    blockers = base_blockers(item, price, model_context=resolved_model_context)
    warnings: list[str] = []
    warnings.extend(model_warnings)
    window_blockers, window_warnings = active_window_blockers(item, active_window)
    warnings.extend(window_warnings)

    decision = "block"
    permission = "blocked"
    reason = "no matching thermal-core corridor"

    if label == "post_peak_upper_NO" and side == "NO":
        blockers.extend(model_blockers)
        blockers.extend(window_blockers)
        blockers.extend(post_peak_temporal_blockers(item))
        if verdict != "operator_review":
            blockers.append(f"review_verdict_not_operator_review:{verdict or 'missing'}")
        if not has_token_for_side(item, side):
            blockers.append("missing_side_token_id")
        live_price_cap, live_price_cap_tier = post_peak_no_live_price_cap(
            item,
            score=score,
            model_context=resolved_model_context,
            blockers_before_price=blockers,
        )
        if price is not None and price > live_price_cap:
            blockers.append(f"no_price_above_live_cap:{price:.3f}>{live_price_cap:.3f}")
            repriced = market_repriced_blocker(item, price, live_price_cap, "post_peak_upper_NO")
            if repriced:
                blockers.append(repriced)
        if score < MIN_POST_PEAK_NO_SCORE:
            blockers.append(f"score_below_live_floor:{score:.2f}<{MIN_POST_PEAK_NO_SCORE:.2f}")
        if not blockers:
            decision = "pass_live_corridor"
            permission = "live_micro_candidate"
            reason = "post-peak/stall upper bucket NO is cheap enough and source/quote checks pass"
            if timing_status == "too_expensive_now" and price is not None and price <= live_price_cap:
                timing_status = "tradable_now"
                timing_reason = "price is inside A+ post-peak NO corridor"
        elif (
            price is not None
            and MIN_PRICE <= price <= 0.35
            and not any(
                blocker in blockers
                for blocker in {
                    "missing_side_token_id",
                    "missing_side_price",
                    "thermal_source_conflict",
                    "actual_temp_stale_for_live",
                    "city_passport_degraded_actual_bucket_required",
                }
            )
            and not any(str(blocker).startswith("actual_temp_stale_for_live:") for blocker in blockers)
            and not any(str(blocker).startswith("model_spread_") for blocker in blockers)
            and not any(str(blocker).startswith("post_peak_") for blocker in blockers)
            and not any(str(blocker).startswith("active_window_") for blocker in blockers)
        ):
            decision = "near_miss"
            permission = "operator_review"
            reason = "post_peak_upper_NO is close, but at least one live cap failed"
        item["thermal_core_live_price_cap"] = live_price_cap
        item["thermal_core_live_price_cap_tier"] = live_price_cap_tier

    elif label == "pre_peak_stall_upper_NO" and side == "NO":
        blockers.extend(window_blockers)
        if verdict != "pre_peak_stall_review":
            blockers.append(f"review_verdict_not_pre_peak_stall:{verdict or 'missing'}")
        if not has_token_for_side(item, side):
            blockers.append("missing_side_token_id")
        if price is not None and price > MAX_PRE_PEAK_STALL_SHADOW_NO_PRICE:
            blockers.append(
                f"pre_peak_no_price_above_shadow_cap:{price:.3f}>{MAX_PRE_PEAK_STALL_SHADOW_NO_PRICE:.3f}"
            )
            repriced = market_repriced_blocker(item, price, MAX_PRE_PEAK_STALL_SHADOW_NO_PRICE, "pre_peak_stall_upper_NO")
            if repriced:
                blockers.append(repriced)
        if not blockers:
            decision = "pass_shadow_corridor"
            permission = "shadow_pre_peak_stall"
            reason = "pre-peak stall upper NO is early enough for shadow/review, but not live yet"
            warnings.append("not_live_until_pre_peak_stall_closeout")

    elif label == "confirmed_bucket_lag" and side == "YES":
        blockers.extend(model_blockers)
        blockers.extend(window_blockers)
        if verdict != "confirmed_lag_review":
            blockers.append(f"review_verdict_not_confirmed_lag:{verdict or 'missing'}")
        if not has_token_for_side(item, side):
            blockers.append("missing_side_token_id")
        if price is not None and price > MAX_CONFIRMED_LAG_REPRICING_YES_PRICE:
            blockers.append(
                f"confirmed_lag_yes_price_above_repricing_cap:{price:.3f}>{MAX_CONFIRMED_LAG_REPRICING_YES_PRICE:.3f}"
            )
            repriced = market_repriced_blocker(item, price, MAX_CONFIRMED_LAG_REPRICING_YES_PRICE, "confirmed_bucket_lag")
            if repriced:
                blockers.append(repriced)
        if not same_bucket(item.get("bucket_c"), item.get("actual_market_bucket")):
            blockers.append("confirmed_lag_actual_bucket_not_printed")
        if not same_bucket(item.get("bucket_c"), item.get("current_market_bucket")):
            blockers.append("confirmed_lag_current_bucket_not_target")
        upper_yes = safe_float(item.get("thermal_core_upper_neighbor_yes_probability"))
        lower_yes = safe_float(item.get("thermal_core_lower_neighbor_yes_probability"))
        upper_overpriced = upper_yes is not None and upper_yes >= MIN_CONFIRMED_LAG_UPPER_NEIGHBOR_YES
        lower_overpriced = lower_yes is not None and lower_yes >= MIN_CONFIRMED_LAG_LOWER_NEIGHBOR_YES
        if not (upper_overpriced or lower_overpriced):
            blockers.append("confirmed_lag_neighbor_not_overpriced")
        thermal_class = lower(item.get("thermal_core_class"))
        remaining_gain = safe_float(item.get("thermal_core_expected_remaining_gain_c"))
        warm60 = safe_float(item.get("thermal_core_warm_rate_60m_c_h"))
        spent_day = "post_peak_stall" in thermal_class or "slow_warm" in thermal_class
        little_left = remaining_gain is not None and remaining_gain <= MAX_CONFIRMED_LAG_REMAINING_GAIN_C
        slow_recent = warm60 is not None and warm60 <= MAX_CONFIRMED_LAG_WARM60_C_H
        if not (spent_day or (little_left and slow_recent)):
            blockers.append("confirmed_lag_day_not_spent_enough")
        if score < MIN_CONFIRMED_LAG_SCORE:
            blockers.append(f"score_below_confirmed_lag_floor:{score:.2f}<{MIN_CONFIRMED_LAG_SCORE:.2f}")
        if not blockers:
            decision = "pass_shadow_corridor"
            permission = "shadow_repricing_exit_candidate"
            reason = "printed bucket YES is cheap enough for repricing simulation, but confirmed_bucket_lag is not a live hold-to-settlement class"
            warnings.extend(
                [
                    "confirmed_bucket_lag_yes_lp_only",
                    "requires_exit_executor_before_live",
                    "do_not_hold_to_settlement",
                ]
            )
        elif (
            price is not None
            and MIN_PRICE <= price <= MAX_CONFIRMED_LAG_SHADOW_YES_PRICE
            and "missing_side_token_id" not in blockers
            and "thermal_source_conflict" not in blockers
            and not any(str(blocker).startswith("actual_temp_stale_for_live") for blocker in blockers)
        ):
            decision = "pass_shadow_corridor"
            permission = "shadow_priority"
            reason = "confirmed-lag setup is close, but at least one live proof failed"
            warnings.append("not_live_until_confirmed_lag_repricing_proof")

    elif label == "printed_bucket_market_lag" and side == "YES":
        blockers.extend(model_blockers)
        blockers.extend(window_blockers)
        if verdict != "printed_bucket_market_lag_review":
            blockers.append(f"review_verdict_not_printed_bucket_lag:{verdict or 'missing'}")
        if not has_token_for_side(item, side):
            blockers.append("missing_side_token_id")
        if price is not None and price > MAX_PRINTED_BUCKET_MARKET_LAG_SHADOW_YES_PRICE:
            blockers.append(
                f"printed_bucket_market_lag_yes_price_above_shadow_cap:"
                f"{price:.3f}>{MAX_PRINTED_BUCKET_MARKET_LAG_SHADOW_YES_PRICE:.3f}"
            )
            repriced = market_repriced_blocker(
                item,
                price,
                MAX_PRINTED_BUCKET_MARKET_LAG_SHADOW_YES_PRICE,
                "printed_bucket_market_lag",
            )
            if repriced:
                blockers.append(repriced)
        if not same_bucket(item.get("bucket_c"), item.get("actual_market_bucket")):
            blockers.append("printed_bucket_actual_bucket_not_printed")
        if not same_bucket(item.get("bucket_c"), item.get("current_market_bucket")):
            blockers.append("printed_bucket_current_bucket_not_target")
        if not blockers:
            decision = "pass_shadow_corridor"
            permission = "shadow_printed_bucket_market_lag"
            reason = "printed bucket YES is still cheap enough for market-lag repricing simulation; not live until exit proof"
            warnings.extend(
                [
                    "printed_bucket_market_lag_shadow_only",
                    "requires_exit_executor_before_live",
                    "do_not_hold_to_settlement",
                ]
            )

    elif label == "fast_warm_breakout" and side == "YES":
        warm60 = safe_float(item.get("thermal_core_warm_rate_60m_c_h"), 0.0) or 0.0
        if models_stale:
            blockers.append("models_stale_fast_warm_shadow_only")
        blockers.extend(window_blockers)
        if verdict != "touch_exit_review":
            blockers.append(f"review_verdict_not_touch_exit:{verdict or 'missing'}")
        if warm60 < MIN_FAST_WARM_RATE_C_H:
            blockers.append(f"warm60_below_touch_floor:{warm60:.2f}<{MIN_FAST_WARM_RATE_C_H:.2f}")
        if price is not None and price > MAX_FAST_WARM_TOUCH_PRICE:
            blockers.append(f"fast_warm_yes_price_above_touch_cap:{price:.3f}>{MAX_FAST_WARM_TOUCH_PRICE:.3f}")
            repriced = market_repriced_blocker(item, price, MAX_FAST_WARM_TOUCH_PRICE, "fast_warm_breakout")
            if repriced:
                blockers.append(repriced)
        if not blockers:
            decision = "pass_touch_exit_corridor"
            permission = "shadow_touch_exit"
            reason = "fast-warm YES is eligible only for touch/scalp simulation, never hold-to-settlement"
            warnings.append("needs_touch_exit_executor_before_live")
            if not has_token_for_side(item, side):
                warnings.append("missing_token_id_blocks_live_not_shadow")

    elif label == "yes_ladder_hot" and side == "YES":
        blockers.extend(window_blockers)
        if verdict != "yes_ladder_hot_review":
            blockers.append(f"review_verdict_not_yes_ladder_hot:{verdict or 'missing'}")
        if not has_token_for_side(item, side):
            blockers.append("missing_side_token_id")
        if price is not None and price > MAX_YES_LADDER_HOT_SHADOW_YES_PRICE:
            blockers.append(
                f"yes_ladder_hot_price_above_shadow_cap:{price:.3f}>{MAX_YES_LADDER_HOT_SHADOW_YES_PRICE:.3f}"
            )
            repriced = market_repriced_blocker(item, price, MAX_YES_LADDER_HOT_SHADOW_YES_PRICE, "yes_ladder_hot")
            if repriced:
                blockers.append(repriced)
        if not same_bucket(item.get("bucket_c"), item.get("actual_market_bucket")):
            blockers.append("yes_ladder_hot_bucket_not_printed")
        current_bucket = safe_float(item.get("current_market_bucket"))
        bucket = safe_float(item.get("bucket_c"))
        if current_bucket is None or bucket is None or round(current_bucket) < round(bucket):
            blockers.append("yes_ladder_hot_current_bucket_below_target")
        if not blockers:
            decision = "pass_shadow_corridor"
            permission = "shadow_yes_ladder_hot"
            reason = "touched-bucket YES ladder is eligible for paper repricing, but not live before exit proof"
            warnings.extend(
                [
                    "yes_ladder_hot_shadow_only",
                    "requires_exit_executor_before_live",
                    "do_not_auto_hold_to_settlement",
                ]
            )

    if label == "confirmed_bucket_lag" and side == "YES":
        item["yes_lp_trade_mode"] = "repricing_only"
        item["yes_lp_exit_required"] = True
        item["hold_to_settlement_allowed"] = False
        item["no_auto_execution"] = True
    if label == "printed_bucket_market_lag" and side == "YES":
        item["printed_bucket_trade_mode"] = "market_lag_repricing"
        item["printed_bucket_exit_required"] = True
        item["hold_to_settlement_allowed"] = False
        item["no_auto_execution"] = True
    if label == "yes_ladder_hot" and side == "YES":
        item["yes_ladder_trade_mode"] = "touched_bucket_repricing"
        item["yes_ladder_exit_required"] = True
        item["hold_to_settlement_allowed"] = False
        item["no_auto_execution"] = True

    scanner_live_eligible = decision == "pass_live_corridor"
    item["thermal_core_models_stale"] = bool(models_stale)
    item["model_spread_c"] = resolved_model_context.get("model_spread_c")
    item["model_spread_gate_status"] = "block" if model_blockers else "pass"
    item["model_spread_gate_reason"] = "; ".join(model_blockers or model_warnings) or "model_spread_ok"
    item["model_spread_context_date"] = resolved_model_context.get("model_context_date")
    item["model_spread_context_source"] = resolved_model_context.get("model_context_source")
    item["model_spread_context_icao"] = resolved_model_context.get("model_context_icao")
    item["model_spread_model_count"] = resolved_model_context.get("model_count")
    if active_window:
        item["thermal_core_active_window_confidence"] = active_window.get("confidence")
        item["thermal_core_active_warm_window_local"] = active_window.get("active_warm_window_local")
        item["thermal_core_peak_plateau_window_local"] = active_window.get("peak_plateau_window_local")
        item["thermal_core_post_peak_review_window_local"] = active_window.get("post_peak_review_window_local")
    if side == "NO" and price is not None:
        item.setdefault("no_price", price)
        item.setdefault("price", price)
        item.setdefault("yes_probability", round(max(0.0, min(1.0, 1.0 - price)), 6))
    elif side == "YES" and price is not None:
        item.setdefault("yes_price", price)
        item.setdefault("yes_probability", price)
        item.setdefault("price", price)

    if scanner_live_eligible:
        item["confidence"] = "high"
        item["priority"] = "high"
        item["operator_action"] = "THERMAL CORE live corridor: post-peak upper NO"
        item["rule_match"] = "thermal_core_live_corridor_post_peak_upper_NO"
        item["strategy"] = "Thermal Core"
        item["strategy_code"] = "THERMAL_CORE_LIVE_CORRIDOR"
        item["thermal_core_trade_permission"] = "live_micro_candidate"
        item["no_auto_execution"] = False

    item.update(
        {
            "thermal_core_corridor_decision": decision,
            "thermal_core_corridor_permission": permission,
            "thermal_core_corridor_reason": reason if not blockers else "; ".join(blockers),
            "thermal_core_corridor_blockers": blockers,
            "thermal_core_corridor_warnings": warnings,
            "thermal_core_corridor_price": price,
            "thermal_core_corridor_score": round(score, 3),
            "opportunity_timing": timing_status,
            "opportunity_timing_reason": timing_reason,
            "learning_bucket": "missed_repricing" if timing_status == "missed_repricing_too_late" else permission,
            "scanner_live_eligible": scanner_live_eligible,
            "scanner_block_reason": (
                ""
                if decision == "pass_live_corridor"
                else "thermal_core_corridor_not_live"
            ),
            "source": "thermal_core_live_corridor",
        }
    )
    return item


def build_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    models_stale: bool = False,
    forecast_history_json: Path = FORECAST_HISTORY_JSON,
    active_window_json: Path = ACTIVE_WINDOW_JSON,
    generated_at_dt: Optional[datetime] = None,
) -> list[Dict[str, Any]]:
    contexts = model_context_index(rows, forecast_history_json=forecast_history_json)
    windows = active_window_index(active_window_json)
    output = [
        classify_row(
            row,
            models_stale=models_stale,
            model_context=contexts.get(str(row.get("icao") or "").strip().upper()),
            active_window=windows.get(str(row.get("icao") or "").strip().upper()),
            generated_at_dt=generated_at_dt,
        )
        for row in rows
        if isinstance(row, Mapping)
    ]
    status_rank = {
        "pass_live_corridor": 0,
        "pass_shadow_corridor": 1,
        "pass_touch_exit_corridor": 2,
        "near_miss": 3,
        "block": 4,
    }
    output.sort(
        key=lambda row: (
            status_rank.get(str(row.get("thermal_core_corridor_decision")), 9),
            -float(row.get("thermal_core_corridor_score") or 0.0),
            float(row.get("thermal_core_corridor_price") or 99.0),
        )
    )
    return output


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    decisions = Counter(str(row.get("thermal_core_corridor_decision") or "unknown") for row in rows)
    labels = Counter(str(row.get("thermal_core_label") or "unknown") for row in rows)
    blockers: Counter[str] = Counter()
    timings = Counter(str(row.get("opportunity_timing") or "unknown") for row in rows)
    model_spread_gate = Counter(str(row.get("model_spread_gate_status") or "unknown") for row in rows)
    for row in rows:
        blockers.update(str(item) for item in (row.get("thermal_core_corridor_blockers") or []))
    return {
        "rows": len(rows),
        "pass_live_corridor": decisions.get("pass_live_corridor", 0),
        "pass_shadow_corridor": decisions.get("pass_shadow_corridor", 0),
        "pass_touch_exit_corridor": decisions.get("pass_touch_exit_corridor", 0),
        "near_miss": decisions.get("near_miss", 0),
        "blocked": decisions.get("block", 0),
        "by_decision": dict(decisions),
        "by_label": dict(labels),
        "by_opportunity_timing": dict(timings),
        "by_model_spread_gate": dict(model_spread_gate),
        "tradable_now": timings.get("tradable_now", 0),
        "missed_repricing_too_late": timings.get("missed_repricing_too_late", 0),
        "too_expensive_now": timings.get("too_expensive_now", 0),
        "top_blockers": dict(blockers.most_common(12)),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Live Corridor",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only corridor**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Live-corridor pass: **{summary.get('pass_live_corridor')}**",
        f"- Shadow-corridor pass: **{summary.get('pass_shadow_corridor')}**",
        f"- Touch-exit pass: **{summary.get('pass_touch_exit_corridor')}**",
        f"- Tradable now: **{summary.get('tradable_now')}**",
        f"- Missed repricing / too late: **{summary.get('missed_repricing_too_late')}**",
        f"- Near miss: **{summary.get('near_miss')}**",
        f"- Blocked: **{summary.get('blocked')}**",
        "",
        "| Decision | Permission | Score | Class | Side | City | Bucket | Price | Timing | Reason |",
        "|---|---|---:|---|---|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('thermal_core_corridor_decision')} | {row.get('thermal_core_corridor_permission')} | "
            f"{row.get('thermal_core_corridor_score')} | {row.get('thermal_core_label')} | {row.get('side')} | "
            f"{row.get('city')} / {row.get('icao')} | {row.get('bucket_c')} | "
            f"{row.get('thermal_core_corridor_price')} | {row.get('opportunity_timing')} | "
            f"{row.get('thermal_core_corridor_reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def build_payload(
    *,
    input_json: Path = INPUT_JSON,
    generated_at_utc: Optional[str] = None,
    models_stale: Optional[bool] = None,
    forecast_history_json: Path = FORECAST_HISTORY_JSON,
    active_window_json: Path = ACTIVE_WINDOW_JSON,
) -> Dict[str, Any]:
    source = read_json(input_json, {})
    rows = source.get("rows") if isinstance(source.get("rows"), list) else []
    resolved_models_stale = runtime_models_stale() if models_stale is None else bool(models_stale)
    resolved_generated_at = generated_at_utc or now_utc()
    generated_at_dt = parse_utc_datetime(resolved_generated_at)
    corridor_rows = build_rows(
        rows,
        models_stale=resolved_models_stale,
        forecast_history_json=forecast_history_json,
        active_window_json=active_window_json,
        generated_at_dt=generated_at_dt,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": resolved_generated_at,
        "mode": "thermal_core_live_corridor_read_only",
        "policy": {
            "min_price": MIN_PRICE,
            "max_no_live_price": MAX_NO_LIVE_PRICE,
            "base_max_no_live_price": BASE_MAX_NO_LIVE_PRICE,
            "a_plus_max_no_live_price": A_PLUS_MAX_NO_LIVE_PRICE,
            "min_post_peak_a_plus_no_score": MIN_POST_PEAK_A_PLUS_NO_SCORE,
            "max_confirmed_lag_repricing_yes_price": MAX_CONFIRMED_LAG_REPRICING_YES_PRICE,
            "max_printed_bucket_market_lag_shadow_yes_price": MAX_PRINTED_BUCKET_MARKET_LAG_SHADOW_YES_PRICE,
            "max_confirmed_lag_shadow_yes_price": MAX_CONFIRMED_LAG_SHADOW_YES_PRICE,
            "max_yes_ladder_hot_shadow_yes_price": MAX_YES_LADDER_HOT_SHADOW_YES_PRICE,
            "max_fast_warm_touch_price": MAX_FAST_WARM_TOUCH_PRICE,
            "min_post_peak_no_score": MIN_POST_PEAK_NO_SCORE,
            "min_post_peak_no_local_hour": MIN_POST_PEAK_NO_LOCAL_HOUR,
            "min_us_f_post_peak_no_local_hour": MIN_US_F_POST_PEAK_NO_LOCAL_HOUR,
            "min_post_peak_stall_h": MIN_POST_PEAK_STALL_H,
            "min_confirmed_lag_score": MIN_CONFIRMED_LAG_SCORE,
            "min_confirmed_lag_upper_neighbor_yes": MIN_CONFIRMED_LAG_UPPER_NEIGHBOR_YES,
            "max_confirmed_lag_remaining_gain_c": MAX_CONFIRMED_LAG_REMAINING_GAIN_C,
            "max_confirmed_lag_warm60_c_h": MAX_CONFIRMED_LAG_WARM60_C_H,
            "min_fast_warm_rate_c_h": MIN_FAST_WARM_RATE_C_H,
            "max_live_actual_temp_age_min": MAX_LIVE_ACTUAL_TEMP_AGE_MIN,
            "max_live_model_spread_c": MAX_LIVE_MODEL_SPREAD_C,
            "warn_model_spread_c": WARN_MODEL_SPREAD_C,
        },
        "source_paths": {
            "thermal_core_quote_enricher": str(input_json),
            "thermal_core_active_window_audit": str(active_window_json),
        },
        "runtime_context": {
            "models_stale": resolved_models_stale,
        },
        "summary": summarize(corridor_rows),
        "rows": corridor_rows,
    }


def run_thermal_core_live_corridor(
    *,
    input_json: Path = INPUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    active_window_json: Path = ACTIVE_WINDOW_JSON,
) -> Dict[str, Any]:
    payload = build_payload(input_json=input_json, active_window_json=active_window_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_thermal_core_live_corridor()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_live_corridor "
        f"rows={summary.get('rows')} "
        f"live_pass={summary.get('pass_live_corridor')} "
        f"shadow_pass={summary.get('pass_shadow_corridor')} "
        f"touch_pass={summary.get('pass_touch_exit_corridor')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
