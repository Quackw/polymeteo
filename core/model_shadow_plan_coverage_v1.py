"""Read-only coverage guard for forecast-model station plans.

This module deliberately has no trading authority.  It only proves whether
every required settlement station is present in every supplied model plan.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping


SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
}


def station_ids(plan: Mapping[str, Any]) -> set[str]:
    """Return explicit station identities without aliases or defaults."""
    raw = plan.get("stations") or plan.get("targets") or plan.get("cities") or []
    result: set[str] = set()
    if not isinstance(raw, list):
        return result
    for item in raw:
        value = item
        if isinstance(item, Mapping):
            value = item.get("icao") or item.get("station")
        if isinstance(value, str) and value.strip():
            result.add(value.strip().upper())
    return result


def audit_model_plan_coverage(
    required_stations: Iterable[str],
    plans: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    required = {str(value).strip().upper() for value in required_stations if value}
    models: dict[str, Any] = {}
    missing_union: set[str] = set()
    for model_name, plan in sorted(plans.items()):
        present = station_ids(plan)
        missing = sorted(required - present)
        missing_union.update(missing)
        models[model_name] = {
            "station_count": len(present),
            "missing_required_stations": missing,
            "status": "PROVEN" if not missing else "BROKEN",
        }
    return {
        "schema_version": "model_shadow_plan_coverage_v1",
        "status": "PROVEN" if models and not missing_union else "BROKEN",
        "required_station_count": len(required),
        "missing_required_stations": sorted(missing_union),
        "models": models,
        "safety": dict(SAFETY),
    }
