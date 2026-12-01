"""Explainable, market-free aviation-weather verdicts for Tmax shadow research."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Mapping


VERDICTS = {
    "HEATING_CONTINUES",
    "HEATING_LIMITED",
    "COOLING_STARTED",
    "UNCERTAIN",
}

LAKE_BREEZE_WIND_SECTORS = {
    # O'Hare lies west of Lake Michigan. Winds from the east through
    # southeast can carry the cooler lake-modified boundary layer inland.
    "KORD": (30.0, 150.0),
}


def _number(data: Mapping[str, Any], *names: str) -> float | None:
    for name in names:
        value = data.get(name)
        if value is None or value == "":
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return None


def _prefer_number(
    primary: Mapping[str, Any],
    secondary: Mapping[str, Any],
    *names: str,
) -> float | None:
    """Prefer an observation over forecast enrichment for the same fact."""
    value = _number(primary, *names)
    return value if value is not None else _number(secondary, *names)


def _text(data: Mapping[str, Any], *names: str) -> str:
    for name in names:
        value = data.get(name)
        if value not in (None, ""):
            return str(value)
    return ""


@dataclass(frozen=True)
class AviationWeatherSnapshot:
    city: str
    icao: str
    local_date: str
    observed_at_utc: str
    source_cutoff_utc: str
    source_age_minutes: float | None = None
    physics_age_minutes: float | None = None
    physics_observed_at_utc: str = ""
    observation_cadence_minutes: float | None = None
    local_time: str = ""
    day_state: str = ""
    time_of_day_phase: str = ""
    temperature_phase: str = ""
    closeout_mode: bool = False
    current_temp_c: float | None = None
    observed_max_c: float | None = None
    remaining_gain_c: float | None = None
    trend_15m_c: float | None = None
    trend_30m_c: float | None = None
    trend_60m_c: float | None = None
    cloud_category: str = ""
    cloud_cover_pct: float | None = None
    low_cloud_pct: float | None = None
    shortwave_wm2: float | None = None
    clear_sky_shortwave_wm2: float | None = None
    cloud_cover_change_30m_pct: float | None = None
    shortwave_change_30m_wm2: float | None = None
    satellite_cloud_proxy_pct: float | None = None
    satellite_cloud_change_20m_pct: float | None = None
    satellite_age_minutes: float | None = None
    satellite_observed_at_utc: str = ""
    satellite_cloud_change_signal: str = ""
    satellite_source: str = ""
    satellite_source_url: str = ""
    satellite_measurement_channel: str = ""
    satellite_calibration_status: str = ""
    solar_elevation_deg: float | None = None
    humidity_pct: float | None = None
    dew_point_c: float | None = None
    wind_speed_kt: float | None = None
    wind_gust_kt: float | None = None
    wind_direction_deg: float | None = None
    precip_mm_h: float | None = None
    precip_probability_pct: float | None = None
    cape_jkg: float | None = None
    lifted_index: float | None = None
    t850_c: float | None = None
    t925_c: float | None = None
    boundary_layer_height_m: float | None = None
    surface_soil_moisture_m3m3: float | None = None
    forecast_snow_depth_m: float | None = None
    forecast_visibility_m: float | None = None
    pressure_hpa: float | None = None
    visibility_sm: float | None = None
    observed_precip_1h_mm: float | None = None
    observed_snow_depth_mm: float | None = None
    weather_event_flags: tuple[str, ...] = ()
    recent_precipitation_60m: bool = False
    minutes_since_precipitation: float | None = None
    recent_thunderstorm_60m: bool = False
    radar_observed_at_utc: str = ""
    radar_age_minutes: float | None = None
    radar_coverage_available: bool = False
    radar_echo_fraction: float | None = None
    radar_echo_present: bool = False
    radar_source: str = ""
    satellite_precipitation_observed_at_utc: str = ""
    satellite_precipitation_age_minutes: float | None = None
    satellite_precipitation_coverage_available: bool = False
    satellite_precipitation_rate_mm_h: float | None = None
    satellite_precipitation_quality_index: float | None = None
    satellite_precipitation_nearby_fraction: float | None = None
    satellite_precipitation_nearby_present: bool = False
    satellite_precipitation_change_signal: str = ""
    satellite_precipitation_edge_view_warning: bool = False
    satellite_precipitation_source: str = ""
    lightning_observed_at_utc: str = ""
    lightning_age_minutes: float | None = None
    lightning_activity_nearby: bool = False
    lightning_flashes_nearby: float | None = None
    lightning_pixels_nearby: float | None = None
    lightning_coordinates_available: bool = False
    lightning_coverage_reason: str = ""
    lightning_source: str = ""
    weather_event_deltas_10m: Mapping[str, Any] = field(default_factory=dict)
    weather_event_deltas_20m: Mapping[str, Any] = field(default_factory=dict)
    weather_event_deltas_30m: Mapping[str, Any] = field(default_factory=dict)
    weather_event_deltas_60m: Mapping[str, Any] = field(default_factory=dict)
    sea_surface_temperature_c: float | None = None
    sea_level_height_msl_m: float | None = None
    marine_grid_distance_km: float | None = None
    coastal_context_available: bool = False
    direction_to_sea_deg: float | None = None
    onshore_wind_alignment_deg: float | None = None
    land_sea_temperature_contrast_c: float | None = None
    sea_breeze_candidate: bool = False
    sea_breeze_evidence: Mapping[str, Any] = field(default_factory=dict)
    pm10_ugm3: float | None = None
    pm2_5_ugm3: float | None = None
    dust_ugm3: float | None = None
    aerosol_optical_depth_550nm: float | None = None
    solar_attenuation_candidate: bool = False
    phenomena: tuple[str, ...] = ()
    sea_breeze_arrived: bool = False
    cold_advection: bool = False
    minutes_to_window_end: float | None = None
    source_conflict: bool = False
    source_conflict_flags: tuple[str, ...] = ()
    source_conflict_severity: str = "none"
    max_adjusted_from_current: bool = False

    @classmethod
    def from_mapping(cls, row: Mapping[str, Any]) -> "AviationWeatherSnapshot":
        facts = row.get("weather_facts") if isinstance(row.get("weather_facts"), Mapping) else row
        model = row.get("model_features") if isinstance(row.get("model_features"), Mapping) else {}
        physics = model.get("aviation_weather") if isinstance(model.get("aviation_weather"), Mapping) else {}
        combined = {**physics, **facts}
        phenomena = combined.get("phenomena") or ()
        if isinstance(phenomena, str):
            phenomena = tuple(part for part in phenomena.upper().split() if part)
        else:
            phenomena = tuple(str(part).upper() for part in phenomena)
        conflicts = combined.get("source_conflict_flags") or ()
        conflicts = tuple(str(flag).lower() for flag in conflicts)
        weather_events = combined.get("weather_event_flags") or ()
        weather_events = tuple(str(flag).lower() for flag in weather_events)
        critical_markers = {
            "date_mismatch", "station_mismatch", "unit_mismatch",
            "observation_time_reversal", "official_source_conflict",
        }
        medium_markers = {
            "nowcast_conflict", "taf_conflict", "wu_metar_divergence",
            "pws_metar_divergence",
        }
        severity = (
            "critical" if critical_markers.intersection(conflicts)
            else "medium" if medium_markers.intersection(conflicts)
            else "informational" if conflicts
            else "none"
        )
        # Forecast enrichment is context, never a replacement for an observed
        # temperature or the running observed maximum.
        current_temp = _prefer_number(
            facts, physics, "current_temp_c", "temperature_c"
        )
        reported_max = _prefer_number(
            facts, physics, "observed_max_c", "day_max_c"
        )
        adjusted = (
            current_temp is not None
            and reported_max is not None
            and current_temp > reported_max
        )
        effective_max = (
            max(current_temp, reported_max)
            if current_temp is not None and reported_max is not None
            else reported_max
        )
        return cls(
            city=str(row.get("city") or combined.get("city") or ""),
            icao=str(row.get("icao") or combined.get("icao") or "").upper(),
            local_date=str(row.get("local_date") or combined.get("local_date") or ""),
            observed_at_utc=_text(combined, "observation_utc", "weather_snapshot_utc", "observed_at_utc"),
            source_cutoff_utc=_text(row, "captured_at_utc", "received_at_utc")
            or _text(combined, "source_cutoff_utc", "weather_snapshot_utc"),
            source_age_minutes=_number(combined, "observation_age_minutes", "source_age_minutes"),
            physics_age_minutes=_number(combined, "physics_age_minutes"),
            physics_observed_at_utc=_text(combined, "physics_observed_at_utc", "forecast_observed_at_utc"),
            observation_cadence_minutes=_number(
                combined, "observation_cadence_minutes"
            ),
            local_time=_text(combined, "local_time", "observation_time_local"),
            day_state=_text(
                combined, "day_state", "day_state_state"
            ).upper(),
            time_of_day_phase=_text(combined, "time_of_day_phase").lower(),
            temperature_phase=_text(combined, "temperature_phase").lower(),
            closeout_mode=bool(combined.get("closeout_mode")),
            current_temp_c=current_temp,
            observed_max_c=effective_max,
            remaining_gain_c=_prefer_number(
                facts, physics, "remaining_gain_c", "day_state_remaining_gain_c"
            ),
            trend_15m_c=_number(combined, "trend_15m_c", "temperature_trend_15m_c"),
            trend_30m_c=_number(combined, "trend_30m_c", "temperature_trend_30m_c"),
            trend_60m_c=_number(combined, "trend_60m_c", "temperature_trend_60m_c"),
            cloud_category=_text(combined, "cloud_cover_category", "cloud_category").upper(),
            cloud_cover_pct=_number(combined, "cloud_cover_pct", "cloud_cover"),
            low_cloud_pct=_number(combined, "cloud_low_pct", "low_cloud_pct"),
            shortwave_wm2=_number(combined, "sun_shortwave_wm2", "shortwave_wm2", "shortwave_radiation"),
            clear_sky_shortwave_wm2=_number(combined, "clear_sky_shortwave_wm2", "shortwave_clear_sky"),
            cloud_cover_change_30m_pct=_number(
                combined, "cloud_cover_change_30m_pct"
            ),
            shortwave_change_30m_wm2=_number(
                combined, "shortwave_change_30m_wm2"
            ),
            satellite_cloud_proxy_pct=_number(
                combined, "satellite_cloud_proxy_pct"
            ),
            satellite_cloud_change_20m_pct=_number(
                combined, "satellite_cloud_change_20m_pct"
            ),
            satellite_age_minutes=_number(
                combined, "satellite_age_minutes"
            ),
            satellite_observed_at_utc=_text(
                combined, "satellite_observed_at_utc"
            ),
            satellite_cloud_change_signal=_text(
                combined, "satellite_cloud_change_signal"
            ).upper(),
            satellite_source=_text(combined, "satellite_source"),
            satellite_source_url=_text(combined, "satellite_source_url"),
            satellite_measurement_channel=_text(
                combined, "satellite_measurement_channel"
            ),
            satellite_calibration_status=_text(
                combined, "satellite_calibration_status"
            ),
            solar_elevation_deg=_number(combined, "solar_elevation_deg"),
            humidity_pct=_number(combined, "humidity_pct", "relative_humidity_pct", "humidity"),
            dew_point_c=_number(combined, "dew_point_c", "dewpoint_c"),
            wind_speed_kt=_number(combined, "wind_speed_knots", "wind_speed_kt"),
            wind_gust_kt=_number(combined, "wind_gust_knots", "wind_gust_kt"),
            wind_direction_deg=_number(combined, "wind_direction_deg", "wind_dir_deg"),
            precip_mm_h=_number(combined, "precip_now_mm_h", "precip_mm_h", "precip"),
            precip_probability_pct=_number(combined, "precip_prob_pct", "precip_probability_pct"),
            cape_jkg=_number(combined, "cape_jkg", "cape"),
            lifted_index=_number(combined, "lifted_index"),
            t850_c=_number(combined, "t850_c", "temperature_850hpa_c", "t850"),
            t925_c=_number(combined, "t925_c", "temperature_925hpa_c", "t925"),
            boundary_layer_height_m=_number(
                combined, "boundary_layer_height_m"
            ),
            surface_soil_moisture_m3m3=_number(
                combined, "surface_soil_moisture_m3m3"
            ),
            forecast_snow_depth_m=_number(
                combined, "forecast_snow_depth_m"
            ),
            forecast_visibility_m=_number(
                combined, "forecast_visibility_m"
            ),
            pressure_hpa=_number(combined, "pressure_hpa", "surface_pressure_hpa"),
            visibility_sm=_number(combined, "visibility_sm"),
            observed_precip_1h_mm=_number(
                combined, "observed_precip_1h_mm"
            ),
            observed_snow_depth_mm=_number(
                combined, "observed_snow_depth_mm"
            ),
            weather_event_flags=weather_events,
            recent_precipitation_60m=bool(
                combined.get("recent_precipitation_60m")
            ),
            minutes_since_precipitation=_number(
                combined, "minutes_since_precipitation"
            ),
            recent_thunderstorm_60m=bool(
                combined.get("recent_thunderstorm_60m")
            ),
            radar_observed_at_utc=_text(
                combined, "radar_observed_at_utc"
            ),
            radar_age_minutes=_number(combined, "radar_age_minutes"),
            radar_coverage_available=bool(
                combined.get("radar_coverage_available")
            ),
            radar_echo_fraction=_number(
                combined, "radar_echo_fraction"
            ),
            radar_echo_present=bool(
                combined.get("radar_echo_present")
            ),
            radar_source=_text(combined, "radar_source"),
            satellite_precipitation_observed_at_utc=_text(
                combined, "satellite_precipitation_observed_at_utc"
            ),
            satellite_precipitation_age_minutes=_number(
                combined, "satellite_precipitation_age_minutes"
            ),
            satellite_precipitation_coverage_available=bool(
                combined.get(
                    "satellite_precipitation_coverage_available"
                )
            ),
            satellite_precipitation_rate_mm_h=_number(
                combined, "satellite_precipitation_rate_mm_h"
            ),
            satellite_precipitation_quality_index=_number(
                combined, "satellite_precipitation_quality_index"
            ),
            satellite_precipitation_nearby_fraction=_number(
                combined, "satellite_precipitation_nearby_fraction"
            ),
            satellite_precipitation_nearby_present=bool(
                combined.get("satellite_precipitation_nearby_present")
            ),
            satellite_precipitation_change_signal=_text(
                combined, "satellite_precipitation_change_signal"
            ),
            satellite_precipitation_edge_view_warning=bool(
                combined.get(
                    "satellite_precipitation_edge_view_warning"
                )
            ),
            satellite_precipitation_source=_text(
                combined, "satellite_precipitation_source"
            ),
            lightning_observed_at_utc=_text(
                combined, "lightning_observed_at_utc"
            ),
            lightning_age_minutes=_number(
                combined, "lightning_age_minutes"
            ),
            lightning_activity_nearby=bool(
                combined.get("lightning_activity_nearby")
            ),
            lightning_flashes_nearby=_number(
                combined, "lightning_flashes_nearby"
            ),
            lightning_pixels_nearby=_number(
                combined, "lightning_pixels_nearby"
            ),
            lightning_coordinates_available=bool(
                combined.get("lightning_coordinates_available")
            ),
            lightning_coverage_reason=_text(
                combined, "lightning_coverage_reason"
            ),
            lightning_source=_text(combined, "lightning_source"),
            weather_event_deltas_10m=dict(
                combined.get("weather_event_deltas_10m") or {}
            ),
            weather_event_deltas_20m=dict(
                combined.get("weather_event_deltas_20m") or {}
            ),
            weather_event_deltas_30m=dict(
                combined.get("weather_event_deltas_30m") or {}
            ),
            weather_event_deltas_60m=dict(
                combined.get("weather_event_deltas_60m") or {}
            ),
            sea_surface_temperature_c=_number(
                combined, "sea_surface_temperature_c"
            ),
            sea_level_height_msl_m=_number(
                combined, "sea_level_height_msl_m"
            ),
            marine_grid_distance_km=_number(
                combined, "marine_grid_distance_km"
            ),
            coastal_context_available=bool(
                combined.get("coastal_context_available")
            ),
            direction_to_sea_deg=_number(
                combined, "direction_to_sea_deg"
            ),
            onshore_wind_alignment_deg=_number(
                combined, "onshore_wind_alignment_deg"
            ),
            land_sea_temperature_contrast_c=_number(
                combined, "land_sea_temperature_contrast_c"
            ),
            sea_breeze_candidate=bool(
                combined.get("sea_breeze_candidate")
            ),
            sea_breeze_evidence=dict(
                combined.get("sea_breeze_evidence") or {}
            ),
            pm10_ugm3=_number(combined, "pm10_ugm3"),
            pm2_5_ugm3=_number(combined, "pm2_5_ugm3"),
            dust_ugm3=_number(combined, "dust_ugm3"),
            aerosol_optical_depth_550nm=_number(
                combined, "aerosol_optical_depth_550nm"
            ),
            solar_attenuation_candidate=bool(
                combined.get("solar_attenuation_candidate")
            ),
            phenomena=phenomena,
            sea_breeze_arrived=bool(combined.get("sea_breeze_arrived")),
            cold_advection=bool(combined.get("cold_advection")),
            minutes_to_window_end=_number(combined, "minutes_to_window_end"),
            # Typed flags take precedence over the legacy aggregate boolean.
            # The boolean remains a critical fallback only when no classifier
            # evidence is available.
            source_conflict=severity == "critical"
            or (not conflicts and bool(combined.get("source_conflict"))),
            source_conflict_flags=conflicts,
            source_conflict_severity=severity,
            max_adjusted_from_current=adjusted,
        )


@dataclass
class AviationWeatherDecision:
    verdict: str
    confidence: float
    remaining_gain_low_c: float | None
    remaining_gain_median_c: float | None
    remaining_gain_high_c: float | None
    supporting_factors: list[str] = field(default_factory=list)
    opposing_factors: list[str] = field(default_factory=list)
    hard_blocks: list[str] = field(default_factory=list)
    missing_variables: list[str] = field(default_factory=list)
    available_variable_groups: list[str] = field(default_factory=list)
    recommended_gate: str = "observe_only"
    thermal_phase: str = "INTRADAY"
    data_quality_flags: list[str] = field(default_factory=list)
    diagnostic_flags: list[str] = field(default_factory=list)
    observed_scenarios: list[str] = field(default_factory=list)
    paper_management_advisory: str = "no_hold_override"

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["schema_version"] = "aviation_weather_decision_v2"
        return payload


def _direction_in_sector(
    direction_deg: float | None,
    sector: tuple[float, float] | None,
) -> bool:
    if direction_deg is None or sector is None:
        return False
    direction = direction_deg % 360.0
    start, end = sector
    return start <= direction <= end


def observe_weather_scenarios(
    snapshot: AviationWeatherSnapshot,
) -> list[str]:
    """Describe weather patterns without changing the trading decision.

    These labels are deliberately computed outside the scoring path. They are
    evidence for prospective comparison and screenshot replay, not gates.
    """
    scenarios: list[str] = []
    at_running_maximum = bool(
        snapshot.current_temp_c is not None
        and snapshot.observed_max_c is not None
        and snapshot.current_temp_c >= snapshot.observed_max_c - 0.1
    )
    plateau_or_cooling = bool(
        snapshot.trend_30m_c is not None
        and snapshot.trend_30m_c <= 0.2
    )
    usable_surface_observation = bool(
        snapshot.source_age_minutes is None
        or snapshot.source_age_minutes <= max(
            35.0,
            (snapshot.observation_cadence_minutes or 30.0) + 5.0,
        )
    )

    marine_evidence = bool(
        snapshot.coastal_context_available
        and (
            snapshot.sea_breeze_candidate
            or snapshot.sea_breeze_arrived
            or (
                snapshot.onshore_wind_alignment_deg is not None
                and snapshot.onshore_wind_alignment_deg <= 50.0
                and snapshot.land_sea_temperature_contrast_c is not None
                and snapshot.land_sea_temperature_contrast_c >= 2.0
                and snapshot.wind_speed_kt is not None
                and 3.0 <= snapshot.wind_speed_kt <= 22.0
            )
        )
    )
    if usable_surface_observation and marine_evidence and plateau_or_cooling:
        scenarios.append("coastal_marine_heating_cap")

    moisture_or_convective_cap = bool(
        (snapshot.humidity_pct is not None and snapshot.humidity_pct >= 65.0)
        or snapshot.recent_precipitation_60m
        or snapshot.recent_thunderstorm_60m
        or (snapshot.precip_mm_h is not None and snapshot.precip_mm_h >= 0.2)
    )
    if (
        usable_surface_observation
        and at_running_maximum
        and plateau_or_cooling
        and snapshot.remaining_gain_c is not None
        and snapshot.remaining_gain_c <= 0.3
        and moisture_or_convective_cap
    ):
        scenarios.append("current_max_upper_step_cap_candidate")

    lake_sector = LAKE_BREEZE_WIND_SECTORS.get(snapshot.icao)
    lake_breeze_evidence = bool(
        _direction_in_sector(snapshot.wind_direction_deg, lake_sector)
        and snapshot.wind_speed_kt is not None
        and 3.0 <= snapshot.wind_speed_kt <= 22.0
        and plateau_or_cooling
        and snapshot.current_temp_c is not None
        and snapshot.observed_max_c is not None
        and snapshot.current_temp_c <= snapshot.observed_max_c
    )
    if usable_surface_observation and lake_breeze_evidence:
        scenarios.append("lake_breeze_heating_cap")

    satellite_clearing = bool(
        snapshot.satellite_age_minutes is not None
        and 0.0 <= snapshot.satellite_age_minutes <= 15.0
        and snapshot.satellite_cloud_change_signal.upper()
        in {"CLEARING", "RAPID_CLEARING"}
        and (
            snapshot.solar_elevation_deg is None
            or snapshot.solar_elevation_deg >= 10.0
        )
    )
    surface_clearing = bool(
        snapshot.cloud_cover_change_30m_pct is not None
        and snapshot.cloud_cover_change_30m_pct <= -20.0
    )
    energy_recovered = bool(
        (snapshot.shortwave_wm2 is not None and snapshot.shortwave_wm2 >= 500.0)
        or (
            snapshot.shortwave_change_30m_wm2 is not None
            and snapshot.shortwave_change_30m_wm2 >= 120.0
        )
    )
    renewed_warming = any(
        trend is not None and trend >= 0.3
        for trend in (snapshot.trend_15m_c, snapshot.trend_30m_c)
    )
    if (
        usable_surface_observation
        and (satellite_clearing or surface_clearing)
        and energy_recovered
        and renewed_warming
    ):
        scenarios.append("post_cloud_clearing_reheat")

    return scenarios


def evaluate_aviation_weather(
    snapshot: AviationWeatherSnapshot,
    *,
    max_source_age_minutes: float = 20.0,
) -> AviationWeatherDecision:
    support: list[str] = []
    oppose: list[str] = []
    blocks: list[str] = []
    groups: list[str] = []
    missing: list[str] = []
    data_quality_flags: list[str] = []
    diagnostic_flags: list[str] = []
    score = 0.0
    physics_stale = (
        snapshot.physics_age_minutes is not None
        and snapshot.physics_age_minutes > max_source_age_minutes + 10.0
    )
    if physics_stale:
        data_quality_flags.append("stale_physics")
        oppose.append(
            f"physics enrichment is stale ({snapshot.physics_age_minutes:.0f} min); "
            "forecast-derived fields are informational only"
        )
    upstream_closeout = snapshot.closeout_mode or snapshot.temperature_phase in {
        "past_peak", "closing_day", "closed",
    }
    early_local_day = snapshot.time_of_day_phase in {
        "late_night", "overnight", "morning", "early_morning",
    }
    overnight_cap = upstream_closeout and early_local_day
    thermal_phase = "PROVISIONAL_OVERNIGHT_CAP" if overnight_cap else "INTRADAY"
    if overnight_cap:
        data_quality_flags.append("overnight_max_not_final")
        oppose.append(
            "upstream closeout conflicts with the early local-day phase; "
            "the running maximum remains provisional"
        )

    if snapshot.current_temp_c is not None and snapshot.observed_max_c is not None:
        groups.append("temperature_trajectory")
        if snapshot.current_temp_c >= snapshot.observed_max_c - 0.1:
            support.append("current temperature is at the observed daily maximum")
            score += 1.0
        elif snapshot.current_temp_c <= snapshot.observed_max_c - 0.6:
            oppose.append("current temperature is materially below the daily maximum")
            score -= 1.5
        if snapshot.max_adjusted_from_current:
            support.append("daily maximum was advanced to the newer current observation")
    else:
        missing.append("temperature_trajectory")

    trends = [v for v in (snapshot.trend_15m_c, snapshot.trend_30m_c, snapshot.trend_60m_c) if v is not None]
    energy_recovery_visible = bool(
        (snapshot.shortwave_wm2 is not None and snapshot.shortwave_wm2 >= 500)
        or (
            snapshot.shortwave_change_30m_wm2 is not None
            and snapshot.shortwave_change_30m_wm2 >= 120
        )
        or snapshot.cloud_category.upper() in {"CLR", "CAVOK", "FEW", "SCT"}
    )
    brief_temperature_dip = bool(
        snapshot.trend_30m_c is not None
        and snapshot.trend_30m_c <= -0.3
        and snapshot.trend_60m_c is not None
        and snapshot.trend_60m_c >= 0.0
        and energy_recovery_visible
    )
    if trends:
        groups.append("temperature_trend")
        trend = snapshot.trend_30m_c if snapshot.trend_30m_c is not None else trends[0]
        if trend >= 0.3:
            support.append(f"temperature trend remains positive ({trend:+.1f}C)")
            score += 1.5
        elif trend <= -0.3:
            if brief_temperature_dip:
                oppose.append(
                    f"brief temperature dip ({trend:+.1f}C) inside a "
                    "non-negative hourly path"
                )
                score -= 0.5
                diagnostic_flags.append("brief_temperature_dip_not_sustained_cooling")
            else:
                oppose.append(f"temperature trend has reversed ({trend:+.1f}C)")
                score -= 2.0
            if (
                not brief_temperature_dip
                and snapshot.current_temp_c is not None
                and snapshot.observed_max_c is not None
                and snapshot.current_temp_c < snapshot.observed_max_c
            ):
                blocks.append("sustained cooling after the observed maximum")
    else:
        missing.append("temperature_trend")

    cloud = snapshot.cloud_category.upper()
    satellite_fresh = (
        snapshot.satellite_age_minutes is not None
        and 0.0 <= snapshot.satellite_age_minutes <= 15.0
    )
    satellite_daylight = (
        snapshot.solar_elevation_deg is not None
        and snapshot.solar_elevation_deg >= 10.0
    )
    satellite_signal = snapshot.satellite_cloud_change_signal.upper()
    if (
        cloud
        or snapshot.cloud_cover_pct is not None
        or snapshot.shortwave_wm2 is not None
        or snapshot.satellite_cloud_proxy_pct is not None
    ):
        groups.append("surface_energy")
        ratio = None
        if (
            not physics_stale
            and snapshot.shortwave_wm2 is not None
            and snapshot.clear_sky_shortwave_wm2
        ):
            ratio = snapshot.shortwave_wm2 / snapshot.clear_sky_shortwave_wm2
        if (ratio is not None and ratio >= 0.7) or (
            not physics_stale
            and snapshot.shortwave_wm2 is not None
            and snapshot.shortwave_wm2 >= 600
        ):
            support.append("strong surface solar energy")
            score += 1.5
        if (
            satellite_fresh
            and satellite_daylight
            and satellite_signal in {"CLEARING", "RAPID_CLEARING"}
        ):
            support.append(
                "fresh satellite cloud field is clearing around the station"
            )
            score += 1.25 if satellite_signal == "RAPID_CLEARING" else 0.75
            diagnostic_flags.append("satellite_cloud_clearing")
        elif (
            satellite_fresh
            and satellite_daylight
            and satellite_signal == "CLOUD_BUILDING"
        ):
            oppose.append(
                "fresh satellite cloud field is building around the station"
            )
            score -= 0.75
            diagnostic_flags.append("satellite_cloud_building")
        elif (
            snapshot.satellite_cloud_proxy_pct is not None
            and not satellite_fresh
        ):
            data_quality_flags.append("stale_satellite_cloud_context")
        if cloud in {"CLR", "CAVOK", "FEW"} and snapshot.shortwave_wm2 is None:
            support.append(f"limited cloud cover ({cloud})")
            score += 0.5
        dense_cloud = cloud in {"BKN", "OVC"} or (snapshot.low_cloud_pct or 0) >= 75
        weak_sun = (
            not physics_stale
            and snapshot.shortwave_wm2 is not None
            and snapshot.shortwave_wm2 < 300
        )
        if dense_cloud:
            oppose.append("dense or extensive low cloud limits surface heating")
            score -= 1.5
        if dense_cloud and weak_sun:
            blocks.append("dense low cloud with weak measured radiation")
        clearing = (
            snapshot.cloud_cover_change_30m_pct is not None
            and snapshot.cloud_cover_change_30m_pct <= -20
        )
        radiation_jump = (
            not physics_stale
            and
            snapshot.shortwave_change_30m_wm2 is not None
            and snapshot.shortwave_change_30m_wm2 >= 150
        )
        if clearing or radiation_jump:
            details = []
            if clearing:
                details.append(
                    f"cloud {snapshot.cloud_cover_change_30m_pct:+.0f} points"
                )
            if radiation_jump:
                details.append(
                    f"shortwave {snapshot.shortwave_change_30m_wm2:+.0f} W/m2"
                )
            support.append("rapid clearing/energy recovery (" + ", ".join(details) + ")")
            score += 1.5 if clearing and radiation_jump else 1.0
        cloud_thickening = (
            snapshot.cloud_cover_change_30m_pct is not None
            and snapshot.cloud_cover_change_30m_pct >= 25
        )
        radiation_drop = (
            not physics_stale
            and
            snapshot.shortwave_change_30m_wm2 is not None
            and snapshot.shortwave_change_30m_wm2 <= -180
        )
        if cloud_thickening or radiation_drop:
            oppose.append("surface energy is deteriorating rapidly")
            score -= 1.0
    else:
        missing.append("surface_energy")

    if snapshot.humidity_pct is not None or snapshot.dew_point_c is not None:
        groups.append("moisture")
        deficit = None
        if snapshot.current_temp_c is not None and snapshot.dew_point_c is not None:
            deficit = snapshot.current_temp_c - snapshot.dew_point_c
        if (snapshot.humidity_pct or 0) >= 85 and deficit is not None and deficit <= 3:
            oppose.append("near-saturated boundary layer limits efficient heating")
            score -= 1.0
        elif deficit is not None and deficit >= 8:
            support.append("dry boundary layer still permits efficient heating")
            score += 0.5
    else:
        missing.append("moisture")

    convective_codes = {
        "TS", "TSRA", "-TSRA", "+TSRA", "VCTS",
        "SH", "SHRA", "RA", "-RA", "+RA", "SQ",
    }
    active_weather = bool(convective_codes.intersection(snapshot.phenomena))
    recovering_from_convection = bool(
        ((snapshot.precip_mm_h or 0) >= 0.2 or active_weather)
        and snapshot.current_temp_c is not None
        and snapshot.observed_max_c is not None
        and snapshot.current_temp_c >= snapshot.observed_max_c - 0.5
        and any(
            trend is not None and trend >= 0.3
            for trend in (snapshot.trend_15m_c, snapshot.trend_30m_c)
        )
        and energy_recovery_visible
    )
    if snapshot.precip_mm_h is not None or snapshot.cape_jkg is not None or snapshot.phenomena:
        groups.append("convection_precipitation")
        if recovering_from_convection:
            support.append(
                "temperature and solar energy are recovering after a "
                "convective shower"
            )
            score += 1.0
            diagnostic_flags.append("transient_convective_dip_recovering")
        elif (not physics_stale and (snapshot.precip_mm_h or 0) >= 0.2) or active_weather:
            blocks.append("active precipitation or convective outflow")
        elif (
            not physics_stale
            and (snapshot.cape_jkg or 0) >= 1200
            and (snapshot.lifted_index is None or snapshot.lifted_index < 0)
        ):
            oppose.append("strong convective potential can abruptly cap heating")
            score -= 1.0
    else:
        missing.append("convection_precipitation")

    if snapshot.wind_speed_kt is not None or snapshot.t850_c is not None:
        groups.append("mixing_advection")
        if snapshot.cold_advection:
            blocks.append("cold advection is established")
        if snapshot.sea_breeze_arrived:
            blocks.append("cool marine breeze has arrived")
        if snapshot.wind_gust_kt is not None and snapshot.wind_gust_kt >= 30:
            oppose.append("strong gusts increase regime-change risk")
            score -= 0.5
        if (
            not physics_stale
            and snapshot.t850_c is not None
            and snapshot.current_temp_c is not None
        ):
            if snapshot.t850_c >= snapshot.current_temp_c + 2:
                blocks.append("warm-layer inversion caps surface mixing")
            elif snapshot.current_temp_c - snapshot.t850_c >= 12:
                oppose.append("surface-to-850hPa profile is already strongly heated")
                score -= 0.5
    else:
        missing.append("mixing_advection")

    cadence_grace_limit = max_source_age_minutes + 10.0
    if snapshot.observation_cadence_minutes is not None:
        cadence_grace_limit = max(
            cadence_grace_limit,
            snapshot.observation_cadence_minutes + 5.0,
        )
    delayed = (
        snapshot.source_age_minutes is not None
        and snapshot.source_age_minutes > max_source_age_minutes
    )
    # Many aviation stations report every 30 minutes. A hard cliff at exactly
    # 20 minutes turned a 20.1-minute Tokyo observation into UNCERTAIN even
    # though it had already printed the winning temperature. Retain a short
    # cadence grace as lower-confidence evidence; hard-block only beyond it.
    stale = (
        snapshot.source_age_minutes is not None
        and snapshot.source_age_minutes > cadence_grace_limit
    )
    if delayed and not stale:
        oppose.append(
            f"weather observation is delayed but within cadence grace "
            f"({snapshot.source_age_minutes:.0f} min; "
            f"cadence {snapshot.observation_cadence_minutes or 30:.0f} min)"
        )
        score -= 0.3
    if stale:
        blocks.append(f"weather observation is stale ({snapshot.source_age_minutes:.0f} min)")
    if snapshot.source_conflict_severity == "medium":
        oppose.append(
            "non-critical forecast/source disagreement: "
            + ",".join(snapshot.source_conflict_flags)
        )
        score -= 0.5
    elif snapshot.source_conflict_severity == "informational":
        support.append(
            "source warning retained as informational: "
            + ",".join(snapshot.source_conflict_flags)
        )
    if snapshot.source_conflict:
        blocks.append("weather sources conflict")
    if snapshot.minutes_to_window_end is not None and snapshot.minutes_to_window_end <= 20:
        oppose.append("little time remains in the local Tmax window")
        score -= 1.0

    raw_gain = snapshot.remaining_gain_c
    gain = raw_gain
    strong_live_heating = bool(
        snapshot.current_temp_c is not None
        and snapshot.observed_max_c is not None
        and snapshot.current_temp_c >= snapshot.observed_max_c - 0.1
        and (
            (snapshot.trend_30m_c is not None and snapshot.trend_30m_c >= 0.8)
            or (snapshot.trend_60m_c is not None and snapshot.trend_60m_c >= 1.2)
        )
        and (
            snapshot.minutes_to_window_end is None
            or snapshot.minutes_to_window_end > 30
        )
        and not snapshot.sea_breeze_arrived
        and not snapshot.cold_advection
        and not active_weather
        and (snapshot.precip_mm_h is None or snapshot.precip_mm_h < 0.2)
    )
    # Manila 2026-07-27 exposed a specific reconciliation defect: a slow
    # remaining-gain estimate said +0.2C while the station was still at the
    # running maximum and warming roughly +2C/hour before noon.  Keep the raw
    # estimate visible, but do not let it overrule stronger contemporaneous
    # observations.  This is a diagnostic adjustment, not an entry filter.
    if raw_gain is not None and raw_gain <= 0.2 and strong_live_heating:
        trend_floor = max(
            value
            for value in (
                0.8,
                snapshot.trend_30m_c,
                (snapshot.trend_60m_c / 2.0)
                if snapshot.trend_60m_c is not None else None,
            )
            if value is not None
        )
        gain = min(1.2, trend_floor)
        support.append(
            "live temperature rise overrides a lagging exhausted "
            f"remaining-gain estimate ({raw_gain:.1f}C -> {gain:.1f}C)"
        )
        diagnostic_flags.append("remaining_gain_understates_active_heating")
    if gain is not None:
        groups.append("remaining_gain")
        if gain >= 0.8:
            support.append(f"remaining-gain model allows about {gain:.1f}C")
            score += 1.0
        elif gain <= 0.2:
            oppose.append(f"remaining-gain model is nearly exhausted ({gain:.1f}C)")
            score -= 1.0
    else:
        missing.append("remaining_gain")

    coverage = len(set(groups)) / 7.0
    hard_cooling = any(
        marker in block
        for block in blocks
        for marker in ("cooling after", "cold advection", "marine breeze", "precipitation")
    )
    if overnight_cap:
        verdict = "UNCERTAIN"
        gate = "observe_only"
    elif stale or snapshot.source_conflict or len(set(groups)) < 3:
        verdict = "UNCERTAIN"
        gate = "observe_only"
    elif hard_cooling:
        verdict = "COOLING_STARTED"
        gate = "block_next_degree"
    elif blocks:
        verdict = "HEATING_LIMITED"
        gate = "block_next_degree"
    elif score >= 2.0 and (gain is None or gain >= 0.4):
        verdict = "HEATING_CONTINUES"
        gate = "allow_shadow_review"
    elif score <= -1.5:
        verdict = "COOLING_STARTED"
        gate = "block_next_degree"
    else:
        verdict = "HEATING_LIMITED"
        gate = "limit_to_current_bucket"

    median = gain
    if median is None and verdict == "HEATING_CONTINUES":
        median = 0.6
    if median is None and verdict == "HEATING_LIMITED":
        median = 0.2
    if median is None and verdict == "COOLING_STARTED":
        median = 0.0
    uncertainty = max(0.2, 0.8 - 0.5 * coverage)
    low = max(0.0, median - uncertainty) if median is not None else None
    high = max(0.0, median + uncertainty) if median is not None else None
    confidence = min(0.95, max(0.1, 0.35 + 0.5 * coverage - 0.08 * len(blocks)))
    if verdict == "HEATING_CONTINUES":
        paper_management_advisory = "protect_hold_lane"
    elif "transient_convective_dip_recovering" in diagnostic_flags:
        paper_management_advisory = "keep_hold_lane_open_for_next_observation"
    elif "brief_temperature_dip_not_sustained_cooling" in diagnostic_flags:
        paper_management_advisory = "keep_hold_lane_open_for_next_observation"
    else:
        paper_management_advisory = "no_hold_override"
    decision = AviationWeatherDecision(
        verdict=verdict,
        confidence=round(confidence, 3),
        remaining_gain_low_c=round(low, 2) if low is not None else None,
        remaining_gain_median_c=round(median, 2) if median is not None else None,
        remaining_gain_high_c=round(high, 2) if high is not None else None,
        supporting_factors=support,
        opposing_factors=oppose,
        hard_blocks=blocks,
        missing_variables=sorted(set(missing)),
        available_variable_groups=sorted(set(groups)),
        recommended_gate=gate,
        thermal_phase=thermal_phase,
        data_quality_flags=sorted(set(data_quality_flags)),
        diagnostic_flags=sorted(set(diagnostic_flags)),
        observed_scenarios=observe_weather_scenarios(snapshot),
        paper_management_advisory=paper_management_advisory,
    )
    assert decision.verdict in VERDICTS
    return decision
