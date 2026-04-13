from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Optional, Union


Number = Union[int, float]


def round_half_up(value: Number) -> int:
    """Round .5 away from zero instead of Python banker's rounding."""
    return int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def compute_spread(temp_c: Optional[Number], dewpoint_c: Optional[Number]) -> Optional[float]:
    if temp_c is None or dewpoint_c is None:
        return None
    return round(float(temp_c) - float(dewpoint_c), 1)


def clamp_probability(value: float) -> float:
    return max(0.01, min(0.99, value))


def estimate_market_probability(
    forecast_temp: float,
    operator: str,
    threshold,
    uncertainty_c: float = 1.2,
) -> float:
    """
    Convert point forecast to a softer probability using a logistic curve.
    `uncertainty_c` is the forecast uncertainty in Celsius.
    """
    uncertainty_c = max(0.4, float(uncertainty_c))

    def logistic(delta: float) -> float:
        return 1.0 / (1.0 + math.exp(-delta / uncertainty_c))

    if operator in ("exceed", "above"):
        return clamp_probability(logistic(forecast_temp - float(threshold)))

    if operator == "below":
        return clamp_probability(logistic(float(threshold) - forecast_temp))

    if operator == "range":
        low, high = threshold
        p_low = logistic(forecast_temp - float(low))
        p_high = logistic(forecast_temp - float(high))
        return clamp_probability(max(0.0, p_low - p_high))

    return 0.5


def should_use_taf_tx(
    current_temp: Optional[Number],
    taf_tx: Optional[Number],
    model_avg: Optional[Number] = None,
    hrs_left: Optional[float] = None,
    min_temp_gain: float = 1.0,
    max_model_divergence: float = 2.5,
) -> bool:
    """
    Decide whether TAF TX is trustworthy enough to anchor the daily max.
    We only use it when it still implies additional daytime heating and it does
    not strongly conflict with the model baseline.
    """
    if taf_tx is None or current_temp is None:
        return False

    if hrs_left is not None and hrs_left <= 0:
        return False

    if float(taf_tx) < float(current_temp) + min_temp_gain:
        return False

    if model_avg is not None and abs(float(taf_tx) - float(model_avg)) > max_model_divergence:
        return False

    return True
