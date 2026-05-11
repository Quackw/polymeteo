from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, Iterable, List, Mapping, Optional


@dataclass(frozen=True)
class BucketProbabilitySurface:
    station: str
    method: str
    forecast_tmax_c: float
    mean_true_tmax_c: float
    std_true_tmax_c: float
    probabilities: Dict[int, float]
    calibration_sample_size: int
    calibration_method: str
    ensemble_count: int
    ensemble_spread_c: Optional[float]

    @property
    def best_bucket(self) -> Optional[int]:
        if not self.probabilities:
            return None
        return max(self.probabilities.items(), key=lambda item: item[1])[0]

    @property
    def best_probability(self) -> Optional[float]:
        bucket = self.best_bucket
        if bucket is None:
            return None
        return self.probabilities[bucket]


def safe_float(value: object) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def normal_cdf(x: float, mean: float, std: float) -> float:
    if std <= 0:
        return 0.0 if x < mean else 1.0
    z = (x - mean) / (std * math.sqrt(2.0))
    return 0.5 * (1.0 + math.erf(z))


def exact_bucket_probability(bucket: int, mean: float, std: float) -> float:
    lower = float(bucket) - 0.5
    upper = float(bucket) + 0.5
    return max(0.0, min(1.0, normal_cdf(upper, mean, std) - normal_cdf(lower, mean, std)))


def ensemble_std(values: Iterable[object]) -> Optional[float]:
    parsed = [safe_float(value) for value in values]
    parsed = [value for value in parsed if value is not None]
    if len(parsed) < 2:
        return None
    mean = sum(parsed) / len(parsed)
    variance = sum((value - mean) ** 2 for value in parsed) / (len(parsed) - 1)
    return math.sqrt(variance)


def build_normal_ensemble_surface(
    *,
    station: str,
    forecast_tmax_c: float,
    calibration_mean_error_c: float,
    calibration_std_error_c: float,
    calibration_sample_size: int,
    calibration_method: str,
    ensemble_values: Optional[Iterable[object]] = None,
    bucket_radius: int = 4,
    fallback_std_c: float = 1.5,
) -> BucketProbabilitySurface:
    forecast = float(forecast_tmax_c)
    mean_true = forecast + float(calibration_mean_error_c)
    base_std = max(float(calibration_std_error_c), 0.25)

    values = list(ensemble_values or [])
    ens_std = ensemble_std(values)
    combined_std = base_std
    if ens_std is not None:
        # Keep ensemble disagreement as uncertainty, but do not let a noisy
        # ensemble fully dominate the historical forecast-error calibration.
        combined_std = math.sqrt(base_std**2 + (0.5 * ens_std) ** 2)
    combined_std = max(combined_std, float(fallback_std_c) if calibration_sample_size <= 0 else 0.25)

    center_bucket = int(math.floor(mean_true + 0.5))
    probabilities: Dict[int, float] = {}
    for bucket in range(center_bucket - int(bucket_radius), center_bucket + int(bucket_radius) + 1):
        probabilities[bucket] = round(exact_bucket_probability(bucket, mean_true, combined_std), 6)

    total = sum(probabilities.values())
    if total > 0:
        probabilities = {bucket: round(prob / total, 6) for bucket, prob in probabilities.items()}

    spread = None
    parsed_values = [safe_float(value) for value in values]
    parsed_values = [value for value in parsed_values if value is not None]
    if parsed_values:
        spread = round(max(parsed_values) - min(parsed_values), 3)

    return BucketProbabilitySurface(
        station=str(station or "").upper(),
        method="normal_error_plus_ensemble_spread",
        forecast_tmax_c=round(forecast, 3),
        mean_true_tmax_c=round(mean_true, 3),
        std_true_tmax_c=round(combined_std, 3),
        probabilities=probabilities,
        calibration_sample_size=int(calibration_sample_size),
        calibration_method=str(calibration_method or "unknown"),
        ensemble_count=len(parsed_values),
        ensemble_spread_c=spread,
    )


def surface_to_rows(surface: BucketProbabilitySurface) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    for bucket, probability in sorted(surface.probabilities.items()):
        rows.append(
            {
                "station": surface.station,
                "bucket_c": bucket,
                "probability": probability,
                "method": surface.method,
                "forecast_tmax_c": surface.forecast_tmax_c,
                "mean_true_tmax_c": surface.mean_true_tmax_c,
                "std_true_tmax_c": surface.std_true_tmax_c,
                "calibration_sample_size": surface.calibration_sample_size,
                "calibration_method": surface.calibration_method,
                "ensemble_count": surface.ensemble_count,
                "ensemble_spread_c": surface.ensemble_spread_c,
                "best_bucket_c": surface.best_bucket,
                "best_probability": surface.best_probability,
            }
        )
    return rows


def compact_probability_string(probabilities: Mapping[int, float], *, min_probability: float = 0.01) -> str:
    parts = []
    for bucket, probability in sorted(probabilities.items()):
        if float(probability) >= float(min_probability):
            parts.append(f"{bucket}C {probability * 100:.1f}%")
    return " / ".join(parts) if parts else "no bucket above threshold"
