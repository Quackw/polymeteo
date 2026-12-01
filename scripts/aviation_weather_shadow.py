#!/usr/bin/env python3
"""Incremental, paper-only fifth-layer aviation weather observer."""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

try:
    from analysis.aviation_weather_decision import AviationWeatherSnapshot, evaluate_aviation_weather
except ModuleNotFoundError:
    from aviation_weather_decision import AviationWeatherSnapshot, evaluate_aviation_weather


SCHEMA = "aviation_weather_shadow_v1"
SAFETY = {
    "shadow_only": True,
    "paper_only": True,
    "orders_sent": False,
    "telegram_sent": False,
    "risk_limits_changed": False,
    "live_flags_changed": False,
}


def _load(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _parse_time(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def observation_delivery(snapshot: AviationWeatherSnapshot) -> dict[str, Any]:
    """Measure observation-to-book latency without claiming publication time."""
    observed = _parse_time(snapshot.observed_at_utc)
    cutoff = _parse_time(snapshot.source_cutoff_utc)
    if observed is None or cutoff is None:
        return {
            "status": "unknown",
            "observation_to_source_cutoff_minutes": None,
            "target_minutes": 5.0,
            "within_target": False,
            "measurement": "observation_time_to_book_source_cutoff",
        }
    delay = (cutoff - observed).total_seconds() / 60.0
    if delay < 0:
        status = "invalid_time_order"
        within_target = False
    else:
        status = "within_5m" if delay <= 5.0 else "over_5m"
        within_target = delay <= 5.0
    return {
        "status": status,
        "observation_to_source_cutoff_minutes": round(delay, 3),
        "target_minutes": 5.0,
        "within_target": within_target,
        "measurement": "observation_time_to_book_source_cutoff",
    }


def _with_observed_trend(
    snapshot: AviationWeatherSnapshot,
    history: dict[str, dict[str, Any]],
) -> AviationWeatherSnapshot:
    key = f"{snapshot.icao}|{snapshot.local_date}"
    previous = history.get(key) or {}
    current_time = _parse_time(snapshot.observed_at_utc)
    previous_time = _parse_time(str(previous.get("observed_at_utc") or ""))
    previous_temp = previous.get("current_temp_c")
    previous_max = previous.get("observed_max_c")
    updates: dict[str, float] = {}
    maximum_candidates = [
        value
        for value in (
            snapshot.observed_max_c,
            snapshot.current_temp_c,
            float(previous_max) if previous_max is not None else None,
        )
        if value is not None
    ]
    if maximum_candidates:
        preserved_max = max(maximum_candidates)
        if snapshot.observed_max_c != preserved_max:
            updates["observed_max_c"] = preserved_max
    if (
        current_time is not None
        and previous_time is not None
        and snapshot.current_temp_c is not None
        and previous_temp is not None
    ):
        elapsed = (current_time - previous_time).total_seconds() / 60.0
        change = snapshot.current_temp_c - float(previous_temp)
        if 5 <= elapsed <= 90:
            updates["observation_cadence_minutes"] = elapsed
        if 5 <= elapsed <= 22:
            updates["trend_15m_c"] = change
        if 15 <= elapsed <= 45:
            updates["trend_30m_c"] = change
        if 35 <= elapsed <= 90:
            updates["trend_60m_c"] = change
        if 15 <= elapsed <= 45:
            previous_cloud = previous.get("cloud_cover_pct")
            previous_shortwave = previous.get("shortwave_wm2")
            if snapshot.cloud_cover_pct is not None and previous_cloud is not None:
                updates["cloud_cover_change_30m_pct"] = (
                    snapshot.cloud_cover_pct - float(previous_cloud)
                )
            if snapshot.shortwave_wm2 is not None and previous_shortwave is not None:
                updates["shortwave_change_30m_wm2"] = (
                    snapshot.shortwave_wm2 - float(previous_shortwave)
                )
    if current_time is not None and snapshot.current_temp_c is not None:
        if previous_time is None or current_time > previous_time:
            history[key] = {
                "observed_at_utc": snapshot.observed_at_utc,
                "current_temp_c": snapshot.current_temp_c,
                "observed_max_c": max(maximum_candidates)
                if maximum_candidates else snapshot.observed_max_c,
                "cloud_cover_pct": snapshot.cloud_cover_pct,
                "shortwave_wm2": snapshot.shortwave_wm2,
            }
    return replace(snapshot, **updates) if updates else snapshot


def merge_cutoff_safe_enrichment(
    row: dict[str, Any],
    enrichment: dict[str, Any],
) -> dict[str, Any]:
    if not enrichment:
        return row
    enrichment_cutoff = _parse_time(str(enrichment.get("source_cutoff_utc") or ""))
    book_cutoff = _parse_time(str(row.get("captured_at_utc") or ""))
    if not enrichment_cutoff or not book_cutoff or enrichment_cutoff > book_cutoff:
        return row
    merged = dict(row)
    model = dict(merged.get("model_features") or {})
    model["aviation_weather"] = dict(enrichment.get("fields") or {})
    merged["model_features"] = model
    return merged


def merge_cutoff_safe_cloud_observation(
    row: dict[str, Any],
    cloud_observation: dict[str, Any],
    *,
    max_age_minutes: float = 20.0,
) -> dict[str, Any]:
    """Attach a past, fresh satellite proxy without replacing station truth."""
    if not cloud_observation:
        return row
    observed = _parse_time(
        str(cloud_observation.get("observed_at_utc") or "")
    )
    book_cutoff = _parse_time(str(row.get("captured_at_utc") or ""))
    if observed is None or book_cutoff is None or observed > book_cutoff:
        return row
    age_minutes = (book_cutoff - observed).total_seconds() / 60.0
    if age_minutes < 0.0 or age_minutes > max_age_minutes:
        return row
    merged = dict(row)
    model = dict(merged.get("model_features") or {})
    physics = dict(model.get("aviation_weather") or {})
    physics.update({
        "satellite_observed_at_utc": cloud_observation.get(
            "observed_at_utc"
        ),
        "satellite_age_minutes": round(age_minutes, 3),
        "satellite_cloud_proxy_pct": cloud_observation.get(
            "bright_cloud_proxy_pct"
        ),
        "satellite_cloud_change_20m_pct": cloud_observation.get(
            "cloud_proxy_change_20m_pct"
        ),
        "satellite_cloud_change_signal": cloud_observation.get(
            "cloud_change_signal"
        ),
        "satellite_source": cloud_observation.get("source"),
        "satellite_source_url": cloud_observation.get("source_url"),
        "satellite_measurement_channel": cloud_observation.get(
            "measurement_channel"
        ),
        "satellite_calibration_status": cloud_observation.get(
            "calibration_status"
        ),
        "solar_elevation_deg": cloud_observation.get(
            "solar_elevation_deg"
        ),
    })
    model["aviation_weather"] = physics
    merged["model_features"] = model
    return merged


def load_cloud_rows(paths: list[Path] | Path | None) -> dict[str, dict[str, Any]]:
    """Merge satellite files and keep the newest observation per station."""
    rows: dict[str, dict[str, Any]] = {}
    cloud_paths: list[Path]
    if paths is None:
        cloud_paths = []
    elif isinstance(paths, (str, Path)):
        cloud_paths = [Path(paths)]
    else:
        cloud_paths = [Path(path) for path in paths]
    for cloud_path in cloud_paths:
        cloud_payload = _load(cloud_path, {})
        for icao, candidate in (cloud_payload.get("rows") or {}).items():
            existing = rows.get(str(icao))
            candidate_time = _parse_time(
                str((candidate or {}).get("observed_at_utc") or "")
            )
            existing_time = _parse_time(
                str((existing or {}).get("observed_at_utc") or "")
            )
            if existing is None or (
                candidate_time is not None
                and (existing_time is None or candidate_time > existing_time)
            ):
                rows[str(icao)] = candidate
    return rows


def merge_cutoff_safe_weather_event(
    row: dict[str, Any],
    event_observation: dict[str, Any],
    *,
    max_age_minutes: float = 40.0,
) -> dict[str, Any]:
    """Attach fast station facts as diagnostics without changing trade gates."""
    if not event_observation:
        return row
    observed = _parse_time(
        str(event_observation.get("observed_at_utc") or "")
    )
    received = _parse_time(
        str(
            event_observation.get("first_received_at_utc")
            or event_observation.get("source_cutoff_utc")
            or ""
        )
    )
    book_cutoff = _parse_time(str(row.get("captured_at_utc") or ""))
    if (
        observed is None
        or received is None
        or book_cutoff is None
        or observed > book_cutoff
        or received > book_cutoff
    ):
        return row
    age_minutes = (book_cutoff - observed).total_seconds() / 60.0
    if age_minutes < 0.0 or age_minutes > max_age_minutes:
        return row
    merged = dict(row)
    model = dict(merged.get("model_features") or {})
    physics = dict(model.get("aviation_weather") or {})
    deltas = event_observation.get("deltas") or {}
    physics.update({
        "fast_observation_observed_at_utc": event_observation.get(
            "observed_at_utc"
        ),
        "fast_observation_first_received_at_utc": event_observation.get(
            "first_received_at_utc"
        ),
        "fast_observation_age_minutes": round(age_minutes, 3),
        "visibility_sm": event_observation.get("visibility_sm"),
        "observed_precip_1h_mm": event_observation.get("precip_1h_mm"),
        "observed_snow_depth_mm": event_observation.get("snow_depth_mm"),
        "weather_event_flags": list(
            event_observation.get("event_flags") or []
        ),
        "recent_precipitation_60m": event_observation.get(
            "recent_precipitation_60m"
        ),
        "minutes_since_precipitation": event_observation.get(
            "minutes_since_precipitation"
        ),
        "recent_thunderstorm_60m": event_observation.get(
            "recent_thunderstorm_60m"
        ),
        "weather_event_deltas_10m": dict(deltas.get("10m") or {}),
        "weather_event_deltas_20m": dict(deltas.get("20m") or {}),
        "weather_event_deltas_30m": dict(deltas.get("30m") or {}),
        "weather_event_deltas_60m": dict(deltas.get("60m") or {}),
        "weather_event_source": event_observation.get("source"),
    })
    model["aviation_weather"] = physics
    merged["model_features"] = model
    return merged


def merge_cutoff_safe_marine_context(
    row: dict[str, Any],
    marine_context: dict[str, Any],
    *,
    max_age_minutes: float = 90.0,
) -> dict[str, Any]:
    """Attach marine context as observation-only diagnostics."""
    if not marine_context:
        return row
    observed = _parse_time(str(marine_context.get("observed_at_utc") or ""))
    received = _parse_time(str(marine_context.get("source_cutoff_utc") or ""))
    book_cutoff = _parse_time(str(row.get("captured_at_utc") or ""))
    if (
        observed is None
        or received is None
        or book_cutoff is None
        or observed > book_cutoff
        or received > book_cutoff
    ):
        return row
    age_minutes = (book_cutoff - observed).total_seconds() / 60.0
    if age_minutes < 0.0 or age_minutes > max_age_minutes:
        return row
    merged = dict(row)
    model = dict(merged.get("model_features") or {})
    physics = dict(model.get("aviation_weather") or {})
    physics.update({
        "marine_context_observed_at_utc": marine_context.get(
            "observed_at_utc"
        ),
        "marine_context_age_minutes": round(age_minutes, 3),
        "sea_surface_temperature_c": marine_context.get(
            "sea_surface_temperature_c"
        ),
        "sea_level_height_msl_m": marine_context.get(
            "sea_level_height_msl_m"
        ),
        "marine_grid_distance_km": marine_context.get(
            "marine_grid_distance_km"
        ),
        "coastal_context_available": marine_context.get(
            "coastal_context_available"
        ),
        "direction_to_sea_deg": marine_context.get(
            "direction_to_sea_deg"
        ),
        "onshore_wind_alignment_deg": marine_context.get(
            "onshore_wind_alignment_deg"
        ),
        "land_sea_temperature_contrast_c": marine_context.get(
            "land_sea_temperature_contrast_c"
        ),
        "sea_breeze_candidate": marine_context.get(
            "sea_breeze_candidate"
        ),
        "sea_breeze_evidence": dict(
            marine_context.get("sea_breeze_evidence") or {}
        ),
        "marine_context_source": marine_context.get("source"),
    })
    model["aviation_weather"] = physics
    merged["model_features"] = model
    return merged


def merge_cutoff_safe_aerosol_context(
    row: dict[str, Any],
    aerosol_context: dict[str, Any],
    *,
    max_age_minutes: float = 240.0,
) -> dict[str, Any]:
    """Attach aerosol context as a non-blocking solar diagnostic."""
    if not aerosol_context:
        return row
    observed = _parse_time(str(aerosol_context.get("observed_at_utc") or ""))
    received = _parse_time(str(aerosol_context.get("source_cutoff_utc") or ""))
    book_cutoff = _parse_time(str(row.get("captured_at_utc") or ""))
    if (
        observed is None
        or received is None
        or book_cutoff is None
        or observed > book_cutoff
        or received > book_cutoff
    ):
        return row
    age_minutes = (book_cutoff - observed).total_seconds() / 60.0
    if age_minutes < 0.0 or age_minutes > max_age_minutes:
        return row
    merged = dict(row)
    model = dict(merged.get("model_features") or {})
    physics = dict(model.get("aviation_weather") or {})
    physics.update({
        "aerosol_context_observed_at_utc": aerosol_context.get(
            "observed_at_utc"
        ),
        "aerosol_context_age_minutes": round(age_minutes, 3),
        "pm10_ugm3": aerosol_context.get("pm10_ugm3"),
        "pm2_5_ugm3": aerosol_context.get("pm2_5_ugm3"),
        "dust_ugm3": aerosol_context.get("dust_ugm3"),
        "aerosol_optical_depth_550nm": aerosol_context.get(
            "aerosol_optical_depth_550nm"
        ),
        "solar_attenuation_candidate": aerosol_context.get(
            "solar_attenuation_candidate"
        ),
        "aerosol_context_source": aerosol_context.get("source"),
    })
    model["aviation_weather"] = physics
    merged["model_features"] = model
    return merged


def merge_cutoff_safe_storm_context(
    row: dict[str, Any],
    storm_context: dict[str, Any],
    *,
    max_age_minutes: float = 30.0,
    max_satellite_precipitation_age_minutes: float = 45.0,
) -> dict[str, Any]:
    """Attach storm observations without changing entry gates."""
    if not storm_context:
        return row
    book_cutoff = _parse_time(str(row.get("captured_at_utc") or ""))
    received = _parse_time(
        str(storm_context.get("source_cutoff_utc") or "")
    )
    if book_cutoff is None or received is None or received > book_cutoff:
        return row

    accepted: dict[str, Any] = {
        "lightning_coordinates_available": bool(
            storm_context.get("lightning_coordinates_available")
        ),
        "lightning_coverage_reason": storm_context.get(
            "lightning_coverage_reason"
        ),
    }
    radar_observed = _parse_time(
        str(storm_context.get("radar_observed_at_utc") or "")
    )
    if radar_observed is not None and radar_observed <= book_cutoff:
        radar_age = (book_cutoff - radar_observed).total_seconds() / 60.0
        if 0.0 <= radar_age <= max_age_minutes:
            accepted.update({
                "radar_observed_at_utc": storm_context.get(
                    "radar_observed_at_utc"
                ),
                "radar_age_minutes": round(radar_age, 3),
                "radar_coverage_available": storm_context.get(
                    "radar_coverage_available"
                ),
                "radar_echo_fraction": storm_context.get(
                    "radar_echo_fraction"
                ),
                "radar_echo_present": storm_context.get(
                    "radar_echo_present"
                ),
                "radar_source": storm_context.get("radar_source"),
            })
    satellite_precipitation_observed = _parse_time(
        str(
            storm_context.get(
                "satellite_precipitation_observed_at_utc"
            )
            or ""
        )
    )
    if (
        satellite_precipitation_observed is not None
        and satellite_precipitation_observed <= book_cutoff
    ):
        satellite_precipitation_age = (
            book_cutoff - satellite_precipitation_observed
        ).total_seconds() / 60.0
        if (
            0.0
            <= satellite_precipitation_age
            <= max_satellite_precipitation_age_minutes
        ):
            accepted.update({
                "satellite_precipitation_observed_at_utc": (
                    storm_context.get(
                        "satellite_precipitation_observed_at_utc"
                    )
                ),
                "satellite_precipitation_age_minutes": round(
                    satellite_precipitation_age,
                    3,
                ),
                "satellite_precipitation_coverage_available": (
                    storm_context.get(
                        "satellite_precipitation_coverage_available"
                    )
                ),
                "satellite_precipitation_rate_mm_h": (
                    storm_context.get(
                        "satellite_precipitation_rate_mm_h"
                    )
                ),
                "satellite_precipitation_quality_index": (
                    storm_context.get(
                        "satellite_precipitation_quality_index"
                    )
                ),
                "satellite_precipitation_nearby_fraction": (
                    storm_context.get(
                        "satellite_precipitation_nearby_fraction"
                    )
                ),
                "satellite_precipitation_nearby_present": (
                    storm_context.get(
                        "satellite_precipitation_nearby_present"
                    )
                ),
                "satellite_precipitation_change_signal": (
                    storm_context.get(
                        "satellite_precipitation_change_signal"
                    )
                ),
                "satellite_precipitation_edge_view_warning": (
                    storm_context.get(
                        "satellite_precipitation_edge_view_warning"
                    )
                ),
                "satellite_precipitation_source": storm_context.get(
                    "satellite_precipitation_source"
                ),
            })
    lightning_observed = _parse_time(
        str(storm_context.get("lightning_observed_at_utc") or "")
    )
    if lightning_observed is not None and lightning_observed <= book_cutoff:
        lightning_age = (
            book_cutoff - lightning_observed
        ).total_seconds() / 60.0
        if 0.0 <= lightning_age <= max_age_minutes:
            accepted.update({
                "lightning_observed_at_utc": storm_context.get(
                    "lightning_observed_at_utc"
                ),
                "lightning_age_minutes": round(lightning_age, 3),
                "lightning_activity_nearby": storm_context.get(
                    "lightning_activity_nearby"
                ),
                "lightning_flashes_nearby": storm_context.get(
                    "lightning_flashes_nearby"
                ),
                "lightning_pixels_nearby": storm_context.get(
                    "lightning_pixels_nearby"
                ),
                "lightning_source": storm_context.get(
                    "lightning_source"
                ),
            })
    merged = dict(row)
    model = dict(merged.get("model_features") or {})
    physics = dict(model.get("aviation_weather") or {})
    physics.update(accepted)
    model["aviation_weather"] = physics
    merged["model_features"] = model
    return merged


def without_new_weather_context(
    snapshot: AviationWeatherSnapshot,
) -> AviationWeatherSnapshot:
    """Build the pre-extension view for prospective A/B comparison."""
    return replace(
        snapshot,
        visibility_sm=None,
        observed_precip_1h_mm=None,
        observed_snow_depth_mm=None,
        weather_event_flags=(),
        recent_precipitation_60m=False,
        minutes_since_precipitation=None,
        recent_thunderstorm_60m=False,
        radar_observed_at_utc="",
        radar_age_minutes=None,
        radar_coverage_available=False,
        radar_echo_fraction=None,
        radar_echo_present=False,
        radar_source="",
        satellite_precipitation_observed_at_utc="",
        satellite_precipitation_age_minutes=None,
        satellite_precipitation_coverage_available=False,
        satellite_precipitation_rate_mm_h=None,
        satellite_precipitation_quality_index=None,
        satellite_precipitation_nearby_fraction=None,
        satellite_precipitation_nearby_present=False,
        satellite_precipitation_change_signal="",
        satellite_precipitation_edge_view_warning=False,
        satellite_precipitation_source="",
        lightning_observed_at_utc="",
        lightning_age_minutes=None,
        lightning_activity_nearby=False,
        lightning_flashes_nearby=None,
        lightning_pixels_nearby=None,
        lightning_coordinates_available=False,
        lightning_coverage_reason="",
        lightning_source="",
        weather_event_deltas_10m={},
        weather_event_deltas_20m={},
        weather_event_deltas_30m={},
        weather_event_deltas_60m={},
        sea_surface_temperature_c=None,
        sea_level_height_msl_m=None,
        marine_grid_distance_km=None,
        coastal_context_available=False,
        direction_to_sea_deg=None,
        onshore_wind_alignment_deg=None,
        land_sea_temperature_contrast_c=None,
        sea_breeze_candidate=False,
        sea_breeze_evidence={},
        pm10_ugm3=None,
        pm2_5_ugm3=None,
        dust_ugm3=None,
        aerosol_optical_depth_550nm=None,
        solar_attenuation_candidate=False,
        t925_c=None,
        boundary_layer_height_m=None,
        surface_soil_moisture_m3m3=None,
        forecast_snow_depth_m=None,
        forecast_visibility_m=None,
    )


def run(args: argparse.Namespace) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    state = _load(args.state, {
        "schema_version": SCHEMA,
        "cursors": {},
        "seen": [],
        "verdict_counts": {},
        "observed_scenario_counts": {},
        "observation_history": {},
        "initialized_at_eof": None,
        "safety": SAFETY,
    })
    seen = set(state.get("seen") or ())
    verdict_counts = Counter(state.get("verdict_counts") or {})
    observed_scenario_counts = Counter(
        state.get("observed_scenario_counts") or {}
    )
    prior_decisions = sum(verdict_counts.values())
    has_historical_coverage = (
        "variable_coverage_counts" in state
        and "variable_coverage_known_decisions" in state
    )
    variable_coverage_counts = Counter(
        state.get("variable_coverage_counts") or {}
    )
    variable_coverage_known_decisions = int(
        state.get("variable_coverage_known_decisions") or 0
    )
    variable_coverage_unknown_decisions = int(
        state.get("variable_coverage_unknown_decisions") or 0
    )
    if prior_decisions and not has_historical_coverage:
        variable_coverage_unknown_decisions += prior_decisions
    history = dict(state.get("observation_history") or {})
    journal_rows: list[dict[str, Any]] = []
    health_counts = Counter()
    existing_books = 0
    cursor_advanced_bytes = 0
    enrichment_payload = _load(getattr(args, "enrichment", Path("")), {})
    enrichment_rows = enrichment_payload.get("rows") or {}
    cloud_rows = load_cloud_rows(getattr(args, "cloud_observation", None))
    event_payload = _load(getattr(args, "weather_events", Path("")), {})
    event_rows = event_payload.get("rows") or {}
    marine_payload = _load(getattr(args, "marine_context", Path("")), {})
    marine_rows = marine_payload.get("rows") or {}
    aerosol_payload = _load(getattr(args, "aerosol_context", Path("")), {})
    aerosol_rows = aerosol_payload.get("rows") or {}
    storm_payload = _load(getattr(args, "storm_context", Path("")), {})
    storm_rows = storm_payload.get("rows") or {}

    for book in args.books:
        book = Path(book)
        offset = int((state.get("cursors") or {}).get(str(book), 0))
        if not book.exists():
            health_counts["missing_books"] += 1
            continue
        existing_books += 1
        if args.initialize_at_eof and not state.get("initialized_at_eof"):
            offset = book.stat().st_size
        if offset > book.stat().st_size:
            offset = 0
        committed_offset = offset
        with book.open("rb") as stream:
            stream.seek(offset)
            while True:
                raw_line = stream.readline()
                if not raw_line:
                    break
                if not raw_line.endswith(b"\n"):
                    health_counts["partial_rows"] += 1
                    break
                committed_offset = stream.tell()
                health_counts["complete_rows"] += 1
                try:
                    row = json.loads(raw_line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    health_counts["invalid_rows"] += 1
                    continue
                facts = row.get("weather_facts") or {}
                if row.get("side") != "YES" or not facts.get("date_aligned"):
                    health_counts["ineligible_rows"] += 1
                    continue
                health_counts["eligible_rows"] += 1
                observation_key = (
                    facts.get("observation_utc")
                    or facts.get("weather_snapshot_utc")
                    or row.get("captured_at_utc")
                )
                key = "|".join(str(value or "") for value in (
                    row.get("icao"), row.get("local_date"), observation_key,
                ))
                if key in seen:
                    health_counts["duplicate_observations"] += 1
                    continue
                seen.add(key)
                enrichment = enrichment_rows.get(str(row.get("icao") or "")) or {}
                row = merge_cutoff_safe_enrichment(row, enrichment)
                cloud_observation = cloud_rows.get(
                    str(row.get("icao") or "")
                ) or {}
                row = merge_cutoff_safe_cloud_observation(
                    row,
                    cloud_observation,
                    max_age_minutes=getattr(
                        args,
                        "max_satellite_age_minutes",
                        20.0,
                    ),
                )
                row = merge_cutoff_safe_weather_event(
                    row,
                    event_rows.get(str(row.get("icao") or "")) or {},
                    max_age_minutes=getattr(
                        args,
                        "max_weather_event_age_minutes",
                        40.0,
                    ),
                )
                row = merge_cutoff_safe_marine_context(
                    row,
                    marine_rows.get(str(row.get("icao") or "")) or {},
                    max_age_minutes=getattr(
                        args,
                        "max_marine_context_age_minutes",
                        90.0,
                    ),
                )
                row = merge_cutoff_safe_aerosol_context(
                    row,
                    aerosol_rows.get(str(row.get("icao") or "")) or {},
                    max_age_minutes=getattr(
                        args,
                        "max_aerosol_context_age_minutes",
                        240.0,
                    ),
                )
                row = merge_cutoff_safe_storm_context(
                    row,
                    storm_rows.get(str(row.get("icao") or "")) or {},
                    max_age_minutes=getattr(
                        args,
                        "max_storm_context_age_minutes",
                        30.0,
                    ),
                )
                snapshot = AviationWeatherSnapshot.from_mapping(row)
                snapshot = _with_observed_trend(snapshot, history)
                decision = evaluate_aviation_weather(snapshot, max_source_age_minutes=args.max_source_age_minutes)
                baseline_snapshot = without_new_weather_context(snapshot)
                baseline_decision = evaluate_aviation_weather(
                    baseline_snapshot,
                    max_source_age_minutes=args.max_source_age_minutes,
                )
                delivery = observation_delivery(snapshot)
                verdict_counts[decision.verdict] += 1
                for scenario in set(decision.observed_scenarios):
                    observed_scenario_counts[scenario] += 1
                for group in set(decision.available_variable_groups):
                    variable_coverage_counts[group] += 1
                variable_coverage_known_decisions += 1
                # The observer can read rows appended after this run began.
                # Timestamp each decision when it is actually recorded;
                # reusing the run-start clock can otherwise place a source
                # cutoff in the apparent future and make the timing layer
                # reject an otherwise causal station observation.
                recorded_at_utc = datetime.now(timezone.utc).isoformat(
                    timespec="seconds"
                )
                journal_rows.append({
                    "schema_version": SCHEMA,
                    "recorded_at_utc": recorded_at_utc,
                    "city": snapshot.city,
                    "icao": snapshot.icao,
                    "local_date": snapshot.local_date,
                    "source_cutoff_utc": snapshot.source_cutoff_utc,
                    "weather_snapshot": snapshot.__dict__,
                    "decision": decision.to_dict(),
                    "baseline_weather_snapshot": baseline_snapshot.__dict__,
                    "baseline_decision": baseline_decision.to_dict(),
                    "context_comparison": {
                        "baseline": "fifth_layer_before_weather_context_extension",
                        "enhanced": "fifth_layer_with_observation_context",
                        "verdict_changed": (
                            baseline_decision.verdict != decision.verdict
                        ),
                        "confidence_change": round(
                            decision.confidence
                            - baseline_decision.confidence,
                            4,
                        ),
                        "added_weather_event_flags": list(
                            snapshot.weather_event_flags
                        ),
                        "recent_precipitation_60m": (
                            snapshot.recent_precipitation_60m
                        ),
                        "sea_breeze_candidate": (
                            snapshot.sea_breeze_candidate
                        ),
                        "solar_attenuation_candidate": (
                            snapshot.solar_attenuation_candidate
                        ),
                        "radar_echo_present": (
                            snapshot.radar_echo_present
                        ),
                        "lightning_activity_nearby": (
                            snapshot.lightning_activity_nearby
                        ),
                        "lightning_coordinates_available": (
                            snapshot.lightning_coordinates_available
                        ),
                        "official_outcome_comparison": (
                            "awaiting_official_outcome"
                        ),
                    },
                    "observation_delivery": delivery,
                    "safety": SAFETY,
                })
                health_counts["decisions"] += 1
                health_counts[
                    "observation_delivery_" + delivery["status"]
                ] += 1
            cursor_advanced_bytes += max(0, committed_offset - offset)
            state.setdefault("cursors", {})[str(book)] = committed_offset

    if args.initialize_at_eof and not state.get("initialized_at_eof"):
        state["initialized_at_eof"] = now
    if journal_rows:
        args.journal.parent.mkdir(parents=True, exist_ok=True)
        with args.journal.open("a", encoding="utf-8") as stream:
            for row in journal_rows:
                stream.write(json.dumps(row, ensure_ascii=False, default=list) + "\n")
    state["seen"] = list(seen)[-50000:]
    state["verdict_counts"] = dict(verdict_counts)
    state["observed_scenario_counts"] = dict(observed_scenario_counts)
    state["variable_coverage_counts"] = dict(variable_coverage_counts)
    state["variable_coverage_known_decisions"] = (
        variable_coverage_known_decisions
    )
    state["variable_coverage_unknown_decisions"] = (
        variable_coverage_unknown_decisions
    )
    state["observation_history"] = history
    state["updated_at_utc"] = now
    state["last_decision_at_utc"] = (
        now if journal_rows else state.get("last_decision_at_utc")
    )
    state["consecutive_cycles_without_decisions"] = (
        0
        if journal_rows
        else int(state.get("consecutive_cycles_without_decisions") or 0) + 1
    )
    input_without_decisions = bool(
        health_counts["complete_rows"] and not journal_rows
    )
    state["consecutive_input_cycles_without_decisions"] = (
        int(state.get("consecutive_input_cycles_without_decisions") or 0) + 1
        if input_without_decisions
        else 0
    )
    state["safety"] = SAFETY
    _write_json(args.state, state)
    if existing_books == 0:
        health_status = "degraded"
        health_reason = "no_input_books"
    elif health_counts["eligible_rows"] > (
        health_counts["duplicate_observations"] + len(journal_rows)
    ):
        health_status = "degraded"
        health_reason = "eligible_rows_lost_before_decision"
    elif input_without_decisions:
        health_status = "warning"
        health_reason = (
            "only_duplicate_observations"
            if health_counts["duplicate_observations"]
            else "input_advancing_without_eligible_rows"
        )
    elif journal_rows:
        health_status = "healthy"
        health_reason = "decisions_recorded"
    else:
        health_status = "healthy_idle"
        health_reason = "no_new_complete_rows"
    report = {
        "schema_version": SCHEMA,
        "generated_at_utc": now,
        "prospective_started_at_utc": state.get("initialized_at_eof"),
        "new_decisions": len(journal_rows),
        "total_decisions": sum(verdict_counts.values()),
        "health": {
            "status": health_status,
            "reason": health_reason,
            "existing_books": existing_books,
            "cursor_advanced_bytes": cursor_advanced_bytes,
            "last_decision_at_utc": state.get("last_decision_at_utc"),
            "consecutive_cycles_without_decisions": state[
                "consecutive_cycles_without_decisions"
            ],
            "consecutive_input_cycles_without_decisions": state[
                "consecutive_input_cycles_without_decisions"
            ],
            "counts": dict(health_counts),
        },
        "verdict_counts": dict(verdict_counts),
        "observed_scenario_counts": dict(observed_scenario_counts),
        "variable_coverage": {
            group: variable_coverage_counts[group]
            for group in (
                "temperature_trajectory", "temperature_trend", "surface_energy",
                "moisture", "convection_precipitation", "mixing_advection", "remaining_gain",
            )
        },
        "variable_coverage_meta": {
            "scope": "cumulative",
            "known_decisions": variable_coverage_known_decisions,
            "historical_unknown_decisions": (
                variable_coverage_unknown_decisions
            ),
            "historical_coverage_complete": (
                variable_coverage_unknown_decisions == 0
            ),
        },
        "decision": "collect_prospective_evidence",
        "safety": SAFETY,
    }
    _write_json(args.report, report)
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--book-dir", action="append", default=[])
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--initialize-at-eof", action="store_true")
    parser.add_argument("--max-source-age-minutes", type=float, default=20.0)
    parser.add_argument("--enrichment", type=Path)
    parser.add_argument("--cloud-observation", type=Path, action="append")
    parser.add_argument("--weather-events", type=Path)
    parser.add_argument("--marine-context", type=Path)
    parser.add_argument("--aerosol-context", type=Path)
    parser.add_argument("--storm-context", type=Path)
    parser.add_argument(
        "--max-satellite-age-minutes",
        type=float,
        default=20.0,
    )
    parser.add_argument(
        "--max-weather-event-age-minutes",
        type=float,
        default=40.0,
    )
    parser.add_argument(
        "--max-marine-context-age-minutes",
        type=float,
        default=90.0,
    )
    parser.add_argument(
        "--max-aerosol-context-age-minutes",
        type=float,
        default=240.0,
    )
    parser.add_argument(
        "--max-storm-context-age-minutes",
        type=float,
        default=30.0,
    )
    parsed = parser.parse_args()
    parsed.books = []
    for directory in parsed.book_dir:
        parsed.books.extend(sorted(Path(directory).glob("books_*.jsonl")))
    return parsed


if __name__ == "__main__":
    print(json.dumps(run(parse_args()), ensure_ascii=False, indent=2, sort_keys=True))
