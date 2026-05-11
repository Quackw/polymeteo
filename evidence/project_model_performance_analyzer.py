from __future__ import annotations

"""
Shadow-only model performance analyzer for dynamic forecast weighting.

This module turns source verification history into per-airport/per-model error
metrics. It intentionally does not change live forecasts or trading decisions.
The output is designed for the later weighting engine and for operator review.
"""

import json
import math
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from project_paths import BASE_DIR


DEFAULT_SOURCE_VERIFICATION_PATH = BASE_DIR / "data" / "source_verification.jsonl"
DEFAULT_WINDOWS_DAYS = (14, 30)
DEFAULT_PRIOR_MAE_C = 2.0
DEFAULT_PRIOR_STRENGTH = 6.0
DEFAULT_MAE_FLOOR_C = 0.35
DEFAULT_BAD_MAE_THRESHOLD_C = 4.0
DEFAULT_POWER = 2.0


@dataclass(frozen=True)
class ModelErrorObservation:
    icao: str
    model_family: str
    abs_error_c: float
    issued_at_utc: str = ""
    date_local: str = ""
    row_id: str = ""
    forecast_max_c: Optional[float] = None
    actual_daymax_c: Optional[float] = None

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ModelPerformanceMetric:
    icao: str
    model_family: str
    window_days: int
    sample_size: int
    effective_sample_size: float
    mae_c: float
    recency_weighted_mae_c: float
    smoothed_mae_c: float
    inverse_error_score: float
    reliability_score: float
    low_sample: bool
    fallback_candidate: bool
    first_date_local: str
    last_date_local: str

    def as_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        for key in (
            "effective_sample_size",
            "mae_c",
            "recency_weighted_mae_c",
            "smoothed_mae_c",
            "inverse_error_score",
            "reliability_score",
        ):
            payload[key] = round(float(payload[key]), 6)
        return payload


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "?", "nan", "NaN"):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(result) or math.isinf(result):
        return None
    return result


def _first_float(mapping: Mapping[str, Any], keys: Sequence[str]) -> Optional[float]:
    for key in keys:
        value = _safe_float(mapping.get(key))
        if value is not None:
            return value
    return None


def normalize_model_family(value: Any) -> str:
    family = str(value or "").strip().lower()
    family = family.replace(" ", "_").replace("-", "_")
    while "__" in family:
        family = family.replace("__", "_")
    return family.strip("_")


def _normalize_icao(value: Any) -> str:
    return str(value or "").strip().upper()


def _parse_datetime(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime.combine(value, time(12, 0), tzinfo=timezone.utc)
    else:
        text = str(value or "").strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = f"{text[:-1]}+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            try:
                parsed_date = date.fromisoformat(text[:10])
            except ValueError:
                return None
            parsed = datetime.combine(parsed_date, time(12, 0), tzinfo=timezone.utc)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _observation_datetime(observation: ModelErrorObservation) -> Optional[datetime]:
    return _parse_datetime(observation.issued_at_utc) or _parse_datetime(observation.date_local)


def _row_time_fields(row: Mapping[str, Any]) -> Tuple[str, str]:
    issued_at = str(row.get("issued_at_utc") or row.get("timestamp_utc") or row.get("timestamp") or "")
    date_local = str(row.get("date_local") or row.get("local_date") or "")
    return issued_at, date_local


def _actual_daymax(row: Mapping[str, Any]) -> Optional[float]:
    return _first_float(row, ("actual_daymax", "actual_daymax_c", "truth_daymax", "real_max", "observed_max"))


def _error_from_payload(payload: Any, actual: Optional[float]) -> Tuple[Optional[float], Optional[float]]:
    if isinstance(payload, Mapping):
        abs_error = _first_float(
            payload,
            (
                "err",
                "abs_err",
                "abs_error",
                "absolute_error",
                "abs_error_c",
                "tmax_absolute_error",
                "mae",
                "mae_c",
            ),
        )
        if abs_error is None:
            signed_error = _first_float(payload, ("error", "error_c", "tmax_error"))
            if signed_error is not None:
                abs_error = abs(signed_error)
        forecast = _first_float(
            payload,
            (
                "forecast_max",
                "forecast_max_c",
                "predicted_max",
                "prediction",
                "value",
                "max",
                "tmax",
            ),
        )
    else:
        abs_error = abs(_safe_float(payload) or 0.0) if _safe_float(payload) is not None else None
        forecast = None

    if abs_error is None and forecast is not None and actual is not None:
        abs_error = abs(forecast - actual)
    return abs_error, forecast


def _prediction_maps(row: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    maps: List[Mapping[str, Any]] = []
    for key in ("model_predictions", "model_maxes", "model_forecasts", "model_forecast_maxes"):
        value = row.get(key)
        if isinstance(value, Mapping):
            maps.append(value)
    models = row.get("models")
    if isinstance(models, Mapping):
        for key in ("maxes", "model_maxes", "predictions", "forecasts"):
            value = models.get(key)
            if isinstance(value, Mapping):
                maps.append(value)
    return maps


def extract_model_error_observations(row: Mapping[str, Any]) -> List[ModelErrorObservation]:
    """Extract per-model error observations from one verification row.

    Current production rows may only contain a final primary forecast error. Such
    rows are skipped because they cannot honestly rank individual model families.
    Future enriched rows can expose either model-level errors or model-level
    predictions plus actual daymax; both shapes are supported.
    """
    icao = _normalize_icao(row.get("icao") or row.get("station") or row.get("airport"))
    if not icao:
        return []

    issued_at, date_local = _row_time_fields(row)
    actual = _actual_daymax(row)
    row_id = str(row.get("row_id") or "")
    observations: List[ModelErrorObservation] = []
    seen_families = set()

    def add_observation(model_name: Any, abs_error: Optional[float], forecast: Optional[float] = None) -> None:
        family = normalize_model_family(model_name)
        if not family or family in seen_families or abs_error is None:
            return
        if abs_error < 0:
            return
        seen_families.add(family)
        observations.append(
            ModelErrorObservation(
                icao=icao,
                model_family=family,
                abs_error_c=float(abs_error),
                issued_at_utc=issued_at,
                date_local=date_local,
                row_id=row_id,
                forecast_max_c=forecast,
                actual_daymax_c=actual,
            )
        )

    direct_family = row.get("model_family") or row.get("source_model") or row.get("model")
    if direct_family:
        abs_error, forecast = _error_from_payload(row, actual)
        add_observation(direct_family, abs_error, forecast)

    models_performance = row.get("models_performance")
    if isinstance(models_performance, Mapping):
        for model_name, payload in models_performance.items():
            abs_error, forecast = _error_from_payload(payload, actual)
            add_observation(model_name, abs_error, forecast)

    for key in ("model_errors", "model_abs_errors", "model_error_by_family", "source_model_errors"):
        value = row.get(key)
        if not isinstance(value, Mapping):
            continue
        for model_name, payload in value.items():
            abs_error, forecast = _error_from_payload(payload, actual)
            add_observation(model_name, abs_error, forecast)

    if actual is not None:
        for model_map in _prediction_maps(row):
            for model_name, forecast_value in model_map.items():
                forecast = _safe_float(forecast_value)
                if forecast is None:
                    continue
                add_observation(model_name, abs(forecast - actual), forecast)

    return observations


def load_jsonl_rows(path: Path = DEFAULT_SOURCE_VERIFICATION_PATH) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            rows.append(item)
    return rows


def load_model_error_observations(path: Path = DEFAULT_SOURCE_VERIFICATION_PATH) -> List[ModelErrorObservation]:
    observations: List[ModelErrorObservation] = []
    for row in load_jsonl_rows(path):
        observations.extend(extract_model_error_observations(row))
    return observations


def _half_life_for_window(window_days: int) -> float:
    return 7.0 if int(window_days) <= 14 else 14.0


def _decay_weight(age_days: float, half_life_days: float) -> float:
    if half_life_days <= 0:
        return 1.0
    return 0.5 ** (max(0.0, age_days) / half_life_days)


def _metric_from_group(
    *,
    icao: str,
    model_family: str,
    window_days: int,
    observations: Sequence[Tuple[ModelErrorObservation, float]],
    prior_mae_c: float,
    prior_strength: float,
    mae_floor_c: float,
    bad_mae_threshold_c: float,
    min_effective_sample_size: float,
    power: float,
) -> ModelPerformanceMetric:
    errors = [float(obs.abs_error_c) for obs, _ in observations]
    weights = [float(weight) for _, weight in observations]
    sample_size = len(errors)
    effective_n = sum(weights)
    mae = sum(errors) / sample_size if sample_size else prior_mae_c
    if effective_n > 0:
        recency_mae = sum(error * weight for error, weight in zip(errors, weights)) / effective_n
    else:
        recency_mae = mae
    smoothed = ((effective_n * recency_mae) + (prior_strength * prior_mae_c)) / (effective_n + prior_strength)
    scoring_mae = max(smoothed, mae_floor_c)
    inverse_score = (1.0 / scoring_mae) ** power
    reliability = 1.0 / (1.0 + smoothed)
    dates = [obs.date_local for obs, _ in observations if obs.date_local]
    low_sample = effective_n < min_effective_sample_size
    fallback_candidate = low_sample or smoothed >= bad_mae_threshold_c
    return ModelPerformanceMetric(
        icao=icao,
        model_family=model_family,
        window_days=int(window_days),
        sample_size=sample_size,
        effective_sample_size=effective_n,
        mae_c=mae,
        recency_weighted_mae_c=recency_mae,
        smoothed_mae_c=smoothed,
        inverse_error_score=inverse_score,
        reliability_score=reliability,
        low_sample=low_sample,
        fallback_candidate=fallback_candidate,
        first_date_local=min(dates) if dates else "",
        last_date_local=max(dates) if dates else "",
    )


def _normalize_scores(scores: Mapping[str, float]) -> Dict[str, float]:
    usable = {key: max(0.0, float(value)) for key, value in scores.items() if value is not None}
    if not usable:
        return {}
    total = sum(usable.values())
    if total <= 0:
        uniform = 1.0 / len(usable)
        return {key: uniform for key in sorted(usable)}
    ordered = sorted(usable)
    weights = {key: usable[key] / total for key in ordered}
    last_key = ordered[-1]
    weights[last_key] += 1.0 - sum(weights.values())
    return weights


def _round_weights_strict(weights: Mapping[str, float], digits: int = 6) -> Dict[str, float]:
    if not weights:
        return {}
    ordered = sorted(weights)
    rounded = {key: round(float(weights[key]), digits) for key in ordered}
    last_key = ordered[-1]
    rounded[last_key] = round(rounded[last_key] + (1.0 - sum(rounded.values())), digits)
    return rounded


def compute_preview_inverse_error_weights(
    metrics: Sequence[ModelPerformanceMetric],
    *,
    bad_mae_threshold_c: float = DEFAULT_BAD_MAE_THRESHOLD_C,
) -> Tuple[Dict[str, float], bool, List[str]]:
    """Compute diagnostic IEW weights and tell callers when to fallback.

    The later production weighting engine can persist these weights. For Step 1
    this remains a preview signal: if every available model looks bad, the
    fallback flag is raised and live code should keep using Primary + Backup.
    """
    if not metrics:
        return {}, True, ["no_model_level_history"]

    all_bad = all(metric.smoothed_mae_c >= bad_mae_threshold_c for metric in metrics)
    if all_bad:
        weights = _normalize_scores({metric.model_family: 1.0 for metric in metrics})
        return weights, True, ["all_models_bad_stats"]

    weights = _normalize_scores({metric.model_family: metric.inverse_error_score for metric in metrics})
    if not weights:
        return {}, True, ["invalid_inverse_error_scores"]

    reason_codes = []
    if any(metric.low_sample for metric in metrics):
        reason_codes.append("contains_low_sample_models")
    if any(metric.fallback_candidate for metric in metrics):
        reason_codes.append("contains_weak_model_candidates")
    return weights, False, reason_codes


def build_model_performance_summary(
    observations: Iterable[ModelErrorObservation],
    *,
    as_of: Any = None,
    windows_days: Sequence[int] = DEFAULT_WINDOWS_DAYS,
    prior_mae_c: float = DEFAULT_PRIOR_MAE_C,
    prior_strength: float = DEFAULT_PRIOR_STRENGTH,
    mae_floor_c: float = DEFAULT_MAE_FLOOR_C,
    bad_mae_threshold_c: float = DEFAULT_BAD_MAE_THRESHOLD_C,
    min_effective_sample_size: float = 3.0,
    power: float = DEFAULT_POWER,
) -> Dict[str, Any]:
    observations = [obs for obs in observations if obs.abs_error_c >= 0]
    observation_times = [_observation_datetime(obs) for obs in observations]
    observation_times = [dt for dt in observation_times if dt is not None]
    as_of_dt = _parse_datetime(as_of) if as_of is not None else (max(observation_times) if observation_times else datetime.now(timezone.utc))
    if as_of_dt is None:
        as_of_dt = datetime.now(timezone.utc)

    summary: Dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "as_of_utc": as_of_dt.isoformat(),
        "observation_count": len(observations),
        "config": {
            "windows_days": [int(window) for window in windows_days],
            "prior_mae_c": prior_mae_c,
            "prior_strength": prior_strength,
            "mae_floor_c": mae_floor_c,
            "bad_mae_threshold_c": bad_mae_threshold_c,
            "min_effective_sample_size": min_effective_sample_size,
            "power": power,
        },
        "windows": {},
    }

    for window_days in windows_days:
        grouped: Dict[Tuple[str, str], List[Tuple[ModelErrorObservation, float]]] = defaultdict(list)
        half_life = _half_life_for_window(int(window_days))
        for obs in observations:
            observed_at = _observation_datetime(obs)
            if observed_at is None:
                continue
            age_days = (as_of_dt - observed_at).total_seconds() / 86400.0
            if age_days < -0.01 or age_days > float(window_days):
                continue
            weight = _decay_weight(age_days, half_life)
            grouped[(obs.icao, obs.model_family)].append((obs, weight))

        by_city: Dict[str, Dict[str, Any]] = {}
        city_metrics: Dict[str, List[ModelPerformanceMetric]] = defaultdict(list)
        for (icao, model_family), scoped in sorted(grouped.items()):
            metric = _metric_from_group(
                icao=icao,
                model_family=model_family,
                window_days=int(window_days),
                observations=scoped,
                prior_mae_c=prior_mae_c,
                prior_strength=prior_strength,
                mae_floor_c=mae_floor_c,
                bad_mae_threshold_c=bad_mae_threshold_c,
                min_effective_sample_size=min_effective_sample_size,
                power=power,
            )
            city_metrics[icao].append(metric)

        for icao, metrics in sorted(city_metrics.items()):
            weights, fallback_required, reason_codes = compute_preview_inverse_error_weights(
                metrics,
                bad_mae_threshold_c=bad_mae_threshold_c,
            )
            by_city[icao] = {
                "models": {metric.model_family: metric.as_dict() for metric in sorted(metrics, key=lambda item: item.model_family)},
                "preview_weights": _round_weights_strict(weights),
                "fallback_required": fallback_required,
                "quality_flag": "fallback_primary_backup" if fallback_required else "weighted_consensus_candidate",
                "reason_codes": reason_codes,
            }

        summary["windows"][str(int(window_days))] = by_city

    return summary


def analyze_model_performance(
    rows: Optional[Iterable[Mapping[str, Any]]] = None,
    *,
    path: Path = DEFAULT_SOURCE_VERIFICATION_PATH,
    as_of: Any = None,
    windows_days: Sequence[int] = DEFAULT_WINDOWS_DAYS,
    prior_mae_c: float = DEFAULT_PRIOR_MAE_C,
    prior_strength: float = DEFAULT_PRIOR_STRENGTH,
    mae_floor_c: float = DEFAULT_MAE_FLOOR_C,
    bad_mae_threshold_c: float = DEFAULT_BAD_MAE_THRESHOLD_C,
    min_effective_sample_size: float = 3.0,
    power: float = DEFAULT_POWER,
) -> Dict[str, Any]:
    raw_rows = list(rows) if rows is not None else load_jsonl_rows(path)
    observations: List[ModelErrorObservation] = []
    for row in raw_rows:
        observations.extend(extract_model_error_observations(row))
    summary = build_model_performance_summary(
        observations,
        as_of=as_of,
        windows_days=windows_days,
        prior_mae_c=prior_mae_c,
        prior_strength=prior_strength,
        mae_floor_c=mae_floor_c,
        bad_mae_threshold_c=bad_mae_threshold_c,
        min_effective_sample_size=min_effective_sample_size,
        power=power,
    )
    summary["row_count"] = len(raw_rows)
    summary["source_path"] = str(path)
    return summary
