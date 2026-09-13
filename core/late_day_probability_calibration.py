"""Pure late-day probability calibration for an isolated shadow candidate."""

from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any, Mapping, Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


INPUT_FORMULA_VERSION = "market_interval_exact_run_calibrated_normal_v3"
CONTRACT_SCHEMA_VERSION = "late_day_probability_calibration_shadow_contract_v1"
CANDIDATE_FORMULA_VERSION = "late_day_time_calibrated_normal_shadow_v1"
MASS_TOLERANCE = 0.001


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def normal_survival(value: float, mean: float, std: float) -> float:
    """Normal survival function without the catastrophic ``1 - CDF`` tail."""

    if std <= 0.0 or not all(math.isfinite(item) for item in (value, mean, std)):
        raise ValueError("normal parameters invalid")
    z = (value - mean) / (std * math.sqrt(2.0))
    return 0.5 * math.erfc(z)


def stable_conditional_interval_probability(
    low: float | None,
    high: float | None,
    mean: float,
    std: float,
    observed_floor: float | None,
) -> float:
    """Return P(low <= Tmax < high | Tmax >= observed_floor) stably."""

    if std <= 0.0:
        raise ValueError("std must be positive")
    if observed_floor is None:
        lower_survival = 1.0 if low is None else normal_survival(low, mean, std)
        upper_survival = 0.0 if high is None else normal_survival(high, mean, std)
        return max(0.0, min(1.0, lower_survival - upper_survival))

    clipped_low = observed_floor if low is None else max(low, observed_floor)
    if high is not None and clipped_low >= high:
        return 0.0
    denominator = normal_survival(observed_floor, mean, std)
    if denominator <= 0.0:
        raise ValueError("conditional survival underflow")
    numerator = normal_survival(clipped_low, mean, std)
    if high is not None:
        numerator -= normal_survival(high, mean, std)
    return max(0.0, min(1.0, numerator / denominator))


def validate_contract(contract: Mapping[str, Any]) -> None:
    if contract.get("schema_version") != CONTRACT_SCHEMA_VERSION:
        raise ValueError("late-day calibration contract schema mismatch")
    if contract.get("input_formula_version") != INPUT_FORMULA_VERSION:
        raise ValueError("late-day input formula mismatch")
    if contract.get("candidate_formula_version") != CANDIDATE_FORMULA_VERSION:
        raise ValueError("late-day candidate formula mismatch")
    if contract.get("confidence_status") != "UNCALIBRATED":
        raise ValueError("late-day confidence must remain UNCALIBRATED")
    if parse_time(contract.get("activation_boundary_utc")) is None:
        raise ValueError("late-day activation boundary invalid")
    safety = contract.get("safety")
    required = {
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "orders_sent": False,
        "telegram_sent": False,
        "live_changed": False,
        "risk_changed": False,
    }
    if safety != required:
        raise ValueError("late-day calibration safety mismatch")
    hours = contract.get("hours")
    if not isinstance(hours, Mapping) or set(hours) != {"14", "16"}:
        raise ValueError("late-day calibration hours must be exactly 14 and 16")
    for hour, row in hours.items():
        if not isinstance(row, Mapping):
            raise ValueError(f"late-day hour {hour} invalid")
        if number(row.get("delta_mean_c")) is None:
            raise ValueError(f"late-day hour {hour} mean adjustment missing")
        multiplier = number(row.get("sigma_multiplier"))
        if multiplier is None or multiplier <= 0.0:
            raise ValueError(f"late-day hour {hour} sigma multiplier invalid")


def _event_timezone(event: Mapping[str, Any]) -> str | None:
    weather = event.get("weather")
    if not isinstance(weather, Mapping):
        return None
    intraday = weather.get("wu_intraday_settlement_station_observation")
    if not isinstance(intraday, Mapping):
        return None
    value = str(intraday.get("timezone") or "").strip()
    if not value:
        return None
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError:
        return None
    return value


def select_hour_adjustment(
    event: Mapping[str, Any],
    contract: Mapping[str, Any],
    *,
    captured_at: datetime,
) -> tuple[dict[str, Any] | None, list[str], datetime | None]:
    """Select an adjustment only near a predeclared station-local anchor."""

    reasons: list[str] = []
    timezone_name = _event_timezone(event)
    if timezone_name is None:
        return None, ["station_timezone_unproven"], None
    local = captured_at.astimezone(ZoneInfo(timezone_name))
    if str(event.get("local_date") or "") != local.date().isoformat():
        reasons.append("event_local_date_mismatch")
    tolerance = int(contract.get("anchor_tolerance_minutes") or 0)
    minutes = local.hour * 60 + local.minute
    selected_hour = None
    for hour in (14, 16):
        if abs(minutes - hour * 60) <= tolerance:
            selected_hour = hour
            break
    if selected_hour is None:
        reasons.append("outside_predeclared_late_day_anchor")
    if reasons:
        return None, reasons, local
    raw = contract["hours"][str(selected_hour)]
    return {
        "local_hour": selected_hour,
        "delta_mean_c": float(raw["delta_mean_c"]),
        "sigma_multiplier": float(raw["sigma_multiplier"]),
        "evidence_status": raw["evidence_status"],
        "timezone": timezone_name,
    }, [], local


def calibrate_surface(
    surface_rows: Sequence[Mapping[str, Any]],
    *,
    mean: float,
    std: float,
    observed_floor: float | None,
    delta_mean_c: float,
    sigma_multiplier: float,
) -> dict[str, Any]:
    candidate_mean = mean + delta_mean_c
    candidate_std = std * sigma_multiplier
    if candidate_std <= 0.0:
        raise ValueError("candidate std invalid")
    rows = []
    for source in surface_rows:
        interval = source.get("interval_c")
        if not isinstance(interval, Mapping):
            raise ValueError("surface interval missing")
        low, high = number(interval.get("low")), number(interval.get("high"))
        probability = stable_conditional_interval_probability(
            low, high, candidate_mean, candidate_std, observed_floor,
        )
        rows.append({
            "bucket_label": source.get("bucket_label"),
            "bucket_market_unit": source.get("bucket_market_unit"),
            "interval_c": {"low": low, "high": high},
            "probability": round(probability, 8),
        })
    total = sum(float(row["probability"]) for row in rows)
    if not rows or abs(total - 1.0) > MASS_TOLERANCE:
        raise ValueError(f"candidate probability mass invalid: {total}")
    modal = max(rows, key=lambda row: (float(row["probability"]), str(row["bucket_label"])))
    return {
        "mean_true_tmax_c": candidate_mean,
        "std_true_tmax_c": candidate_std,
        "observed_floor_c": observed_floor,
        "rows": rows,
        "total_probability_mass": total,
        "modal": dict(modal),
    }
