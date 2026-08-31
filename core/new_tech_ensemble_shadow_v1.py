from __future__ import annotations

"""Pure calculations for the isolated new-technology ensemble shadow.

The module deliberately has no imports from transition, paper, owner, or live
execution code.  It turns provider forecasts into compact station-day cards
and comparison metrics only.
"""

import hashlib
import json
import math
from datetime import datetime
from statistics import mean, median, pstdev
from typing import Any, Iterable, Mapping
from zoneinfo import ZoneInfo


SCHEMA_VERSION = "new_tech_ensemble_shadow_v1"


def _finite(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * q
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _normal_cdf(value: float, mu: float, sigma: float) -> float:
    return 0.5 * (1.0 + math.erf((value - mu) / (sigma * math.sqrt(2.0))))


def exact_bucket_probability(mu: float, sigma: float, bucket_c: int) -> float:
    """Probability that a nearest-degree Celsius result resolves to bucket_c."""

    safe_sigma = max(float(sigma), 0.05)
    return max(
        0.0,
        min(
            1.0,
            _normal_cdf(bucket_c + 0.5, mu, safe_sigma)
            - _normal_cdf(bucket_c - 0.5, mu, safe_sigma),
        ),
    )


def interval_probability(mu: float, sigma: float, low_c: float | None, high_c: float | None) -> float:
    safe_sigma = max(float(sigma), 0.05)
    low_probability = 0.0 if low_c is None else _normal_cdf(float(low_c), mu, safe_sigma)
    high_probability = 1.0 if high_c is None else _normal_cdf(float(high_c), mu, safe_sigma)
    return max(0.0, min(1.0, high_probability - low_probability))


def market_bucket_probabilities(
    maxima: Iterable[float], buckets: Iterable[Mapping[str, Any]], *, fixed_edge: float
) -> list[dict[str, Any]]:
    values = [float(value) for value in maxima]
    if not values:
        return []
    centre = mean(values)
    spread = pstdev(values) if len(values) >= 2 else 0.05
    rows = []
    for bucket in buckets:
        low = _finite(bucket.get("low_c"))
        high = _finite(bucket.get("high_c"))
        count = sum(1 for value in values if (low is None or value >= low) and (high is None or value < high))
        empirical = count / len(values)
        gaussian = interval_probability(centre, spread, low, high)
        rows.append({
            "label": bucket.get("label"), "low_c": low, "high_c": high,
            "members": count, "empirical_probability": round(empirical, 8),
            "gaussian_probability": round(gaussian, 8),
            "ensemble_minus_gaussian": round(empirical - gaussian, 8),
            "fixed_edge_max_entry_price": round(max(0.0, gaussian - fixed_edge), 8),
        })
    return rows


def content_sha256(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def member_keys(hourly: Mapping[str, Any]) -> list[str]:
    return sorted(
        key
        for key, value in hourly.items()
        if key.startswith("temperature_2m_member") and isinstance(value, list)
    )


def daily_member_maxima(
    payload: Mapping[str, Any],
    *,
    timezone_name: str,
) -> dict[str, dict[str, Any]]:
    hourly = payload.get("hourly") if isinstance(payload.get("hourly"), Mapping) else {}
    times = hourly.get("time") if isinstance(hourly.get("time"), list) else []
    keys = member_keys(hourly)
    if isinstance(hourly.get("temperature_2m"), list):
        # Open-Meteo exposes the control member as temperature_2m and the
        # perturbed members as temperature_2m_memberNN.
        keys = ["temperature_2m", *keys]
    timezone = ZoneInfo(timezone_name)
    grouped: dict[str, dict[str, Any]] = {}
    for index, raw_time in enumerate(times):
        try:
            timestamp = datetime.fromisoformat(str(raw_time).replace("Z", "+00:00"))
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=ZoneInfo("UTC"))
            local_date = timestamp.astimezone(timezone).date().isoformat()
        except (TypeError, ValueError):
            continue
        day = grouped.setdefault(local_date, {"members": {}, "times": []})
        day["times"].append(timestamp.astimezone(timezone).isoformat())
        for key in keys:
            values = hourly.get(key)
            if not isinstance(values, list) or index >= len(values):
                continue
            parsed = _finite(values[index])
            if parsed is not None:
                day["members"].setdefault(key, []).append(parsed)
    return {
        local_date: {
            "maxima": [max(values) for _, values in sorted(rows["members"].items()) if values],
            "coverage_hours": len(set(rows["times"])),
            "coverage_start_local": min(rows["times"]) if rows["times"] else None,
            "coverage_end_local": max(rows["times"]) if rows["times"] else None,
        }
        for local_date, rows in sorted(grouped.items())
    }


def build_model_cards(
    *,
    station: str,
    timezone_name: str,
    provider: str,
    model_id: str,
    technology: str,
    payload: Mapping[str, Any],
    fetched_at_utc: str,
    source_url_redacted: str,
    fixed_sigma_c: float,
    fixed_edge: float,
) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    # Open-Meteo's generationtime_ms is request-processing latency and changes
    # on every identical fetch.  It must not manufacture a new forecast event.
    stable_payload = dict(payload)
    stable_payload.pop("generationtime_ms", None)
    payload_hash = content_sha256(stable_payload)
    for local_date, daily in daily_member_maxima(payload, timezone_name=timezone_name).items():
        maxima = daily["maxima"]
        if not maxima:
            continue
        centre = mean(maxima)
        spread = pstdev(maxima) if len(maxima) >= 2 else float(fixed_sigma_c)
        empirical_spread = len(maxima) >= 2
        buckets: list[dict[str, Any]] = []
        low = math.floor(min(maxima) - 2.0)
        high = math.ceil(max(maxima) + 2.0)
        for bucket in range(low, high + 1):
            empirical = sum(1 for value in maxima if bucket - 0.5 <= value < bucket + 0.5) / len(maxima)
            gaussian = exact_bucket_probability(centre, spread, bucket)
            buckets.append(
                {
                    "bucket_c": bucket,
                    "empirical_probability": round(empirical, 6),
                    "gaussian_probability": round(gaussian, 6),
                    "ensemble_minus_gaussian": round(empirical - gaussian, 6),
                    "fixed_edge_max_entry_price": round(max(0.0, gaussian - fixed_edge), 6),
                }
            )
        evidence_identity = {
            "station": station,
            "local_date": local_date,
            "provider": provider,
            "model_id": model_id,
            "technology": technology,
            "variable": "daily_max_temperature_2m",
            "unit": "celsius",
            "member_daily_maxima_c": [round(value, 3) for value in maxima],
            "payload_sha256": payload_hash,
        }
        cards.append(
            {
                "schema_version": SCHEMA_VERSION,
                **evidence_identity,
                "source_first_seen_at_utc": fetched_at_utc,
                "source_url": source_url_redacted,
                "member_count": len(maxima),
                "local_day_coverage_hours": daily["coverage_hours"],
                "local_day_complete": daily["coverage_hours"] >= 24,
                "coverage_start_local": daily["coverage_start_local"],
                "coverage_end_local": daily["coverage_end_local"],
                "ensemble_mean_tmax_c": round(centre, 3),
                "ensemble_median_tmax_c": round(median(maxima), 3),
                "ensemble_spread_c": round(spread, 3),
                "spread_basis": "ensemble_members" if empirical_spread else "fixed_sigma_baseline",
                "p10_tmax_c": round(_quantile(maxima, 0.10), 3),
                "p90_tmax_c": round(_quantile(maxima, 0.90), 3),
                "bucket_probabilities": buckets,
                "evidence_id": content_sha256(evidence_identity),
            }
        )
    return cards


def build_comparison_rows(
    cards: Iterable[Mapping[str, Any]],
    *,
    expected_models: Iterable[str],
    divergence_watch_c: float,
) -> list[dict[str, Any]]:
    expected = tuple(expected_models)
    groups: dict[tuple[str, str], dict[str, Mapping[str, Any]]] = {}
    for card in cards:
        station = str(card.get("station") or "")
        local_date = str(card.get("local_date") or "")
        model_id = str(card.get("model_id") or "")
        if station and local_date and model_id:
            groups.setdefault((station, local_date), {})[model_id] = card

    rows: list[dict[str, Any]] = []
    for (station, local_date), models in sorted(groups.items()):
        values = {
            model_id: _finite(card.get("ensemble_mean_tmax_c"))
            for model_id, card in models.items()
        }
        values = {key: value for key, value in values.items() if value is not None}
        pairwise = []
        model_ids = sorted(values)
        for index, left in enumerate(model_ids):
            for right in model_ids[index + 1 :]:
                delta = float(values[left]) - float(values[right])
                pairwise.append({"left": left, "right": right, "delta_c": round(delta, 3)})
        max_divergence = max((abs(row["delta_c"]) for row in pairwise), default=None)
        missing = [model for model in expected if model not in models]
        def delta(left: str, right: str) -> float | None:
            if left not in values or right not in values:
                return None
            return round(float(values[left]) - float(values[right]), 3)

        ai_values = [values[key] for key in ("ncep_aigefs025_direct_31", "ecmwf_aifs025_ensemble") if key in values]
        physics_values = [values[key] for key in ("ncep_gefs025_direct_31", "ecmwf_ifs025_ensemble") if key in values]
        ai_vs_physics = (
            round(mean(ai_values) - mean(physics_values), 3) if ai_values and physics_values else None
        )
        rows.append(
            {
                "station": station,
                "local_date": local_date,
                "models_present": sorted(models),
                "models_missing": missing,
                "model_count": len(models),
                "pairwise_mean_deltas": pairwise,
                "technology_deltas": {
                    "aigefs_minus_gefs_c": delta("ncep_aigefs025_direct_31", "ncep_gefs025_direct_31"),
                    "hgefs_minus_gefs_c": delta("ncep_hgefs025_direct_62", "ncep_gefs025_direct_31"),
                    "aifs_minus_ifs_c": delta("ecmwf_aifs025_ensemble", "ecmwf_ifs025_ensemble"),
                    "ai_consensus_minus_physics_consensus_c": ai_vs_physics,
                },
                "max_mean_divergence_c": max_divergence,
                "divergence_status": (
                    "WATCH" if max_divergence is not None and max_divergence >= divergence_watch_c else "NORMAL"
                ),
                "complete_model_set": not missing,
                "complete_local_day": all(bool(card.get("local_day_complete")) for card in models.values()),
            }
        )
    return rows


def build_health(
    *,
    cards: list[Mapping[str, Any]],
    comparisons: list[Mapping[str, Any]],
    fetches: list[Mapping[str, Any]],
    expected_models: Iterable[str],
) -> dict[str, Any]:
    failed_fetches = [row for row in fetches if row.get("status") != "OK"]
    station_days = {(row.get("station"), row.get("local_date")) for row in cards}
    return {
        "status": "GREEN" if cards and not failed_fetches else ("YELLOW" if cards else "RED"),
        "mode": "SHADOW_ONLY",
        "expected_models": list(expected_models),
        "model_cards": len(cards),
        "station_days": len(station_days),
        "complete_station_days": sum(
            1 for row in comparisons if row.get("complete_model_set") and row.get("complete_local_day")
        ),
        "divergence_watch_cases": sum(1 for row in comparisons if row.get("divergence_status") == "WATCH"),
        "fetches_total": len(fetches),
        "fetches_failed": len(failed_fetches),
        "failed_fetches": failed_fetches,
        "trading_mutations": 0,
    }
