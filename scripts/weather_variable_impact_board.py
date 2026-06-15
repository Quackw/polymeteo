#!/usr/bin/env python3
"""Weather-variable impact board for the temperature core.

This is the weather-physics layer after the heating path board. It explains
which observed variables support or suppress the current heating path:
dew point spread, wind, cloud/visibility/weather phenomena, pressure/source
quality hints.

Read-only: no live flags, no risk limits, no orders.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
TEMPERATURE_CORE_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
HEATING_PATH_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
DAY_STATE_JSON = data_file("day_state.json")
HOURLY_ARCHIVE_DIR = ANALYSIS_DIR

OUTPUT_JSON = ANALYSIS_DIR / "weather_variable_impact_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_variable_impact_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_variable_impact_board.csv"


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
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def day_city(day_state: Mapping[str, Any], icao: str) -> Mapping[str, Any]:
    value = day_state.get(icao)
    return value if isinstance(value, Mapping) else {}


def parse_raw_metar(raw: str) -> dict[str, Any]:
    text = str(raw or "")
    out: dict[str, Any] = {}
    wind = re.search(r"\b(\d{3}|VRB)(\d{2,3})(?:G(\d{2,3}))?KT\b", text)
    if wind:
        out["wind_dir"] = wind.group(1)
        out["wind_kt"] = safe_float(wind.group(2))
        out["wind_gust_kt"] = safe_float(wind.group(3))
    temp_dew = re.search(r"\b(M?\d{2})/(M?\d{2})\b", text)
    if temp_dew:
        out["temp_c"] = metar_signed(temp_dew.group(1))
        out["dewpoint_c"] = metar_signed(temp_dew.group(2))
    qnh = re.search(r"\bQ(\d{4})\b", text)
    alt = re.search(r"\bA(\d{4})\b", text)
    if qnh:
        out["pressure_hpa"] = safe_float(qnh.group(1))
    elif alt:
        inches = safe_float(alt.group(1))
        if inches is not None:
            out["pressure_hpa"] = round((inches / 100.0) * 33.8639, 1)
    clouds = re.findall(r"\b(FEW|SCT|BKN|OVC|VV)\d{3}\b", text)
    clear_sky = re.findall(r"\b(CAVOK|CLR|SKC|NSC|NCD)\b", text)
    clouds.extend(clear_sky)
    if clouds:
        out["cloud_tokens"] = clouds
    wx = re.findall(r"\b(?:-|\+|VC)?(?:RA|SHRA|TS|TSRA|DZ|SN|FG|BR|HZ)\b", text)
    if wx:
        out["weather_tokens"] = wx
    return out


def metar_signed(token: str) -> float | None:
    if not token:
        return None
    if token.startswith("M"):
        parsed = safe_float(token[1:])
        return -parsed if parsed is not None else None
    return safe_float(token)


def merge_weather(city_state: Mapping[str, Any]) -> dict[str, Any]:
    weather: dict[str, Any] = {}
    metar = city_state.get("last_good_metar")
    if isinstance(metar, Mapping):
        weather.update(metar)
    raw = city_state.get("last_good_metar_raw")
    if raw:
        weather.update({k: v for k, v in parse_raw_metar(str(raw)).items() if v is not None})
        weather["raw_metar"] = raw
    qc = city_state.get("last_source_qc_info")
    if isinstance(qc, Mapping):
        weather["metar_age_min"] = qc.get("metar_age_min")
        weather["source_freshness_score"] = qc.get("freshness_score")
        weather["source_parse_flags"] = qc.get("parse_flags") or qc.get("flags")
        weather["source_quality_grade"] = qc.get("source_quality_grade")
        weather["source_quality_reason"] = qc.get("source_quality_reason")
        weather["source_conflict_flags"] = qc.get("source_conflict_flags")
        weather["stale_flags"] = qc.get("stale_flags")
        weather["observation_trust_score"] = qc.get("observation_trust_score")
    return weather


def archive_weather_for_date(icao: str, local_date: str, archive_dir: Path = HOURLY_ARCHIVE_DIR) -> dict[str, Any]:
    """Return the latest hourly archive weather row for an ICAO/local date."""
    if not icao or not local_date:
        return {}
    path = archive_dir / f"{icao.upper()}_hourly_archive.csv"
    if not path.exists():
        return {}

    best: dict[str, Any] = {}
    best_key = ""
    archive_rows = 0
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                archive_rows += 1
                row_date = str(row.get("timestamp_local") or row.get("timestamp_utc") or "")[:10]
                if row_date != local_date:
                    continue
                key = str(row.get("timestamp_utc") or row.get("timestamp_local") or "")
                if key >= best_key:
                    best_key = key
                    best = dict(row)
    except OSError:
        return {}
    if not best:
        return {
            "weather_source": "hourly_archive_date_gap" if archive_rows else "hourly_archive_empty",
            "archive_date_gap": True,
        }

    weather: dict[str, Any] = {
        "temp_c": safe_float(best.get("temp_c")),
        "dewpoint_c": safe_float(best.get("dewpoint_c")),
        "wind_kt": safe_float(best.get("wind_speed_kt")),
        "wind_dir": best.get("wind_dir_deg"),
        "pressure_hpa": safe_float(best.get("pressure_hpa")),
        "raw_metar": best.get("raw_metar") or "",
        "weather_tokens": [best.get("weather_codes")] if best.get("weather_codes") not in (None, "", "M") else [],
        "archive_timestamp_utc": best.get("timestamp_utc"),
        "weather_source": "hourly_archive",
    }
    cloud = str(best.get("cloud_cover_category") or "").strip().upper()
    if cloud and cloud != "M":
        weather["cloud_tokens"] = [cloud]
    raw = str(best.get("raw_metar") or "")
    if raw:
        parsed = parse_raw_metar(raw)
        weather.update({k: v for k, v in parsed.items() if v is not None})
    return {key: value for key, value in weather.items() if value not in (None, "", [])}


def merge_weather_with_archive(
    *,
    city_state: Mapping[str, Any],
    icao: str,
    local_date: str,
    archive_dir: Path = HOURLY_ARCHIVE_DIR,
) -> dict[str, Any]:
    weather = merge_weather(city_state)
    archive = archive_weather_for_date(icao, local_date, archive_dir=archive_dir)
    if not archive:
        if weather:
            weather.setdefault("weather_source", "day_state")
        return weather
    if archive.get("archive_date_gap") and not weather:
        return archive
    merged = dict(archive)
    merged.update({key: value for key, value in weather.items() if value not in (None, "", [])})
    if weather:
        merged["weather_source"] = "day_state_with_archive_fallback"
    return merged


def cloud_impact(weather: Mapping[str, Any]) -> tuple[str, float, str]:
    cover = safe_float(weather.get("cloud_cover") or weather.get("cloud_cover_pct"))
    tokens = [str(item) for item in weather.get("cloud_tokens") or weather.get("sky") or []]
    category = str(weather.get("cloud_cover_category") or "").strip()
    if category:
        tokens.append(category)
    joined = " ".join(tokens).upper()
    if cover is not None:
        if cover >= 75:
            return "cloud_suppression", -2.0, f"dense cloud cover {cover:.0f}%"
        if cover >= 45:
            return "mixed_cloud_risk", -1.0, f"cloud cover {cover:.0f}% may cap heating"
        if cover <= 20:
            return "clear_heating_support", 1.0, f"low cloud cover {cover:.0f}%"
    if "OVC" in joined or "BKN" in joined:
        return "cloud_suppression", -1.5, f"METAR cloud layer {joined}"
    if "SCT" in joined:
        return "mixed_cloud_risk", -0.5, f"scattered cloud layer {joined}"
    if "FEW" in joined:
        return "clear_heating_support", 0.5, f"few clouds {joined}"
    if any(token in joined for token in ("CAVOK", "CLR", "SKC", "NSC", "NCD")):
        return "clear_heating_support", 1.0, f"clear sky token {joined}"
    return "cloud_unknown", 0.0, "cloud variable missing"


def moisture_impact(temp_c: float | None, weather: Mapping[str, Any]) -> tuple[str, float, str]:
    dew = safe_float(
        weather.get("dew_point_c")
        or weather.get("dewpoint_c_precise")
        or weather.get("dewpoint_c")
        or weather.get("dew_point")
    )
    if temp_c is None or dew is None:
        return "moisture_unknown", 0.0, "dew point missing"
    spread = temp_c - dew
    if spread >= 14:
        return "dry_air_heating_support", 1.25, f"T-Td spread {spread:.1f}C"
    if spread >= 7:
        return "neutral_moisture", 0.25, f"T-Td spread {spread:.1f}C"
    return "humid_heating_suppression", -1.0, f"T-Td spread {spread:.1f}C"


def wind_impact(weather: Mapping[str, Any]) -> tuple[str, float, str]:
    speed = safe_float(weather.get("wind_speed_kt") or weather.get("wind_kt") or weather.get("wind_speed_knots"))
    gust = safe_float(weather.get("wind_gust_kt") or weather.get("wind_gust"))
    direction = str(weather.get("wind_direction") or weather.get("wind_dir") or "")
    if speed is None:
        return "wind_unknown", 0.0, "wind missing"
    if gust is not None and gust >= 25:
        return "gusty_mixing_risk", -0.75, f"gust {gust:.0f}kt can disturb heating path"
    if speed <= 4:
        return "calm_heating_support", 0.5, f"calm wind {speed:.0f}kt"
    if speed >= 18:
        return "wind_mixing_risk", -0.5, f"strong wind {speed:.0f}kt dir={direction or 'unknown'}"
    return "neutral_wind", 0.0, f"wind {speed:.0f}kt dir={direction or 'unknown'}"


def precipitation_impact(weather: Mapping[str, Any]) -> tuple[str, float, str]:
    tokens = " ".join(str(item).upper() for item in weather.get("weather_tokens") or weather.get("phenomena") or [])
    raw = str(weather.get("raw_metar") or "").upper()
    text = f"{tokens} {raw}"
    if "TS" in text:
        return "storm_heating_block", -2.0, "thunderstorm/convective weather present"
    if "RA" in text or "DZ" in text or "SN" in text:
        return "precip_heating_block", -1.5, "precipitation present"
    if "FG" in text or "BR" in text:
        return "visibility_moisture_risk", -0.75, "fog/mist/haze present"
    return "no_precip_signal", 0.25, "no precip token in observed weather"


def overall_impact(parts: list[tuple[str, float, str]]) -> tuple[str, float]:
    score = round(sum(part[1] for part in parts), 3)
    if score >= 1.5:
        return "weather_supports_heating", score
    if score <= -1.5:
        return "weather_suppresses_heating", score
    if any(part[0].endswith("_unknown") for part in parts):
        return "weather_variables_incomplete", score
    return "weather_neutral_or_mixed", score


def trust_verdict(
    heating_path: str,
    impact: str,
    score: float,
    missing_count: int,
    *,
    parts: list[tuple[str, float, str]] | None = None,
    warm_rate_60m_c_h: float | None = None,
    hours_to_peak: float | None = None,
) -> str:
    if missing_count >= 3:
        return "insufficient_weather_variables"
    if heating_path in {"peak_locked", "stalling"}:
        return "late_weather_context_only"
    if impact == "weather_supports_heating" and heating_path in {"building", "accelerating", "preheat"}:
        return "supports_early_heating_path"
    signals = {part[0] for part in parts or []}
    single_cloud_cap = (
        "cloud_suppression" in signals
        and signals.isdisjoint({"humid_heating_suppression", "precip_heating_block", "storm_heating_block"})
    )
    if (
        heating_path in {"building", "accelerating"}
        and single_cloud_cap
        and score >= -1.25
        and (warm_rate_60m_c_h or 0.0) >= 2.0
        and (hours_to_peak is None or hours_to_peak >= 3.0)
    ):
        return "weather_context_watch"
    if impact == "weather_suppresses_heating":
        return "weather_warns_against_bucket_chase"
    if score < 0 and heating_path in {"building", "accelerating"}:
        return "fragile_heating_path_weather_risk"
    return "weather_context_watch"


def build_payload(
    *,
    temperature_core_json: Path = TEMPERATURE_CORE_JSON,
    heating_path_json: Path = HEATING_PATH_JSON,
    day_state_json: Path = DAY_STATE_JSON,
    hourly_archive_dir: Path = HOURLY_ARCHIVE_DIR,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    temp_map = by_icao(read_json(temperature_core_json))
    heat_map = by_icao(read_json(heating_path_json))
    day_state = read_json(day_state_json)
    out_rows: list[dict[str, Any]] = []

    for icao, temp in sorted(temp_map.items()):
        heat = heat_map.get(icao, {})
        local_date = str(temp.get("local_date") or heat.get("local_date") or "")
        weather = merge_weather_with_archive(
            city_state=day_city(day_state, icao),
            icao=icao,
            local_date=local_date,
            archive_dir=hourly_archive_dir,
        )
        temp_c = safe_float(temp.get("current_temp_c") or heat.get("current_temp_c") or weather.get("temp_c"))
        parts = [
            cloud_impact(weather),
            moisture_impact(temp_c, weather),
            wind_impact(weather),
            precipitation_impact(weather),
        ]
        impact, score = overall_impact(parts)
        missing = sum(1 for name, _score, _reason in parts if name.endswith("_unknown"))
        heating_path = str(heat.get("heating_path") or "")
        verdict = trust_verdict(
            heating_path,
            impact,
            score,
            missing,
            parts=parts,
            warm_rate_60m_c_h=safe_float(temp.get("warm_rate_60m_c_h") or heat.get("warm_rate_60m_c_h")),
            hours_to_peak=safe_float(temp.get("hours_to_peak") or heat.get("hours_to_peak")),
        )
        out_rows.append(
            {
                "icao": icao,
                "city": temp.get("city"),
                "local_date": temp.get("local_date"),
                "heating_path": heating_path,
                "early_signal_verdict": heat.get("early_signal_verdict"),
                "weather_impact": impact,
                "weather_impact_score": score,
                "weather_trust_verdict": verdict,
                "missing_variable_count": missing,
                "cloud_signal": parts[0][0],
                "cloud_reason": parts[0][2],
                "moisture_signal": parts[1][0],
                "moisture_reason": parts[1][2],
                "wind_signal": parts[2][0],
                "wind_reason": parts[2][2],
                "precip_signal": parts[3][0],
                "precip_reason": parts[3][2],
                "current_temp_c": temp_c,
                "distance_to_next_bucket": temp.get("distance_to_next_bucket"),
                "hours_to_peak": temp.get("hours_to_peak"),
                "warm_rate_60m_c_h": temp.get("warm_rate_60m_c_h"),
                "raw_metar_present": bool(weather.get("raw_metar")),
                "weather_source": weather.get("weather_source") or "missing",
                "archive_timestamp_utc": weather.get("archive_timestamp_utc"),
                "metar_age_min": weather.get("metar_age_min"),
                "source_freshness_score": weather.get("source_freshness_score"),
                "source_parse_flags": weather.get("source_parse_flags"),
                "source_quality_grade": weather.get("source_quality_grade"),
                "source_quality_reason": weather.get("source_quality_reason"),
                "source_conflict_flags": weather.get("source_conflict_flags"),
                "stale_flags": weather.get("stale_flags"),
                "observation_trust_score": weather.get("observation_trust_score"),
                "money_allowed_by_this_report": False,
            }
        )

    order = {
        "supports_early_heating_path": 0,
        "weather_context_watch": 1,
        "fragile_heating_path_weather_risk": 2,
        "weather_warns_against_bucket_chase": 3,
        "insufficient_weather_variables": 4,
        "late_weather_context_only": 5,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("weather_trust_verdict")), 9), str(row.get("icao"))))
    by_impact = Counter(str(row.get("weather_impact")) for row in out_rows)
    by_trust = Counter(str(row.get("weather_trust_verdict")) for row in out_rows)
    by_cloud = Counter(str(row.get("cloud_signal")) for row in out_rows)
    by_source = Counter(str(row.get("weather_source")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_variable_impact_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_weather_impact": dict(by_impact),
            "by_weather_trust_verdict": dict(by_trust),
            "by_cloud_signal": dict(by_cloud),
            "by_weather_source": dict(by_source),
            "supports_early_heating_path_icaos": [row["icao"] for row in out_rows if row.get("weather_trust_verdict") == "supports_early_heating_path"],
            "weather_warns_icaos": [row["icao"] for row in out_rows if row.get("weather_trust_verdict") == "weather_warns_against_bucket_chase"],
            "insufficient_weather_icaos": [row["icao"] for row in out_rows if row.get("weather_trust_verdict") == "insufficient_weather_variables"],
            "archive_date_gap_icaos": [row["icao"] for row in out_rows if row.get("weather_source") == "hourly_archive_date_gap"],
        },
        "rows": out_rows,
        "source_paths": {
            "temperature_core_json": str(temperature_core_json),
            "heating_path_json": str(heating_path_json),
            "day_state_json": str(day_state_json),
            "hourly_archive_dir": str(hourly_archive_dir),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Variable Impact Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only weather-variable impact audit**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By impact: `{summary.get('by_weather_impact')}`",
        f"- By trust verdict: `{summary.get('by_weather_trust_verdict')}`",
        "",
        "| Trust | Impact | ICAO | City | Path | Score | Cloud | Moisture | Wind | Precip |",
        "|---|---|---:|---|---|---:|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {trust} | {impact} | `{icao}` | {city} | {path} | {score} | {cloud} | {moisture} | {wind} | {precip} |".format(
                trust=row.get("weather_trust_verdict"),
                impact=row.get("weather_impact"),
                icao=row.get("icao"),
                city=row.get("city"),
                path=row.get("heating_path"),
                score=row.get("weather_impact_score"),
                cloud=row.get("cloud_signal"),
                moisture=row.get("moisture_signal"),
                wind=row.get("wind_signal"),
                precip=row.get("precip_signal"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "icao",
    "city",
    "local_date",
    "heating_path",
    "early_signal_verdict",
    "weather_impact",
    "weather_impact_score",
    "weather_trust_verdict",
    "missing_variable_count",
    "cloud_signal",
    "cloud_reason",
    "moisture_signal",
    "moisture_reason",
    "wind_signal",
    "wind_reason",
    "precip_signal",
    "precip_reason",
    "current_temp_c",
    "distance_to_next_bucket",
    "hours_to_peak",
    "warm_rate_60m_c_h",
    "raw_metar_present",
    "weather_source",
    "archive_timestamp_utc",
    "metar_age_min",
    "source_freshness_score",
    "source_parse_flags",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                flat = dict(row)
                if isinstance(flat.get("source_parse_flags"), list):
                    flat["source_parse_flags"] = ";".join(str(item) for item in flat["source_parse_flags"])
                writer.writerow(flat)


def run_weather_variable_impact_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_variable_impact_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
