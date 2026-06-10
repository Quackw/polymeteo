from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from math import sqrt
from statistics import mean
from typing import Dict, List, Optional, Sequence, Tuple


def _iso_to_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _parse_local_hhmm(value: Optional[str]) -> Optional[float]:
    if not value or ":" not in str(value):
        return None
    hour_text, minute_text = str(value).split(":", 1)
    try:
        return int(hour_text) + int(minute_text) / 60.0
    except ValueError:
        return None


def _bucket_label_c(value: Optional[float]) -> Optional[str]:
    if value is None:
        return None
    return str(int(round(value)))


def _mean(values: Sequence[float]) -> Optional[float]:
    return None if not values else float(mean(values))


def _rmse(values: Sequence[float]) -> Optional[float]:
    return None if not values else sqrt(sum(value * value for value in values) / len(values))


def _hours_between(predicted_local: Optional[str], actual_local: Optional[str]) -> Optional[float]:
    predicted = _parse_local_hhmm(predicted_local)
    actual = _parse_local_hhmm(actual_local)
    if predicted is None or actual is None:
        return None
    return round(actual - predicted, 2)


def _hours_between_abs(predicted_local: Optional[str], actual_local: Optional[str]) -> Optional[float]:
    diff = _hours_between(predicted_local, actual_local)
    return None if diff is None else round(abs(diff), 2)


def _nearest_bin(probability: float) -> float:
    clipped = max(0.0, min(1.0, probability))
    return round(round(clipped * 10.0) / 10.0, 1)


def _event_distribution_metrics(forecasts: Sequence[Dict[str, object]]) -> Dict[str, Optional[float]]:
    if not forecasts:
        return {
            "brier_score": None,
            "reliability": None,
            "resolution": None,
            "uncertainty": None,
            "brier_skill": None,
            "sharpness": None,
            "mean_realized_bucket_probability": None,
        }

    buckets = sorted(
        {
            bucket
            for forecast in forecasts
            for bucket in set((forecast.get("distribution") or {}).keys()) | {str(forecast.get("actual_bucket"))}
            if bucket not in (None, "")
        },
        key=lambda item: int(item),
    )
    if not buckets:
        return {
            "brier_score": None,
            "reliability": None,
            "resolution": None,
            "uncertainty": None,
            "brier_skill": None,
            "sharpness": None,
            "mean_realized_bucket_probability": None,
        }

    event_rows: List[Tuple[float, float]] = []
    realized_probs: List[float] = []
    sharpness_values: List[float] = []
    for forecast in forecasts:
        distribution = {str(key): float(value) for key, value in (forecast.get("distribution") or {}).items()}
        actual_bucket = str(forecast.get("actual_bucket"))
        realized_probs.append(float(distribution.get(actual_bucket, 0.0)))
        sharpness_values.append(max(distribution.values()) if distribution else 0.0)
        for bucket in buckets:
            probability = float(distribution.get(bucket, 0.0))
            outcome = 1.0 if bucket == actual_bucket else 0.0
            event_rows.append((probability, outcome))

    if not event_rows:
        return {
            "brier_score": None,
            "reliability": None,
            "resolution": None,
            "uncertainty": None,
            "brier_skill": None,
            "sharpness": None,
            "mean_realized_bucket_probability": None,
        }

    total_count = len(event_rows)
    brier_score = sum((p - y) ** 2 for p, y in event_rows) / total_count
    climatology = sum(y for _p, y in event_rows) / total_count
    grouped: Dict[float, List[Tuple[float, float]]] = defaultdict(list)
    for probability, outcome in event_rows:
        grouped[_nearest_bin(probability)].append((probability, outcome))

    reliability = 0.0
    resolution = 0.0
    for rows in grouped.values():
        weight = len(rows) / total_count
        mean_probability = sum(item[0] for item in rows) / len(rows)
        event_rate = sum(item[1] for item in rows) / len(rows)
        reliability += weight * (mean_probability - event_rate) ** 2
        resolution += weight * (event_rate - climatology) ** 2
    uncertainty = climatology * (1.0 - climatology)
    brier_skill = None if uncertainty <= 0 else 1.0 - (brier_score / uncertainty)
    return {
        "brier_score": round(brier_score, 4),
        "reliability": round(reliability, 4),
        "resolution": round(resolution, 4),
        "uncertainty": round(uncertainty, 4),
        "brier_skill": None if brier_skill is None else round(brier_skill, 4),
        "sharpness": round(mean(sharpness_values), 4),
        "mean_realized_bucket_probability": round(mean(realized_probs), 4),
    }

