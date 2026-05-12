"""Shadow-only Dynamic Error Balancing helpers for forecast ensembles.

This module adapts the DEB idea at the concept level: model families are first
deduplicated, then weighted by recent error. It is intentionally independent
from trading/execution code.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Mapping, Optional


@dataclass(frozen=True)
class DebSourceWeight:
    source: str
    family: str
    forecast_c: float
    sample_size: int
    mae_c: Optional[float]
    weight: float


@dataclass(frozen=True)
class DebBlend:
    blended_tmax_c: Optional[float]
    source_count: int
    family_count: int
    spread_c: Optional[float]
    weights: tuple[DebSourceWeight, ...]
    status: str


FAMILY_PRIORITY = {
    "icond2": 40,
    "iconeu": 30,
    "icon": 20,
    "hrrr": 40,
    "rap": 35,
    "rdps": 35,
    "hrdps": 40,
    "gdps": 30,
    "gem": 20,
    "ecmwfaifs": 35,
    "aifs": 35,
    "ecmwf": 30,
    "gfs": 30,
    "gefs": 30,
    "jma": 30,
    "metar": 50,
    "taf": 45,
    "wu": 45,
    "openmeteo": 15,
}


def safe_float(value: Any) -> Optional[float]:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def normalize_source_name(name: str) -> str:
    return (
        str(name or "")
        .strip()
        .lower()
        .replace(" ", "")
        .replace("_", "")
        .replace("-", "")
        .replace("/", "")
    )


def model_family(name: str) -> str:
    normalized = normalize_source_name(name)
    if normalized in {"icon", "iconeu", "icond2"}:
        return "dwd_icon"
    if normalized in {"gem", "gdps", "rdps", "hrdps"}:
        return "eccc_gem"
    if normalized in {"ecmwfaifs", "aifs"}:
        return "ecmwf_aifs"
    if normalized in {"ecmwf", "ecmwfifs"}:
        return "ecmwf_ifs"
    if normalized in {"gfs", "gefs"}:
        return "noaa_global"
    if normalized in {"hrrr", "rap"}:
        return "noaa_short_range"
    return normalized or str(name or "").strip().lower()


def model_priority(name: str) -> int:
    return FAMILY_PRIORITY.get(normalize_source_name(name), 10)


def collapse_model_families(current_forecasts: Mapping[str, Any]) -> Dict[str, float]:
    """Return one representative per model family.

    Regional/high-resolution representatives replace broad global family members
    when both are present.
    """

    representatives: Dict[str, tuple[int, str, float]] = {}
    for source, value in current_forecasts.items():
        forecast = safe_float(value)
        if forecast is None:
            continue
        family = model_family(source)
        priority = model_priority(source)
        current = representatives.get(family)
        if current is None or priority > current[0]:
            representatives[family] = (priority, str(source), forecast)
    return {source: forecast for _, source, forecast in representatives.values()}


def _error_stat_for(source: str, error_stats: Mapping[str, Mapping[str, Any]]) -> Mapping[str, Any]:
    normalized = normalize_source_name(source)
    family = model_family(source)
    for key in (source, normalized, family):
        stat = error_stats.get(key)
        if isinstance(stat, Mapping):
            return stat
    return {}


def inverse_error_weights(
    forecasts: Mapping[str, Any],
    *,
    error_stats: Optional[Mapping[str, Mapping[str, Any]]] = None,
    min_mae_c: float = 0.35,
    min_sample_size: int = 5,
    power: float = 1.5,
) -> tuple[DebSourceWeight, ...]:
    """Build normalized weights from recent MAE stats.

    If a source has too little history, it stays in the blend but receives a
    conservative pseudo-MAE so it cannot dominate.
    """

    error_stats = error_stats or {}
    collapsed = collapse_model_families(forecasts)
    raw_rows = []
    for source, forecast in collapsed.items():
        stat = _error_stat_for(source, error_stats)
        sample_size = int(safe_float(stat.get("sample_size")) or 0)
        mae = safe_float(stat.get("mae_c") or stat.get("mae") or stat.get("MAE"))
        effective_mae = mae
        if effective_mae is None or sample_size < int(min_sample_size):
            effective_mae = max(2.5, float(min_mae_c))
        effective_mae = max(float(effective_mae), float(min_mae_c))
        raw_weight = 1.0 / (effective_mae**float(power))
        raw_rows.append((source, forecast, sample_size, mae, raw_weight))

    total = sum(row[4] for row in raw_rows)
    if total <= 0:
        return tuple()

    weights = []
    for source, forecast, sample_size, mae, raw_weight in raw_rows:
        weights.append(
            DebSourceWeight(
                source=source,
                family=model_family(source),
                forecast_c=round(float(forecast), 3),
                sample_size=sample_size,
                mae_c=round(float(mae), 3) if mae is not None else None,
                weight=round(raw_weight / total, 6),
            )
        )
    return tuple(sorted(weights, key=lambda item: (-item.weight, item.source)))


def blend_forecasts_deb(
    current_forecasts: Mapping[str, Any],
    *,
    error_stats: Optional[Mapping[str, Mapping[str, Any]]] = None,
    min_sample_size: int = 5,
) -> DebBlend:
    weights = inverse_error_weights(
        current_forecasts,
        error_stats=error_stats,
        min_sample_size=min_sample_size,
    )
    if not weights:
        return DebBlend(None, 0, 0, None, tuple(), "no_valid_sources")

    blended = sum(item.forecast_c * item.weight for item in weights)
    values = [item.forecast_c for item in weights]
    spread = max(values) - min(values) if len(values) >= 2 else None
    history_ready = sum(1 for item in weights if item.sample_size >= min_sample_size)
    if history_ready == len(weights):
        status = "weighted_by_recent_error"
    elif history_ready:
        status = "partial_history_conservative"
    else:
        status = "equalish_fallback_no_history"
    return DebBlend(
        blended_tmax_c=round(blended, 3),
        source_count=len([safe_float(v) for v in current_forecasts.values() if safe_float(v) is not None]),
        family_count=len(weights),
        spread_c=round(spread, 3) if spread is not None else None,
        weights=weights,
        status=status,
    )
