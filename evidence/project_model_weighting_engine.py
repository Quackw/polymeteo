from __future__ import annotations

"""
Shadow-only inverse-error weighting engine for model families.

The engine consumes model performance summaries and writes auditable model
weights. It does not route live forecasts and it must remain safe when model
history is sparse, missing, or broadly poor.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

from evidence.project_model_performance_analyzer import (
    DEFAULT_BAD_MAE_THRESHOLD_C,
    DEFAULT_MAE_FLOOR_C,
    DEFAULT_POWER,
    DEFAULT_PRIOR_MAE_C,
    DEFAULT_PRIOR_STRENGTH,
    DEFAULT_SOURCE_VERIFICATION_PATH,
    analyze_model_performance,
)
from project_paths import BASE_DIR


DEFAULT_MODEL_WEIGHTS_PATH = BASE_DIR / "data" / "model_weights.json"
DEFAULT_ACTIVE_WINDOW_DAYS = 30
MODEL_WEIGHTS_VERSION = "v1"

# Reporting universe only. The engine never invents weights for families that
# have no verified model-level history for a station.
DEFAULT_MODEL_FAMILY_UNIVERSE = (
    "ecmwf_ifs025",
    "gfs_seamless",
    "icon_seamless",
    "meteoblue",
    "jma_msm",
    "cma_grapes_global",
    "dwd_icon_eu",
    "ukmo_global",
    "gem_global",
    "arpege_global",
    "hrrr",
    "nam",
    "open_meteo",
)


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if result != result or result in (float("inf"), float("-inf")):
        return None
    return result


def _round_weights_strict(weights: Mapping[str, float], digits: int = 6) -> Dict[str, float]:
    if not weights:
        return {}
    ordered = sorted(weights)
    rounded = {key: round(float(weights[key]), digits) for key in ordered}
    last_key = ordered[-1]
    rounded[last_key] = round(rounded[last_key] + (1.0 - sum(rounded.values())), digits)
    return rounded


def inverse_error_weights_from_mae(
    mae_by_model: Mapping[str, Any],
    *,
    power: float = DEFAULT_POWER,
    mae_floor_c: float = DEFAULT_MAE_FLOOR_C,
) -> Dict[str, float]:
    """Return IEW-normalized weights from model MAE values.

    Formula:
        weight_i = (1 / max(MAE_i, floor)) ** p / sum(scores)
    """
    scores: Dict[str, float] = {}
    for model_family, mae_value in mae_by_model.items():
        mae = _safe_float(mae_value)
        family = str(model_family or "").strip()
        if not family or mae is None or mae < 0:
            continue
        scoring_mae = max(mae, mae_floor_c)
        scores[family] = (1.0 / scoring_mae) ** power
    total = sum(scores.values())
    if total <= 0:
        return {}
    return _round_weights_strict({family: score / total for family, score in scores.items()})


def _select_window(summary: Mapping[str, Any], active_window_days: int) -> Mapping[str, Any]:
    windows = summary.get("windows") if isinstance(summary.get("windows"), Mapping) else {}
    preferred = windows.get(str(int(active_window_days)))
    if isinstance(preferred, Mapping):
        return preferred
    for fallback_window in ("30", "14"):
        fallback = windows.get(fallback_window)
        if isinstance(fallback, Mapping):
            return fallback
    return {}


def _station_weight_record(
    icao: str,
    city_payload: Mapping[str, Any],
    *,
    active_window_days: int,
    power: float,
    mae_floor_c: float,
    bad_mae_threshold_c: float,
) -> Dict[str, Any]:
    models = city_payload.get("models") if isinstance(city_payload.get("models"), Mapping) else {}
    mae_by_model: Dict[str, float] = {}
    for model_family, metric in models.items():
        if not isinstance(metric, Mapping):
            continue
        smoothed_mae = _safe_float(metric.get("smoothed_mae_c"))
        if smoothed_mae is None:
            continue
        mae_by_model[str(model_family)] = smoothed_mae

    weights = inverse_error_weights_from_mae(mae_by_model, power=power, mae_floor_c=mae_floor_c)
    fallback_required = bool(city_payload.get("fallback_required"))
    reason_codes = list(city_payload.get("reason_codes") or [])

    if not models:
        fallback_required = True
        reason_codes.append("no_model_level_history")
    elif all((_safe_float(value) or 0.0) >= bad_mae_threshold_c for value in mae_by_model.values()):
        fallback_required = True
        reason_codes.append("all_models_bad_stats")

    return {
        "icao": icao,
        "active_window_days": int(active_window_days),
        "weights": weights,
        "weight_sum": 1.0 if weights else 0.0,
        "fallback_required": fallback_required,
        "quality_flag": "fallback_primary_backup" if fallback_required else "weighted_consensus_candidate",
        "reason_codes": sorted(set(reason_codes)),
        "model_count": len(weights),
        "models": dict(models),
    }


def build_model_weights_artifact(
    performance_summary: Mapping[str, Any],
    *,
    active_window_days: int = DEFAULT_ACTIVE_WINDOW_DAYS,
    power: float = DEFAULT_POWER,
    mae_floor_c: float = DEFAULT_MAE_FLOOR_C,
    bad_mae_threshold_c: float = DEFAULT_BAD_MAE_THRESHOLD_C,
    model_family_universe: Sequence[str] = DEFAULT_MODEL_FAMILY_UNIVERSE,
) -> Dict[str, Any]:
    station_payloads = _select_window(performance_summary, active_window_days)
    stations: Dict[str, Dict[str, Any]] = {}
    for icao, city_payload in sorted(station_payloads.items()):
        if not isinstance(city_payload, Mapping):
            continue
        stations[str(icao)] = _station_weight_record(
            str(icao),
            city_payload,
            active_window_days=active_window_days,
            power=power,
            mae_floor_c=mae_floor_c,
            bad_mae_threshold_c=bad_mae_threshold_c,
        )

    return {
        "version": MODEL_WEIGHTS_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_summary_as_of_utc": performance_summary.get("as_of_utc") or "",
        "source_path": performance_summary.get("source_path") or str(DEFAULT_SOURCE_VERIFICATION_PATH),
        "active_window_days": int(active_window_days),
        "config": {
            "method": "inverse_error_weighting",
            "power": power,
            "mae_floor_c": mae_floor_c,
            "bad_mae_threshold_c": bad_mae_threshold_c,
            "model_family_universe": list(model_family_universe),
        },
        "stations": stations,
        "station_count": len(stations),
        "fallback_station_count": sum(1 for item in stations.values() if item.get("fallback_required")),
    }


def save_model_weights_artifact(artifact: Mapping[str, Any], output_path: Path = DEFAULT_MODEL_WEIGHTS_PATH) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(artifact, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return output_path


def load_model_weights(path: Path = DEFAULT_MODEL_WEIGHTS_PATH) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def recalculate_model_weights(
    rows: Optional[Iterable[Mapping[str, Any]]] = None,
    *,
    source_path: Path = DEFAULT_SOURCE_VERIFICATION_PATH,
    output_path: Path = DEFAULT_MODEL_WEIGHTS_PATH,
    as_of: Any = None,
    active_window_days: int = DEFAULT_ACTIVE_WINDOW_DAYS,
    windows_days: Sequence[int] = (14, 30),
    prior_mae_c: float = DEFAULT_PRIOR_MAE_C,
    prior_strength: float = DEFAULT_PRIOR_STRENGTH,
    power: float = DEFAULT_POWER,
    mae_floor_c: float = DEFAULT_MAE_FLOOR_C,
    bad_mae_threshold_c: float = DEFAULT_BAD_MAE_THRESHOLD_C,
    write: bool = True,
) -> Dict[str, Any]:
    summary = analyze_model_performance(
        rows,
        path=source_path,
        as_of=as_of,
        windows_days=windows_days,
        prior_mae_c=prior_mae_c,
        prior_strength=prior_strength,
        power=power,
        mae_floor_c=mae_floor_c,
        bad_mae_threshold_c=bad_mae_threshold_c,
    )
    artifact = build_model_weights_artifact(
        summary,
        active_window_days=active_window_days,
        power=power,
        mae_floor_c=mae_floor_c,
        bad_mae_threshold_c=bad_mae_threshold_c,
    )
    if write:
        saved_path = save_model_weights_artifact(artifact, output_path=output_path)
        artifact["output_path"] = str(saved_path)
    return artifact
