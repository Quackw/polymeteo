#!/usr/bin/env python3
"""Monte Carlo Lite probability layer for Polymeteo cards.

This is intentionally a read-only decision-support module. It does not change
the live forecast, place orders, or bypass gates. It converts Quant Memory's
historical forecast errors into a distribution of possible remaining-day Tmax
outcomes so cards can show ranges instead of one brittle point estimate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
from statistics import pstdev
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

try:
    from scripts.quant_memory_core import (
        DEFAULT_ANCHOR_TOLERANCE_C,
        ForecastErrorDay,
        STATION_PROFILES,
        find_forecast_error_days,
    )
except ModuleNotFoundError:  # pragma: no cover - direct script execution.
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.quant_memory_core import (  # type: ignore
        DEFAULT_ANCHOR_TOLERANCE_C,
        ForecastErrorDay,
        STATION_PROFILES,
        find_forecast_error_days,
    )


DEFAULT_SIMULATIONS = 5000
DEFAULT_MIN_BASE_DAYS = 8


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _quantile(sorted_values: Sequence[float], pct: float) -> Optional[float]:
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return round(float(sorted_values[0]), 1)
    pct = max(0.0, min(1.0, float(pct)))
    idx = pct * (len(sorted_values) - 1)
    low = int(math.floor(idx))
    high = int(math.ceil(idx))
    if low == high:
        return round(float(sorted_values[low]), 1)
    weight = idx - low
    value = sorted_values[low] * (1.0 - weight) + sorted_values[high] * weight
    return round(float(value), 1)


def _seed_for(station_id: str, month: int, hour: int, anchor_tmax: float, current_temp: float) -> int:
    key = f"{station_id}:{month}:{hour}:{anchor_tmax:.1f}:{current_temp:.1f}"
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]
    return int(digest, 16)


def _fetch_error_days(
    *,
    station_id: str,
    current_month: int,
    anchor_tmax: float,
    current_wind_speed_kmh: Optional[float],
    current_cloud_cover_pct: Optional[float],
    regime_strictness: bool,
    min_base_days: int = DEFAULT_MIN_BASE_DAYS,
) -> tuple[list[ForecastErrorDay], str]:
    minimum = max(1, int(min_base_days))
    best_days: list[ForecastErrorDay] = []
    best_method = "empty"

    days = find_forecast_error_days(
        station_id=station_id,
        current_month=current_month,
        anchor_tmax=anchor_tmax,
        anchor_tolerance=DEFAULT_ANCHOR_TOLERANCE_C,
        current_wind_speed_kmh=current_wind_speed_kmh,
        current_cloud_cover_pct=current_cloud_cover_pct,
        regime_strictness=regime_strictness,
    )
    if len(days) >= minimum:
        return days, "forecast_error_regime" if regime_strictness else "forecast_error_anchor"
    if len(days) > len(best_days):
        best_days = days
        best_method = "forecast_error_regime" if regime_strictness else "forecast_error_anchor"

    days = find_forecast_error_days(
        station_id=station_id,
        current_month=current_month,
        anchor_tmax=anchor_tmax,
        anchor_tolerance=DEFAULT_ANCHOR_TOLERANCE_C,
        regime_strictness=False,
    )
    if len(days) >= minimum:
        return days, "forecast_error_anchor_fallback"
    if len(days) > len(best_days):
        best_days = days
        best_method = "forecast_error_anchor_fallback"

    days = find_forecast_error_days(
        station_id=station_id,
        current_month=current_month,
        anchor_tmax=anchor_tmax,
        anchor_tolerance=3.0,
        regime_strictness=False,
    )
    if len(days) >= minimum:
        return days, "wide_anchor_fallback"
    if len(days) > len(best_days):
        best_days = days
        best_method = "wide_anchor_fallback"
    return best_days, best_method


def _regime_adjustment(
    day: ForecastErrorDay,
    *,
    current_wind_speed_kmh: Optional[float],
    current_cloud_cover_pct: Optional[float],
    current_hour: int,
) -> float:
    adjustment = 0.0
    if current_cloud_cover_pct is not None and day.cloud_cover_pct is not None:
        # More cloud than the analogue suppresses late sensible heating.
        adjustment += -0.012 * (float(current_cloud_cover_pct) - float(day.cloud_cover_pct))
    if current_wind_speed_kmh is not None and day.wind_speed_kmh is not None:
        wind_delta = float(current_wind_speed_kmh) - float(day.wind_speed_kmh)
        adjustment += -0.025 * max(0.0, wind_delta)
        adjustment += 0.010 * max(0.0, -wind_delta)
    if int(current_hour) >= 14:
        # Late-day surprises still happen, but the remaining upside narrows.
        adjustment -= 0.15
    return max(-1.8, min(1.2, adjustment))


def simulate_tmax_distribution(
    *,
    station_id: str,
    current_month: int,
    current_hour: int,
    current_temp: float,
    day_max: Optional[float],
    anchor_tmax: float,
    target_strikes: Optional[Iterable[float]] = None,
    current_wind_speed_kmh: Optional[float] = None,
    current_cloud_cover_pct: Optional[float] = None,
    regime_strictness: bool = True,
    simulations: int = DEFAULT_SIMULATIONS,
    min_base_days: int = DEFAULT_MIN_BASE_DAYS,
) -> Dict[str, Any]:
    station = str(station_id or "").upper()
    if station not in STATION_PROFILES:
        return {"station": station, "method": "unsupported_station", "available": False}

    current = _safe_float(current_temp)
    anchor = _safe_float(anchor_tmax)
    if current is None or anchor is None:
        return {"station": station, "method": "input_missing", "available": False}

    floor = max(current, _safe_float(day_max) if _safe_float(day_max) is not None else current)
    days, method = _fetch_error_days(
        station_id=station,
        current_month=int(current_month),
        anchor_tmax=anchor,
        current_wind_speed_kmh=_safe_float(current_wind_speed_kmh),
        current_cloud_cover_pct=_safe_float(current_cloud_cover_pct),
        regime_strictness=regime_strictness,
        min_base_days=min_base_days,
    )
    if len(days) < max(1, int(min_base_days)):
        return {
            "station": station,
            "method": method,
            "available": False,
            "base_days": len(days),
            "min_base_days": int(min_base_days),
            "reason": "sparse_forecast_error_base",
        }

    errors = [float(day.forecast_error_c) for day in days]
    jitter_sigma = max(0.12, min(0.55, (pstdev(errors) if len(errors) > 1 else 0.25) * 0.18))
    rng = random.Random(_seed_for(station, int(current_month), int(current_hour), anchor, current))
    scenarios: List[float] = []
    runs = max(100, int(simulations))
    for _ in range(runs):
        day = rng.choice(days)
        adjusted_error = (
            float(day.forecast_error_c)
            + _regime_adjustment(
                day,
                current_wind_speed_kmh=_safe_float(current_wind_speed_kmh),
                current_cloud_cover_pct=_safe_float(current_cloud_cover_pct),
                current_hour=int(current_hour),
            )
            + rng.gauss(0.0, jitter_sigma)
        )
        scenario = max(float(floor), float(anchor) + adjusted_error)
        scenarios.append(round(scenario, 3))

    scenarios.sort()
    strikes = sorted(
        {
            float(strike)
            for strike in (target_strikes or [])
            if _safe_float(strike) is not None
        }
    )
    strike_probabilities = {
        f"{strike:.1f}": round(
            sum(1 for value in scenarios if value + 1e-9 >= strike) / len(scenarios) * 100.0,
            2,
        )
        for strike in strikes
    }
    p50 = _quantile(scenarios, 0.50)
    p80 = _quantile(scenarios, 0.80)
    p95 = _quantile(scenarios, 0.95)
    return {
        "station": station,
        "city": STATION_PROFILES[station].city,
        "method": method,
        "available": True,
        "simulations": len(scenarios),
        "base_days": len(days),
        "anchor_tmax_c": round(float(anchor), 1),
        "current_temp_c": round(float(current), 1),
        "day_max_floor_c": round(float(floor), 1),
        "p50_tmax_c": p50,
        "p80_tmax_c": p80,
        "p95_tmax_c": p95,
        "strike_probabilities": strike_probabilities,
        "sample_error_min_c": round(min(errors), 2),
        "sample_error_max_c": round(max(errors), 2),
        "sample_error_mean_c": round(sum(errors) / len(errors), 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Monte Carlo Lite for a station/strike.")
    parser.add_argument("--station", required=True)
    parser.add_argument("--month", type=int, required=True)
    parser.add_argument("--hour", type=int, required=True)
    parser.add_argument("--temp", type=float, required=True)
    parser.add_argument("--day-max", type=float, default=None)
    parser.add_argument("--anchor", type=float, required=True)
    parser.add_argument("--strike", action="append", type=float, default=[])
    parser.add_argument("--wind-kmh", type=float, default=None)
    parser.add_argument("--cloud-pct", type=float, default=None)
    parser.add_argument("--simulations", type=int, default=DEFAULT_SIMULATIONS)
    args = parser.parse_args()
    result = simulate_tmax_distribution(
        station_id=args.station,
        current_month=args.month,
        current_hour=args.hour,
        current_temp=args.temp,
        day_max=args.day_max,
        anchor_tmax=args.anchor,
        target_strikes=args.strike,
        current_wind_speed_kmh=args.wind_kmh,
        current_cloud_cover_pct=args.cloud_pct,
        simulations=args.simulations,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
