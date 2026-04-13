from typing import Optional


def compute_forecast_confidence(
    model_spread: Optional[float],
    factors: dict,
    metar_age_min: Optional[int],
    has_metar: bool,
) -> int:
    score = 78

    if model_spread is None:
        score -= 8
    else:
        if model_spread < 0.8:
            score += 10
        elif model_spread < 1.5:
            score += 2
        elif model_spread < 2.5:
            score -= 10
        else:
            score -= 22

    if factors.get("past_peak"):
        score += 12
    elif factors.get("peak_locked"):
        score += 8

    if factors.get("use_taf_tx"):
        score += 6
    elif factors.get("taf_rejected"):
        score -= 4

    if not has_metar:
        score -= 28
    elif metar_age_min is None:
        score -= 10
    elif metar_age_min <= 10:
        score += 6
    elif metar_age_min <= 30:
        score += 2
    elif metar_age_min > 60:
        score -= 18
    elif metar_age_min > 45:
        score -= 10

    if factors.get("ts_penalty", 0) < 0:
        score -= 18
    if factors.get("rain_penalty", 0) <= -1.5:
        score -= 10
    elif factors.get("rain_penalty", 0) < -0.5:
        score -= 5

    if factors.get("visibility_penalty", 0) < -0.5:
        score -= 8

    if factors.get("has_inversion"):
        score -= 6

    if abs(factors.get("bl_correction", 0.0)) >= 0.25:
        score -= 3

    bias = abs(factors.get("bias", 0.0) or 0.0)
    if bias >= 2.0:
        score -= 10
    elif bias >= 1.0:
        score -= 5

    return max(5, min(99, int(round(score))))
