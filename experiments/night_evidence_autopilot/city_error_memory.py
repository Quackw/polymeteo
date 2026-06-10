from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence


def classify_error_pattern(row: Dict[str, Any]) -> str:
    flags = set(extract_flags(row.get("source_conflict_flags_at_issue") or row.get("conflict_flags_at_issue")))
    forecast = _safe_float(row.get("issued_forecast_max"))
    actual = _safe_float(row.get("actual_daymax"))
    error = _safe_float(row.get("tmax_absolute_error"))
    if error is None and forecast is not None and actual is not None:
        error = forecast - actual
    model_spread = _safe_float(row.get("model_spread_at_issue"))
    metar_age = _safe_float(row.get("metar_age_at_issue"))

    if bool(row.get("false_upside_after_closeout_flag")) or "forecast_above_daymax_after_peak" in flags:
        return "false_upside_after_closeout"
    if {"wu_metar_divergence", "taf_conflict", "pws_metar_divergence", "consensus_local_hotspot", "nowcast_conflict"} & flags:
        return "source_mismatch"
    if model_spread is not None and model_spread >= 2.5:
        return "model_spread_miss"
    if metar_age is not None and metar_age >= 45:
        return "stale_source_risk"
    if error is not None and error >= 1.0:
        return "overheat"
    if error is not None and error <= -1.0:
        return "underheat"
    return "normal_error_band"


def build_city_error_memory_rows(source_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in source_rows:
        icao = str(row.get("icao") or "")
        if icao:
            grouped[icao].append(row)

    memory_rows: List[Dict[str, Any]] = []
    for icao, rows in sorted(grouped.items()):
        pattern_counts = Counter(classify_error_pattern(row) for row in rows)
        top_pattern, top_count = pattern_counts.most_common(1)[0]
        errors = [_forecast_error(row) for row in rows]
        errors = [value for value in errors if value is not None]
        abs_errors = [abs(value) for value in errors]
        city_name = first_non_empty((row.get("city") or row.get("name") for row in rows), icao)
        memory_rows.append(
            {
                "icao": icao,
                "city": city_name,
                "sample_size": len(rows),
                "avg_forecast_error_c": fmt(avg(errors)),
                "avg_abs_forecast_error_c": fmt(avg(abs_errors)),
                "top_error_pattern": top_pattern,
                "top_error_count": top_count,
                "overheat_count": pattern_counts.get("overheat", 0),
                "underheat_count": pattern_counts.get("underheat", 0),
                "false_upside_count": pattern_counts.get("false_upside_after_closeout", 0),
                "source_mismatch_count": pattern_counts.get("source_mismatch", 0),
                "stale_source_count": pattern_counts.get("stale_source_risk", 0),
                "model_spread_miss_count": pattern_counts.get("model_spread_miss", 0),
                "corrective_hint": corrective_hint_for(icao, top_pattern, pattern_counts),
                "safe_use": safe_city_memory_use(top_pattern, len(rows)),
            }
        )
    return memory_rows


def corrective_hint_for(icao: str, top_pattern: str, counts: Counter[str]) -> str:
    if top_pattern == "false_upside_after_closeout":
        return "after peak, suppress upside narrative unless fresh observed max confirms it"
    if top_pattern == "source_mismatch":
        if icao == "EGLC":
            return "keep settlement-station proof first; do not trust breakout without closeout evidence"
        if icao == "LLBG":
            return "separate airport/local hotspot and sea-breeze cap before raising confidence"
        if icao == "LTFM":
            return "keep support noise shadow-only; require observed max path for stronger tone"
        return "require primary-source agreement before stronger confidence or card wording"
    if top_pattern == "model_spread_miss":
        return "cap confidence and show model spread only as support, not decision authority"
    if top_pattern == "stale_source_risk":
        return "downgrade freshness and avoid alert escalation until fresh observation returns"
    if top_pattern == "overheat":
        return "watch systematic overforecast; prefer upper-tail caution in similar regimes"
    if top_pattern == "underheat":
        return "watch systematic underforecast; check late warm-up and local heat retention"
    if counts.get("source_mismatch", 0) >= 2:
        return "monitor source agreement drift even if average error is small"
    return "keep as evidence; no policy change without repeated pattern"


def safe_city_memory_use(top_pattern: str, sample_size: int) -> str:
    if sample_size < 5:
        return "low_sample_shadow"
    if top_pattern in {"false_upside_after_closeout", "source_mismatch", "stale_source_risk"}:
        return "guardrail_hint_only"
    if top_pattern in {"overheat", "underheat", "model_spread_miss"}:
        return "shadow_calibration_hint"
    return "audit_memory_ok"


def extract_flags(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if isinstance(value, str):
        if "|" in value:
            return [part for part in value.split("|") if part]
        if "," in value:
            return [part.strip() for part in value.split(",") if part.strip()]
        return [value] if value else []
    return []


def _forecast_error(row: Dict[str, Any]) -> Optional[float]:
    forecast = _safe_float(row.get("issued_forecast_max"))
    actual = _safe_float(row.get("actual_daymax"))
    if forecast is not None and actual is not None:
        return forecast - actual
    error = _safe_float(row.get("tmax_absolute_error"))
    return error


def avg(values: Sequence[float]) -> Optional[float]:
    clean = [value for value in values if value is not None and math.isfinite(value)]
    if not clean:
        return None
    return sum(clean) / len(clean)


def first_non_empty(values: Iterable[Any], fallback: str) -> str:
    for value in values:
        if value not in {None, ""}:
            return str(value)
    return fallback


def _safe_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def fmt(value: Any, digits: int = 2) -> str:
    parsed = _safe_float(value)
    if parsed is None:
        return ""
    return f"{parsed:.{digits}f}"

