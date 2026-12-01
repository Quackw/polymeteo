"""Meteorological prior for the lag between solar noon and daily Tmax.

The result is deliberately advisory.  It provides a hemisphere-aware physical
prior for replay and peak-timing passports; it does not grant trading
permission or change the frozen paper decision formula.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class ThermalLagPrior:
    day_of_year: int
    hemisphere: str
    summer_factor: float
    base_lag_h: float
    latitude_factor: float
    thermal_lag_h: float
    method: str = "hemisphere_seasonal_thermal_lag_v1"
    advisory_only: bool = True
    decision_influence: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def seasonal_summer_factor(day_of_year: int, latitude: float) -> float:
    """Return 0..1 seasonal proximity to local summer.

    Northern summer is centred near day 172 and southern summer near day 355.
    The old implementation used day 172 for both hemispheres and then inverted
    the factor, producing the longest thermal lag in winter.
    """

    summer_center = 172.0 if float(latitude) >= 0.0 else 355.0
    return 0.5 * (
        1.0
        + math.cos(2.0 * math.pi * (float(day_of_year) - summer_center) / 365.25)
    )


def thermal_lag_prior(
    *,
    latitude: float,
    local_datetime: datetime,
    winter_base_lag_h: float = 0.8,
    summer_base_lag_h: float = 2.0,
) -> ThermalLagPrior:
    """Build a bounded, hemisphere-aware solar-noon-to-Tmax lag prior."""

    day_of_year = int(local_datetime.timetuple().tm_yday)
    summer_factor = seasonal_summer_factor(day_of_year, latitude)
    base_lag = float(winter_base_lag_h) + (
        float(summer_base_lag_h) - float(winter_base_lag_h)
    ) * summer_factor
    latitude_factor = 1.0 + 0.3 * min(abs(float(latitude)), 60.0) / 60.0
    lag = base_lag * latitude_factor
    return ThermalLagPrior(
        day_of_year=day_of_year,
        hemisphere="north" if float(latitude) >= 0.0 else "south",
        summer_factor=round(summer_factor, 6),
        base_lag_h=round(base_lag, 6),
        latitude_factor=round(latitude_factor, 6),
        thermal_lag_h=round(lag, 6),
    )
