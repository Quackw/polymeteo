"""Validate a configured nearby PWS before it can support airport weather."""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Mapping


def validate_pws_observation(
    observation: Mapping[str, Any], *, station_id: str,
    airport_lat: float, airport_lon: float, now: datetime,
    max_distance_km: float = 50.0, max_age_minutes: float = 15.0,
) -> dict[str, Any]:
    """Validate identity, location and time, never temperature agreement."""
    result: dict[str, Any] = {"status": "REJECTED", "station_id": station_id}
    if not isinstance(observation, Mapping):
        return {**result, "reason": "observation_not_an_object"}
    if observation.get("stationID") != station_id:
        return {**result, "reason": "station_identity_mismatch"}
    try:
        lat, lon = float(observation["lat"]), float(observation["lon"])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("invalid coordinates")
        a, b = math.radians(airport_lat), math.radians(lat)
        hav = math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(math.radians(lon - airport_lon) / 2) ** 2
        distance = 6371.0088 * 2 * math.asin(math.sqrt(min(1.0, max(0.0, hav))))
        result.update(distance_km=round(distance, 3), country=observation.get("country"))
    except (KeyError, TypeError, ValueError):
        return {**result, "reason": "station_coordinates_missing_or_invalid"}
    if distance > max_distance_km:
        return {**result, "reason": "station_outside_airport_neighborhood"}
    try:
        observed = datetime.fromisoformat(str(observation["obsTimeUtc"]).replace("Z", "+00:00"))
        if observed.tzinfo is None or now.tzinfo is None:
            raise ValueError("timezone required")
        age = (now.astimezone(timezone.utc) - observed.astimezone(timezone.utc)).total_seconds() / 60
        result["age_minutes"] = round(age, 3)
    except (KeyError, TypeError, ValueError):
        return {**result, "reason": "observation_time_missing_or_invalid"}
    if age < -2 or age >= max_age_minutes:
        return {**result, "reason": "observation_future_or_stale"}
    try:
        temperature = float(observation["metric"]["temp"])
        if not math.isfinite(temperature):
            raise ValueError("temperature must be finite")
    except (KeyError, TypeError, ValueError):
        return {**result, "reason": "temperature_missing_or_invalid"}
    return {**result, "status": "ACCEPTED", "reason": "identity_location_time_valid",
            "temperature_c": temperature, "observed_at_utc": observed.isoformat()}
