import statistics
from typing import Dict, Optional


def _median_of_half(values):
    if not values:
        return None
    mid = len(values) // 2
    if len(values) % 2 == 0:
        return statistics.median(values[:mid]), statistics.median(values[mid:])
    return statistics.median(values[:mid]), statistics.median(values[mid + 1 :])


def _robust_sigma(iqr: float, std: Optional[float]) -> Optional[float]:
    if iqr and iqr > 0:
        return iqr / 1.349
    if std not in (None, 0):
        return float(std)
    return None


def compute_temperature_anomaly(predicted_max, hist_stats: Optional[Dict]) -> Optional[Dict]:
    if predicted_max is None or not hist_stats:
        return None

    mean = hist_stats.get("mean")
    maxes = hist_stats.get("maxes") or []
    std = hist_stats.get("std")
    if mean is None or not maxes:
        return None

    predicted_max = float(predicted_max)
    mean = float(mean)
    anomaly = predicted_max - mean
    sorted_maxes = sorted(float(value) for value in maxes if value is not None)
    median = statistics.median(sorted_maxes)
    q25, q75 = _median_of_half(sorted_maxes)
    iqr = round(float(q75) - float(q25), 2) if q25 is not None and q75 is not None else None
    robust_sigma = _robust_sigma(iqr, std)

    percentile = 100.0 * sum(1 for value in sorted_maxes if value <= predicted_max) / len(sorted_maxes)
    percentile = int(round(percentile))

    z_score = None
    if std not in (None, 0):
        try:
            z_score = round(anomaly / float(std), 2)
        except ZeroDivisionError:
            z_score = None

    robust_z = None
    if robust_sigma not in (None, 0):
        try:
            robust_z = round(anomaly / float(robust_sigma), 2)
        except ZeroDivisionError:
            robust_z = None

    if anomaly >= 4.0:
        category = "much_warmer"
    elif anomaly >= 2.0:
        category = "warmer"
    elif anomaly >= 0.8:
        category = "slightly_warmer"
    elif anomaly <= -4.0:
        category = "much_colder"
    elif anomaly <= -2.0:
        category = "colder"
    elif anomaly <= -0.8:
        category = "slightly_colder"
    else:
        category = "near_normal"

    if percentile >= 90:
        rarity = "very_warm"
    elif percentile >= 75:
        rarity = "warm"
    elif percentile <= 10:
        rarity = "very_cold"
    elif percentile <= 25:
        rarity = "cold"
    else:
        rarity = "normal"

    if robust_z is not None and abs(robust_z) >= 2.5:
        intensity = "extreme"
    elif robust_z is not None and abs(robust_z) >= 1.5:
        intensity = "strong"
    elif robust_z is not None and abs(robust_z) >= 0.8:
        intensity = "moderate"
    else:
        intensity = "light"

    if iqr is None:
        station_climate = "unknown"
    elif iqr <= 1.5:
        station_climate = "tight"
    elif iqr <= 3.0:
        station_climate = "moderate"
    else:
        station_climate = "wide"

    return {
        "mean": round(mean, 1),
        "median": round(float(median), 1),
        "q25": round(float(q25), 1) if q25 is not None else None,
        "q75": round(float(q75), 1) if q75 is not None else None,
        "iqr": round(float(iqr), 2) if iqr is not None else None,
        "anomaly": round(anomaly, 1),
        "percentile": percentile,
        "z_score": z_score,
        "robust_z": robust_z,
        "category": category,
        "rarity": rarity,
        "intensity": intensity,
        "station_climate": station_climate,
        "robust_sigma": round(float(robust_sigma), 2) if robust_sigma is not None else None,
        "sample_size": len(maxes),
    }
