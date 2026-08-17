from __future__ import annotations

import math


def resolution_bucket(value: float | None, *, station: str = "", resolution_rule: str = "") -> int | None:
    if value is None:
        return None
    station_code = str(station or "").strip().upper()
    rule = str(resolution_rule or "").strip().lower()
    if station_code == "HKO" or "one_decimal" in rule:
        return math.floor(float(value))
    return int(round(float(value)))
