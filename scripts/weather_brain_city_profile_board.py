#!/usr/bin/env python3
"""City weather-profile board for the weather brain.

This report gives the brain a stable, weather-first "inside view" of each city:
moisture character, water influence, thermal style, cloud/wind habits, and how
that should shape bucket reasoning. It is read-only model context only.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.polymarket_weather_topology_watchdog import read_station_assignments  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
TEMPERATURE_CORE_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
WEATHER_IMPACT_JSON = ANALYSIS_DIR / "weather_variable_impact_board.json"
HEATING_PATH_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
BUCKET_PROBABILITY_JSON = ANALYSIS_DIR / "bucket_probability_core_board.json"
PEAK_TIMING_JSON = BASE_DIR / "config" / "peak_timing_profiles.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_city_profile_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_city_profile_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_city_profile_board.csv"

COASTAL_OR_MARINE = {
    "EGLC",
    "EHAM",
    "FACT",
    "HKO",
    "KHOU",
    "KLAX",
    "KMIA",
    "KSEA",
    "LFPB",
    "LLBG",
    "LTFM",
    "NZWN",
    "RJTT",
    "RKPK",
    "RKSI",
    "WSSS",
    "WMKK",
    "ZGSZ",
    "ZSQD",
    "ZSPD",
}
WATER_BRAKE_STRONG = {"EGLC", "EHAM", "FACT", "HKO", "KLAX", "KMIA", "KSEA", "NZWN", "RJTT", "RKPK", "RKSI", "WSSS", "ZGSZ", "ZSQD", "ZSPD"}
HUMID_BASE = {"FACT", "HKO", "KHOU", "KMIA", "RKPK", "RKSI", "RPLL", "VILK", "WMKK", "WSSS", "ZGSZ", "ZHHH", "ZSQD", "ZSPD", "ZUCK", "ZUUU"}
DRY_BASE = {"KAUS", "KDAL", "KBKF", "LEMD", "LTAC", "MMMX"}
CONTINENTAL_FAST = {"KAUS", "KATL", "KDAL", "KBKF", "LEMD", "LTAC", "UUWW", "VILK", "ZBAA"}
CONTINENTAL_MIXED = {"CYYZ", "EDDM", "EFHK", "EPWA", "KATL", "KLGA", "KORD", "LIMC", "ZBAA", "ZUUU"}
LAKE_OR_BIG_WATER_INFLUENCE = {"CYYZ", "EFHK", "KORD", "KLGA", "UUWW"}
LOW_CLOUD_PRONE = {"EGLC", "EHAM", "EFHK", "KSEA", "KLAX", "KMIA", "NZWN", "RJTT", "RKSI", "WSSS"}
CONVECTIVE_CLOUD_PRONE = {"KATL", "KHOU", "KMIA", "RPLL", "VILK", "WMKK", "WSSS", "ZGSZ", "ZHHH", "ZUCK", "ZUUU"}
SEA_BREEZE_PRONE = {"EGLC", "FACT", "HKO", "KLAX", "KMIA", "KSEA", "NZWN", "RJTT", "RKPK", "RKSI", "WSSS", "ZGSZ", "ZSQD", "ZSPD"}
FLIP_PRONE_WEATHER = CONVECTIVE_CLOUD_PRONE | SEA_BREEZE_PRONE | LAKE_OR_BIG_WATER_INFLUENCE


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def base_moisture_profile(icao: str) -> str:
    if icao in HUMID_BASE:
        return "humid"
    if icao in DRY_BASE:
        return "dry"
    if icao in COASTAL_OR_MARINE or icao in LAKE_OR_BIG_WATER_INFLUENCE:
        return "mixed_marine"
    return "mixed_continental"


def water_proximity(icao: str) -> str:
    if icao in WATER_BRAKE_STRONG:
        return "coastal_or_marine"
    if icao in LAKE_OR_BIG_WATER_INFLUENCE:
        return "lake_or_big_water_influence"
    if icao in COASTAL_OR_MARINE:
        return "near_water_mixed"
    return "inland"


def thermal_style(icao: str, heat: Mapping[str, Any], weather: Mapping[str, Any]) -> str:
    heating_path = str(heat.get("heating_path") or "")
    warm60 = safe_float(weather.get("warm_rate_60m_c_h") or heat.get("warm_rate_60m_c_h"))
    moisture = str(weather.get("moisture_signal") or "")
    cloud = str(weather.get("cloud_signal") or "")
    if icao in WATER_BRAKE_STRONG or moisture == "humid_heating_suppression":
        if heating_path in {"building", "accelerating"} and warm60 is not None and warm60 >= 2.0:
            return "humid_or_marine_can_still_accelerate"
        return "slow_heating_or_capped"
    if icao in CONTINENTAL_FAST or (warm60 is not None and warm60 >= 2.5):
        return "fast_continental_heating"
    if cloud in {"cloud_suppression", "mixed_cloud_risk"}:
        return "cloud_modulated_heating"
    if icao in CONTINENTAL_MIXED:
        return "mixed_continental_heating"
    return "generic_heating"


def cloud_behavior(icao: str, weather: Mapping[str, Any]) -> str:
    cloud = str(weather.get("cloud_signal") or "")
    if cloud == "cloud_suppression":
        return "current_cloud_cap"
    if cloud == "mixed_cloud_risk":
        return "current_mixed_cloud_risk"
    if icao in LOW_CLOUD_PRONE:
        return "low_cloud_or_ceiling_prone"
    if icao in CONVECTIVE_CLOUD_PRONE:
        return "convective_cloud_prone"
    if cloud == "clear_heating_support":
        return "clear_window_support"
    return "cloud_neutral_or_unknown"


def wind_behavior(icao: str, weather: Mapping[str, Any]) -> str:
    wind = str(weather.get("wind_signal") or "")
    if wind in {"gusty_mixing_risk", "wind_mixing_risk"}:
        return "current_mixing_wind"
    if wind == "calm_heating_support":
        return "calm_can_amplify_heating"
    if icao in SEA_BREEZE_PRONE:
        return "sea_breeze_or_marine_wind_risk"
    if icao in LAKE_OR_BIG_WATER_INFLUENCE:
        return "lake_wind_shift_risk"
    return "wind_neutral_or_unknown"


def bucket_behavior(profile: Mapping[str, Any], probability: Mapping[str, Any], weather: Mapping[str, Any]) -> str:
    surface = str(probability.get("surface_concentration") or "")
    water = str(profile.get("water_proximity") or "")
    moisture = str(profile.get("moisture_profile") or "")
    cloud = str(profile.get("cloud_behavior") or "")
    if surface == "surface_neighbor_blur":
        return "neighbor_blur_needs_weather_separator"
    if moisture == "humid" and cloud in {"current_cloud_cap", "low_cloud_or_ceiling_prone"}:
        return "upper_bucket_requires_clear_dry_breakout"
    if water in {"coastal_or_marine", "lake_or_big_water_influence"}:
        return "next_bucket_needs_water_brake_override"
    if surface == "surface_concentrated":
        return "primary_can_hold_if_temperature_trace_agrees"
    return "bucket_requires_phase_and_weather_confirmation"


def head_bias(profile: Mapping[str, Any]) -> str:
    moisture = str(profile.get("moisture_profile") or "")
    water = str(profile.get("water_proximity") or "")
    thermal = str(profile.get("thermal_style") or "")
    if moisture == "humid" and water in {"coastal_or_marine", "near_water_mixed"}:
        return "be_skeptical_of_upper_bucket_chase_without_clear_dry_breakout"
    if water == "lake_or_big_water_influence":
        return "watch_wind_shift_before_trusting_late_heating_extension"
    if thermal == "fast_continental_heating":
        return "do_not_overweight_single_cloud_cap_against_fast_heating"
    if thermal == "slow_heating_or_capped":
        return "prefer_observed_day_max_until_cloud_or_moisture_breaks"
    return "use_profile_as_context_not_focus"


def profile_reasons(icao: str, profile: Mapping[str, Any], weather: Mapping[str, Any]) -> list[str]:
    reasons = [
        f"base_moisture={profile.get('moisture_profile')}",
        f"water={profile.get('water_proximity')}",
        f"thermal={profile.get('thermal_style')}",
    ]
    for field in ("cloud_signal", "moisture_signal", "wind_signal", "precip_signal"):
        value = weather.get(field)
        if value:
            reasons.append(f"current_{field}={value}")
    if icao in COASTAL_OR_MARINE:
        reasons.append("static_group=coastal_or_marine")
    if icao in CONTINENTAL_FAST:
        reasons.append("static_group=continental_fast")
    if icao in LAKE_OR_BIG_WATER_INFLUENCE:
        reasons.append("static_group=lake_or_big_water")
    return reasons[:8]


def confidence(profile: Mapping[str, Any], weather: Mapping[str, Any]) -> int:
    score = 52
    if profile.get("moisture_profile") not in {"mixed_continental", "mixed_marine"}:
        score += 10
    if profile.get("water_proximity") != "inland":
        score += 8
    if profile.get("thermal_style") != "generic_heating":
        score += 8
    missing = int(safe_float(weather.get("missing_variable_count"), 0.0) or 0)
    score -= min(18, missing * 4)
    return max(0, min(100, score))


def peak_evidence(profile: Mapping[str, Any], static_peak: Any) -> dict[str, Any]:
    sample_count = int(safe_float(profile.get("sample_count"), 0.0) or 0)
    if sample_count >= 5:
        tier = "measured_moderate"
    elif sample_count >= 3:
        tier = "measured_limited"
    elif sample_count >= 1:
        tier = "measured_too_small"
    else:
        tier = "regional_or_static_prior"
    median = profile.get("median_peak_local") if sample_count >= 3 else None
    return {
        "configured_peak_local_hour": static_peak,
        "measured_peak_median_local": median,
        "measured_peak_min_local": profile.get("observed_min_peak_local") if sample_count else None,
        "measured_peak_max_local": profile.get("observed_max_peak_local") if sample_count else None,
        "peak_sample_count": sample_count,
        "peak_timing_variability": profile.get("timing_variability") or "unknown",
        "peak_evidence_tier": tier,
        "peak_for_advisory": median or (f"{int(static_peak):02d}:00" if static_peak is not None else None),
        "peak_advisory_decision_influence": False,
    }


def weather_market_personality(icao: str, peak: Mapping[str, Any]) -> tuple[str, str]:
    variability = str(peak.get("peak_timing_variability") or "unknown")
    if icao in FLIP_PRONE_WEATHER:
        return "weather_reversal_prone", "cloud, convection or water/wind regime can restart or cap heating"
    if icao in CONTINENTAL_FAST or icao in DRY_BASE:
        return "directional_fast_heat", "usually more directional, but fronts/outflow can still reverse the upper tail"
    if variability == "stable" and int(peak.get("peak_sample_count") or 0) >= 3:
        return "quieter_timing", "observed peak timing is comparatively stable; edge depends more on price lag than surprise weather"
    if int(peak.get("peak_sample_count") or 0) < 3:
        return "insufficient_evidence", "too little clean peak history to call the city exciting or quiet"
    return "mixed_opportunity", "neither a stable trend nor a single dominant reversal mechanism is proven"


def build_profile_row(
    icao: str,
    temp: Mapping[str, Any],
    heat: Mapping[str, Any],
    weather: Mapping[str, Any],
    probability: Mapping[str, Any],
    *,
    station_cfg: Mapping[str, Any] | None = None,
    peak_profile: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = station_cfg or {}
    peak = peak_evidence(peak_profile or {}, cfg.get("peak_local"))
    personality, personality_reason = weather_market_personality(icao, peak)
    base = {
        "moisture_profile": base_moisture_profile(icao),
        "water_proximity": water_proximity(icao),
        "thermal_style": thermal_style(icao, heat, weather),
        "cloud_behavior": cloud_behavior(icao, weather),
        "wind_behavior": wind_behavior(icao, weather),
    }
    behavior = bucket_behavior(base, probability, weather)
    bias = head_bias({**base, "bucket_behavior": behavior})
    row = {
        "icao": icao,
        "city": temp.get("city") or weather.get("city") or probability.get("city") or cfg.get("name") or icao,
        "local_date": temp.get("local_date") or weather.get("local_date") or probability.get("local_date"),
        "timezone": cfg.get("tz"),
        **peak,
        "weather_market_personality": personality,
        "weather_market_personality_reason": personality_reason,
        **base,
        "bucket_behavior": behavior,
        "head_bias": bias,
        "profile_confidence": confidence(base, weather),
        "profile_reasons": profile_reasons(icao, base, weather),
        "current_weather_evidence": {
            "weather_trust_verdict": weather.get("weather_trust_verdict"),
            "weather_impact": weather.get("weather_impact"),
            "cloud_signal": weather.get("cloud_signal"),
            "moisture_signal": weather.get("moisture_signal"),
            "wind_signal": weather.get("wind_signal"),
            "precip_signal": weather.get("precip_signal"),
        },
        "read_only": True,
        "model_quality_only": True,
        "market_inputs_used": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
    }
    return row


def build_payload(
    *,
    temperature_core_json: Path = TEMPERATURE_CORE_JSON,
    weather_impact_json: Path = WEATHER_IMPACT_JSON,
    heating_path_json: Path = HEATING_PATH_JSON,
    bucket_probability_json: Path = BUCKET_PROBABILITY_JSON,
    peak_timing_json: Path = PEAK_TIMING_JSON,
    include_registry: bool = False,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    temp_map = by_icao(read_json(temperature_core_json))
    weather_map = by_icao(read_json(weather_impact_json))
    heat_map = by_icao(read_json(heating_path_json))
    probability_map = by_icao(read_json(bucket_probability_json))
    assignments = read_station_assignments().get("STATIONS") if include_registry else {}
    assignments = assignments if isinstance(assignments, Mapping) else {}
    peak_payload = read_json(peak_timing_json)
    peak_profiles = peak_payload.get("stations") if isinstance(peak_payload.get("stations"), Mapping) else {}
    all_icaos = sorted(set(temp_map) | set(weather_map) | set(heat_map) | set(probability_map) | set(assignments))
    out_rows = [
        build_profile_row(
            icao,
            temp_map.get(icao, {}),
            heat_map.get(icao, {}),
            weather_map.get(icao, {}),
            probability_map.get(icao, {}),
            station_cfg=assignments.get(icao, {}),
            peak_profile=peak_profiles.get(icao, {}),
        )
        for icao in all_icaos
    ]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_city_profile_board",
        "read_only": True,
        "model_quality_only": True,
        "market_inputs_used": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
        "summary": {
            "rows": len(out_rows),
            "by_moisture_profile": dict(Counter(str(row.get("moisture_profile")) for row in out_rows)),
            "by_water_proximity": dict(Counter(str(row.get("water_proximity")) for row in out_rows)),
            "by_thermal_style": dict(Counter(str(row.get("thermal_style")) for row in out_rows)),
            "by_head_bias": dict(Counter(str(row.get("head_bias")) for row in out_rows)),
            "low_confidence_icaos": [row["icao"] for row in out_rows if int(row.get("profile_confidence") or 0) < 50],
            "by_weather_market_personality": dict(Counter(str(row.get("weather_market_personality")) for row in out_rows)),
            "by_peak_evidence_tier": dict(Counter(str(row.get("peak_evidence_tier")) for row in out_rows)),
        },
        "rows": out_rows,
        "source_paths": {
            "temperature_core_json": str(temperature_core_json),
            "weather_impact_json": str(weather_impact_json),
            "heating_path_json": str(heating_path_json),
            "bucket_probability_json": str(bucket_probability_json),
            "peak_timing_json": str(peak_timing_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain City Profile Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **city weather personality for model QA only**. No prices, strategy boards, PnL, execution state, or orders.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By moisture: `{summary.get('by_moisture_profile')}`",
        f"- By water: `{summary.get('by_water_proximity')}`",
        f"- By thermal style: `{summary.get('by_thermal_style')}`",
        f"- By market personality: `{summary.get('by_weather_market_personality')}`",
        f"- By peak evidence: `{summary.get('by_peak_evidence_tier')}`",
        "",
        "| ICAO | Peak | Peak proof | Personality | Moisture | Water | Thermal | Bucket behavior | Confidence |",
        "|---|---|---|---|---|---|---|---|---:|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| `{icao}` | {peak} | {peak_proof} | {personality} | {moisture} | {water} | {thermal} | {bucket} | {confidence} |".format(
                icao=row.get("icao"),
                peak=row.get("peak_for_advisory"),
                peak_proof=row.get("peak_evidence_tier"),
                personality=row.get("weather_market_personality"),
                moisture=row.get("moisture_profile"),
                water=row.get("water_proximity"),
                thermal=row.get("thermal_style"),
                cloud=row.get("cloud_behavior"),
                wind=row.get("wind_behavior"),
                bucket=row.get("bucket_behavior"),
                bias=row.get("head_bias"),
                confidence=row.get("profile_confidence"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "icao",
    "city",
    "local_date",
    "timezone",
    "configured_peak_local_hour",
    "measured_peak_median_local",
    "measured_peak_min_local",
    "measured_peak_max_local",
    "peak_sample_count",
    "peak_timing_variability",
    "peak_evidence_tier",
    "peak_for_advisory",
    "weather_market_personality",
    "weather_market_personality_reason",
    "moisture_profile",
    "water_proximity",
    "thermal_style",
    "cloud_behavior",
    "wind_behavior",
    "bucket_behavior",
    "head_bias",
    "profile_confidence",
    "profile_reasons",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            flat = dict(row)
            flat["profile_reasons"] = ";".join(str(item) for item in row.get("profile_reasons") or [])
            writer.writerow(flat)


def run_weather_brain_city_profile_board() -> dict[str, Any]:
    payload = build_payload(include_registry=True)
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_city_profile_board()
    summary = payload["summary"]
    print(
        "weather_brain_city_profile_board "
        f"rows={summary['rows']} moisture={summary['by_moisture_profile']} "
        f"water={summary['by_water_proximity']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
