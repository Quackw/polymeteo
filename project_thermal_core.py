#!/usr/bin/env python3
"""Physics-first thermal core signals for weather-market decisions.

This module is deliberately side-effect free. It reads weather/market feature
logs and returns annotations that can be used by shortlist, shadow learning,
and live gates before any price/liquidity decision is considered.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence
from zoneinfo import ZoneInfo

from core.time_oracle import ICAO_TIMEZONES
from project_paths import BASE_DIR, data_file


DRY_RUN_FEATURE_LOG_JSONL = data_file("dry_run_feature_log.jsonl")
DAY_STATE_JSON = data_file("day_state.json")
SETTLEMENT_SOURCE_AUDIT_JSON = BASE_DIR / "reports" / "analysis" / "polymarket_settlement_source_audit.json"

MAX_LIVE_ACTUAL_TEMP_AGE_MIN = 60.0
DEGRADED_PASSPORT_ICAOS = {"HKO"}
THERMAL_SOURCE_BLOCK_LABELS = {
    "source_conflict_block",
    "insufficient_thermal_trace",
    "actual_temp_stale_for_live",
    "city_passport_degraded_block",
    "settlement_source_mismatch_block",
}


@dataclass(frozen=True)
class TempPoint:
    utc: datetime
    local: datetime
    current_c: float
    day_max_c: Optional[float]
    predicted_max_c: Optional[float]
    model_max_c: Optional[float]


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def parse_utc(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def local_dt(icao: Any, dt: datetime) -> datetime:
    code = str(icao or "").strip().upper()
    try:
        return dt.astimezone(ZoneInfo(ICAO_TIMEZONES.get(code, "UTC")))
    except Exception:
        return dt


def c_to_f(value: Optional[float]) -> Optional[float]:
    return None if value is None else value * 9.0 / 5.0 + 32.0


def nearest_bucket(value: Optional[float]) -> Optional[int]:
    if value is None:
        return None
    return int(math.floor(value + 0.5))


def infer_market_unit(icao: Any, bucket_value: Any = None) -> str:
    code = str(icao or "").strip().upper()
    bucket = safe_float(bucket_value)
    if code.startswith("K"):
        return "F"
    if bucket is not None and bucket >= 45:
        return "F"
    return "C"


def market_bucket_for_c(value_c: Optional[float], unit: str) -> Optional[int]:
    if unit == "F":
        return nearest_bucket(c_to_f(value_c))
    return nearest_bucket(value_c)


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def settlement_source_rows_by_key(
    path: Path = SETTLEMENT_SOURCE_AUDIT_JSON,
) -> dict[tuple[str, str], Mapping[str, Any]]:
    payload = read_json(path, {})
    rows = payload.get("rows") if isinstance(payload, Mapping) else []
    output: dict[tuple[str, str], Mapping[str, Any]] = {}
    if not isinstance(rows, list):
        return output
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        if icao and local_date:
            output[(icao, local_date)] = row
    return output


def settlement_source_row_for(
    icao: Any,
    local_date: Any,
    path: Path = SETTLEMENT_SOURCE_AUDIT_JSON,
) -> Mapping[str, Any]:
    code = str(icao or "").strip().upper()
    day = str(local_date or "").strip()
    if not code or not day:
        return {}
    return settlement_source_rows_by_key(path).get((code, day), {})


def settlement_source_blockers(row: Mapping[str, Any]) -> list[str]:
    status = str(row.get("source_match_status") or "").strip()
    if not status:
        return []
    if status == "match":
        return []
    if status == "mismatch":
        poly_station = str(row.get("polymarket_station_hint") or "").strip() or "unknown"
        cfg_station = str(row.get("configured_station_hint") or "").strip() or "unknown"
        return [f"settlement_source_mismatch:{cfg_station}!={poly_station}"]
    if status == "event_missing":
        return ["settlement_source_event_missing"]
    return [f"settlement_source_not_clean:{status}"]


def attach_settlement_source_context(
    candidate: Mapping[str, Any],
    audit_rows: Mapping[tuple[str, str], Mapping[str, Any]],
) -> Dict[str, Any]:
    output = dict(candidate)
    key = (str(output.get("icao") or "").strip().upper(), str(output.get("local_date") or "").strip())
    row = audit_rows.get(key, {})
    if not row:
        return output
    blockers = settlement_source_blockers(row)
    output.update(
        {
            "settlement_source_audit_status": row.get("source_match_status"),
            "settlement_source_family": row.get("polymarket_resolution_family"),
            "settlement_source_station": row.get("polymarket_station_hint"),
            "settlement_source_configured_station": row.get("configured_station_hint"),
            "settlement_source_hard_override_required": row.get("hard_override_required"),
            "settlement_source_event_url": row.get("event_url"),
        }
    )
    if blockers:
        output["settlement_source_blockers"] = blockers
        output["scanner_live_eligible"] = False
        output["scanner_block_reason"] = "blocked_source_mismatch"
        risk = str(output.get("thermal_core_source_risk") or "")
        suffix = ";".join(blockers)
        output["thermal_core_source_risk"] = f"{risk};{suffix}" if risk else suffix
    return output


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for line in lines:
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def read_jsonl_for_feature_keys(path: Path, wanted_keys: set[tuple[str, str]]) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    if not wanted_keys:
        return read_jsonl(path)
    rows: list[dict[str, Any]] = []
    try:
        handle = path.open("r", encoding="utf-8")
    except OSError:
        return rows
    with handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue
            code = str(payload.get("icao") or "").strip().upper()
            date_value = str(payload.get("target_local_date") or "").strip()
            if (code, date_value) in wanted_keys:
                rows.append(payload)
    return rows


def feature_rows_for(
    *,
    icao: str,
    local_date: str,
    feature_log_jsonl: Path = DRY_RUN_FEATURE_LOG_JSONL,
) -> list[dict[str, Any]]:
    code = str(icao or "").strip().upper()
    if not code or not local_date:
        return []
    return [
        row
        for row in read_jsonl(feature_log_jsonl)
        if str(row.get("icao") or "").strip().upper() == code
        and str(row.get("target_local_date") or "") == local_date
    ]


def unique_temp_points(icao: str, rows: Sequence[Mapping[str, Any]]) -> list[TempPoint]:
    by_minute: dict[str, TempPoint] = {}
    for row in rows:
        dt = parse_utc(row.get("timestamp_utc") or row.get("generated_at_utc"))
        temp = (
            safe_float(row.get("current_temp_c"))
            or safe_float(row.get("actual_temp_c"))
            or safe_float(row.get("current_c"))
        )
        day_max_c = safe_float(row.get("day_max_c"))
        # Some executor-side feature rows carry the settlement-facing daily
        # max but not the instantaneous current temperature. For post-peak
        # upper-NO and confirmed-bucket lag, the monotonic day max is still a
        # valid thermal trace. Fast-warm logic remains conservative because a
        # day-max-only trace cannot create false cooling.
        if temp is None:
            temp = day_max_c
        if dt is None or temp is None:
            continue
        key = dt.replace(second=0, microsecond=0).isoformat()
        point = TempPoint(
            utc=dt,
            local=local_dt(icao, dt),
            current_c=temp,
            day_max_c=day_max_c,
            predicted_max_c=safe_float(row.get("predicted_max_c") or row.get("forecast_max_c")),
            model_max_c=safe_float(row.get("model_max_avg_c")),
        )
        old = by_minute.get(key)
        if old is None or (point.day_max_c or -999.0) >= (old.day_max_c or -999.0):
            by_minute[key] = point
    return sorted(by_minute.values(), key=lambda p: p.utc)


def max_warm_rate(points: Sequence[TempPoint], min_minutes: int, max_minutes: int) -> Optional[float]:
    best: Optional[float] = None
    for index, later in enumerate(points):
        for earlier in points[:index]:
            minutes = (later.utc - earlier.utc).total_seconds() / 60.0
            if minutes < min_minutes or minutes > max_minutes:
                continue
            rate = (later.current_c - earlier.current_c) / (minutes / 60.0)
            if best is None or rate > best:
                best = rate
    return round(best, 3) if best is not None else None


def first_peak_local(points: Sequence[TempPoint], final_max_c: Optional[float]) -> Optional[datetime]:
    if final_max_c is None:
        return None
    for point in points:
        if point.day_max_c is not None and point.day_max_c >= final_max_c - 0.05:
            return point.local
    return None


def post_peak_stall_hours(
    points: Sequence[TempPoint],
    final_max_c: Optional[float],
    peak_local: Optional[datetime],
) -> Optional[float]:
    if final_max_c is None or peak_local is None:
        return None
    after = [
        point
        for point in points
        if point.local >= peak_local and point.day_max_c is not None and point.day_max_c >= final_max_c - 0.05
    ]
    if len(after) < 2:
        return None
    return round((after[-1].utc - after[0].utc).total_seconds() / 3600.0, 3)


def state_peak_local_dt(icao: str, local_date: str, city_state: Mapping[str, Any]) -> Optional[datetime]:
    if not local_date or not isinstance(city_state, Mapping):
        return None
    if str(city_state.get("day_max_time_unknown") or "").lower() in {"1", "true", "yes"}:
        return None
    time_text = str(city_state.get("day_max_time_local") or "").strip()
    if not time_text:
        return None
    try:
        hour_text, minute_text = time_text.split(":", 1)
        hour = int(hour_text)
        minute = int(minute_text[:2])
    except Exception:
        return None
    try:
        tz = ZoneInfo(ICAO_TIMEZONES.get(str(icao or "").strip().upper(), "UTC"))
        return datetime.fromisoformat(local_date).replace(hour=hour, minute=minute, tzinfo=tz)
    except Exception:
        return None


def latest_feature_row(rows: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    def key(row: Mapping[str, Any]) -> str:
        return str(row.get("timestamp_utc") or row.get("generated_at_utc") or "")

    return sorted(rows, key=key)[-1] if rows else {}


def day_state_temperature_point(
    *,
    icao: str,
    local_date: str,
    city_state: Mapping[str, Any],
) -> Optional[TempPoint]:
    """Bridge a fresh observed METAR into the core when feature rows are absent."""
    if str(city_state.get("date") or "") != str(local_date or ""):
        return None
    metar = city_state.get("last_good_metar")
    if not isinstance(metar, Mapping):
        return None
    temp_c = (
        safe_float(metar.get("temp_c_precise"))
        or safe_float(metar.get("temp_c"))
        or safe_float(city_state.get("current_temp_c"))
        or safe_float(city_state.get("current_temp"))
    )
    if temp_c is None:
        return None
    dt = parse_utc(city_state.get("last_good_metar_at") or metar.get("timestamp_utc") or metar.get("generated_at_utc"))
    if dt is None:
        return None
    return TempPoint(
        utc=dt,
        local=local_dt(icao, dt),
        current_c=temp_c,
        day_max_c=safe_float(city_state.get("day_max")) or temp_c,
        predicted_max_c=safe_float(city_state.get("predicted_max_c") or city_state.get("forecast_max_c")),
        model_max_c=safe_float(city_state.get("model_max_avg")),
    )


def current_local_date(icao: str, now: Optional[datetime] = None) -> str:
    anchor = now or datetime.now(timezone.utc)
    return local_dt(icao, anchor).date().isoformat()


def actual_temp_age_min(
    *,
    icao: str,
    local_date: str,
    latest: Mapping[str, Any],
    latest_point: Optional[TempPoint],
    now: Optional[datetime] = None,
) -> Optional[float]:
    for key in (
        "actual_temp_age_min",
        "current_temp_age_min",
        "metar_age_min",
        "source_age_min",
        "age_min",
    ):
        parsed = safe_float(latest.get(key))
        if parsed is not None:
            return round(parsed, 3)
    if latest_point is None:
        return None
    anchor = now or datetime.now(timezone.utc)
    if str(local_date or "") != current_local_date(icao, anchor):
        return None
    age = (anchor - latest_point.utc).total_seconds() / 60.0
    if age < 0:
        return None
    return round(age, 3)


def source_risk_for(icao: str, day_state_json: Path = DAY_STATE_JSON) -> tuple[str, str]:
    state = read_json(day_state_json, {})
    city = state.get(icao) if isinstance(state, Mapping) else {}
    if not isinstance(city, Mapping):
        return "", ""
    source = city.get("last_source_qc_info") if isinstance(city.get("last_source_qc_info"), Mapping) else {}
    weather = city.get("last_good_metar") if isinstance(city.get("last_good_metar"), Mapping) else {}
    flags = []
    status = str(source.get("status") or source.get("verdict") or "")
    quality = str(source.get("quality") or source.get("quality_grade") or source.get("source_quality_grade") or "")
    reason = (
        source.get("reason_codes")
        or source.get("flags")
        or source.get("source_conflict_flags")
        or source.get("stale_flags")
        or []
    )
    if status:
        flags.append(status)
    if quality:
        flags.append(f"Q={quality}")
    if isinstance(reason, list):
        flags.extend(str(item) for item in reason[:6])
    condition_bits = [
        str(weather.get("cloud_cover_category") or ""),
        f"wind {weather.get('wind_speed_kt') or weather.get('wind_kt') or weather.get('wind_speed_knots')}kt"
        if (
            weather.get("wind_speed_kt") is not None
            or weather.get("wind_kt") is not None
            or weather.get("wind_speed_knots") is not None
        )
        else "",
        "rain" if weather.get("phenomena") else "",
    ]
    return "; ".join(item for item in flags if item), ", ".join(item for item in condition_bits if item)


def build_thermal_core_snapshot(
    *,
    icao: str,
    local_date: str,
    feature_log_jsonl: Path = DRY_RUN_FEATURE_LOG_JSONL,
    day_state_json: Path = DAY_STATE_JSON,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    code = str(icao or "").strip().upper()
    rows = feature_rows_for(icao=code, local_date=local_date, feature_log_jsonl=feature_log_jsonl)
    return build_thermal_core_snapshot_from_rows(
        icao=code,
        local_date=local_date,
        rows=rows,
        day_state_json=day_state_json,
        now=now,
    )


def build_thermal_core_snapshot_from_rows(
    *,
    icao: str,
    local_date: str,
    rows: Sequence[Mapping[str, Any]],
    day_state_json: Path = DAY_STATE_JSON,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    code = str(icao or "").strip().upper()
    points = unique_temp_points(code, rows)
    latest = latest_feature_row(rows)
    day_state_payload = read_json(day_state_json, {})
    city_state = day_state_payload.get(code) if isinstance(day_state_payload, Mapping) else {}
    if not isinstance(city_state, Mapping):
        city_state = {}
    trace_source = "feature_log" if points else "none"
    if not points:
        fallback_point = day_state_temperature_point(icao=code, local_date=local_date, city_state=city_state)
        if fallback_point is not None:
            points = [fallback_point]
            trace_source = "day_state_metar"
    latest_point = points[-1] if points else None
    state_day_max_c = (
        safe_float(city_state.get("day_max"))
        if str(city_state.get("date") or "") == str(local_date or "")
        else None
    )
    final_max_c = state_day_max_c
    if final_max_c is None:
        final_max_c = max((p.day_max_c for p in points if p.day_max_c is not None), default=None)
    peak_local = state_peak_local_dt(code, local_date, city_state) or first_peak_local(points, final_max_c)
    warm30 = max_warm_rate(points, 20, 45)
    warm60 = max_warm_rate(points, 45, 75)
    warm120 = max_warm_rate(points, 90, 150)
    stall_h = post_peak_stall_hours(points, final_max_c, peak_local)
    source_risk, condition = source_risk_for(code, day_state_json=day_state_json)
    source_conflict = "source_divergence" in source_risk or "taf_conflict" in source_risk
    source_conflict = source_conflict or "nowcast_conflict" in source_risk and "Q=D" in source_risk
    temp_age_min = actual_temp_age_min(
        icao=code,
        local_date=local_date,
        latest=latest,
        latest_point=latest_point,
        now=now,
    )
    freshness_status = "unknown"
    if temp_age_min is not None:
        freshness_status = "stale_for_live" if temp_age_min > MAX_LIVE_ACTUAL_TEMP_AGE_MIN else "fresh"
    predicted_max_c = safe_float(latest.get("predicted_max_c") or latest.get("forecast_max_c"))
    model_max_c = safe_float(latest.get("model_max_avg_c")) or (latest_point.model_max_c if latest_point else None)
    remaining_gain_c = None
    if predicted_max_c is not None and latest_point is not None:
        remaining_gain_c = round(predicted_max_c - latest_point.current_c, 3)
    elif final_max_c is not None and latest_point is not None:
        remaining_gain_c = round(final_max_c - latest_point.current_c, 3)

    classes: list[str] = []
    day_info = city_state.get("last_day_state_info") if isinstance(city_state.get("last_day_state_info"), Mapping) else {}
    state_name = str(day_info.get("state") or "").upper()
    temp_phase = str(day_info.get("temperature_phase") or "").lower()
    if source_conflict:
        classes.append("source_conflict")
    if freshness_status == "stale_for_live":
        classes.append("actual_temp_stale_for_live")
    degraded_passport = code in DEGRADED_PASSPORT_ICAOS and (
        final_max_c is None or "Q=D" in source_risk or "missing_actual_bucket" in source_risk
    )
    if degraded_passport:
        classes.append("city_passport_degraded")
    if len(points) < 3:
        classes.append("insufficient_thermal_trace")
    if warm60 is not None and warm60 >= 3.0:
        classes.append("fast_warm")
    elif warm60 is not None and warm60 <= 0.6:
        classes.append("slow_warm")
    if peak_local is not None:
        peak_hour = peak_local.hour + peak_local.minute / 60.0
        if peak_hour < 11.0:
            classes.append("early_peak")
        elif peak_hour > 16.5:
            classes.append("late_peak")
    if stall_h is not None and stall_h >= 0.5:
        classes.append("post_peak_stall")
    elif state_name in {"STALLING", "PEAK_LOCKED"} or temp_phase == "past_peak":
        classes.append("post_peak_stall")
    if model_max_c is not None and final_max_c is not None:
        model_error = round(model_max_c - final_max_c, 3)
        if model_error >= 1.5:
            classes.append("model_too_hot")
        elif model_error <= -1.5:
            classes.append("model_too_cold")

    if not classes:
        classes.append("normal_day")
    return {
        "thermal_core_available": bool(points),
        "thermal_core_trace_source": trace_source,
        "thermal_core_points": len(points),
        "thermal_core_first_local": points[0].local.strftime("%H:%M") if points else None,
        "thermal_core_last_local": latest_point.local.strftime("%H:%M") if latest_point else None,
        "thermal_core_current_c": latest_point.current_c if latest_point else None,
        "thermal_core_latest_utc": latest_point.utc.isoformat() if latest_point else None,
        "thermal_core_actual_temp_age_min": temp_age_min,
        "thermal_core_freshness_status": freshness_status,
        "thermal_core_fresh_for_live": freshness_status in {"fresh", "unknown"},
        "thermal_core_city_passport_status": (
            "degraded_actual_bucket_required" if degraded_passport else "normal"
        ),
        "thermal_core_day_max_c": final_max_c,
        "thermal_core_peak_local": peak_local.strftime("%H:%M") if peak_local else None,
        "thermal_core_peak_hour": round(peak_local.hour + peak_local.minute / 60.0, 3) if peak_local else None,
        "thermal_core_warm_rate_30m_c_h": warm30,
        "thermal_core_warm_rate_60m_c_h": warm60,
        "thermal_core_warm_rate_120m_c_h": warm120,
        "thermal_core_post_peak_stall_h": stall_h,
        "thermal_core_predicted_max_c": predicted_max_c,
        "thermal_core_model_max_c": model_max_c,
        "thermal_core_expected_remaining_gain_c": remaining_gain_c,
        "thermal_core_class": "+".join(classes),
        "thermal_core_source_risk": source_risk,
        "thermal_core_weather_condition": condition,
    }


def classify_row_with_thermal_core(row: Mapping[str, Any], snapshot: Mapping[str, Any]) -> Dict[str, Any]:
    side = str(row.get("side") or "").strip().upper()
    unit = infer_market_unit(row.get("icao"), row.get("bucket_c"))
    bucket_value = safe_float(row.get("bucket_c"))
    yes_probability = safe_float(row.get("yes_probability"))
    if yes_probability is None and safe_float(row.get("no_price")) is not None:
        yes_probability = 1.0 - (safe_float(row.get("no_price")) or 0.0)
    if yes_probability is not None and yes_probability > 1.0:
        yes_probability /= 100.0
    day_max_c = safe_float(snapshot.get("thermal_core_day_max_c"))
    actual_market_bucket = market_bucket_for_c(day_max_c, unit)
    current_market_bucket = market_bucket_for_c(safe_float(snapshot.get("thermal_core_current_c")), unit)
    thermal_class = str(snapshot.get("thermal_core_class") or "")

    if "city_passport_degraded" in thermal_class:
        label = "city_passport_degraded_block"
        permission = "live_block"
        reason = "thermal core blocked: degraded city passport / actual bucket missing"
    elif "actual_temp_stale_for_live" in thermal_class:
        label = "actual_temp_stale_for_live"
        permission = "live_block"
        reason = "thermal core blocked: actual temperature is stale for live"
    elif "source_conflict" in thermal_class or "source_divergence" in str(snapshot.get("thermal_core_source_risk") or ""):
        label = "source_conflict_block"
        permission = "live_block"
        reason = "thermal core blocked: source conflict/divergence"
    elif "insufficient_thermal_trace" in thermal_class:
        label = "insufficient_thermal_trace"
        permission = "shadow_only"
        reason = "thermal core blocked: not enough current-temperature points"
    elif actual_market_bucket is None or bucket_value is None:
        label = "thermal_observation"
        permission = "shadow_watch"
        reason = "thermal core has no final bucket yet"
    elif side == "NO" and int(round(bucket_value)) != actual_market_bucket and (yes_probability or 0.0) >= 0.30:
        label = "post_peak_upper_NO" if "post_peak_stall" in thermal_class else "wrong_bucket_NO_watch"
        permission = "supports_live_no" if label == "post_peak_upper_NO" else "shadow_watch"
        reason = f"thermal core favors NO: actual bucket {actual_market_bucket}{unit}, row bucket {bucket_value:g}{unit}"
    elif side == "YES" and int(round(bucket_value)) == actual_market_bucket and (yes_probability or 1.0) <= 0.55:
        label = "confirmed_bucket_lag"
        permission = "shadow_priority"
        reason = f"thermal core confirmed bucket {actual_market_bucket}{unit} while market still cheap"
    elif side == "YES" and current_market_bucket is not None and bucket_value > current_market_bucket and "fast_warm" in thermal_class:
        label = "fast_warm_breakout"
        permission = "shadow_priority"
        reason = "thermal core sees fast warming into next bucket; collect shadow before live"
    else:
        label = "thermal_observation"
        permission = "shadow_watch"
        reason = "thermal core does not create a standalone trade edge"

    return {
        "market_unit": unit,
        "actual_market_bucket": actual_market_bucket,
        "current_market_bucket": current_market_bucket,
        "thermal_core_label": label,
        "thermal_core_trade_permission": permission,
        "thermal_core_reason": reason,
    }


def annotate_row(
    row: Mapping[str, Any],
    *,
    feature_log_jsonl: Path = DRY_RUN_FEATURE_LOG_JSONL,
    day_state_json: Path = DAY_STATE_JSON,
) -> Dict[str, Any]:
    output = dict(row)
    icao = str(output.get("icao") or "").strip().upper()
    local_date = str(output.get("local_date") or "").strip()
    if icao and not local_date:
        state = read_json(day_state_json, {})
        city_state = state.get(icao) if isinstance(state, Mapping) else {}
        if isinstance(city_state, Mapping):
            local_date = str(city_state.get("date") or "").strip()
            if local_date:
                output["thermal_core_local_date"] = local_date
    if not icao or not local_date:
        output.setdefault("thermal_core_available", False)
        output.setdefault("thermal_core_label", "thermal_missing_identity")
        output.setdefault("thermal_core_trade_permission", "shadow_watch")
        output.setdefault("market_unit", infer_market_unit(icao, output.get("bucket_c")))
        return output
    snapshot = build_thermal_core_snapshot(
        icao=icao,
        local_date=local_date,
        feature_log_jsonl=feature_log_jsonl,
        day_state_json=day_state_json,
    )
    output.update(snapshot)
    output.update(classify_row_with_thermal_core(output, snapshot))
    return output


def annotate_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    feature_log_jsonl: Path = DRY_RUN_FEATURE_LOG_JSONL,
    day_state_json: Path = DAY_STATE_JSON,
) -> list[Dict[str, Any]]:
    snapshots: dict[tuple[str, str], Dict[str, Any]] = {}
    day_state = read_json(day_state_json, {})
    wanted_keys: set[tuple[str, str]] = set()
    for row in rows:
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        if icao and not local_date:
            city_state = day_state.get(icao) if isinstance(day_state, Mapping) else {}
            if isinstance(city_state, Mapping):
                local_date = str(city_state.get("date") or "").strip()
        if icao and local_date:
            wanted_keys.add((icao, local_date))
    feature_index: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for feature in read_jsonl_for_feature_keys(feature_log_jsonl, wanted_keys):
        code = str(feature.get("icao") or "").strip().upper()
        date_value = str(feature.get("target_local_date") or "").strip()
        if code and date_value:
            feature_index.setdefault((code, date_value), []).append(feature)
    output: list[Dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        icao = str(item.get("icao") or "").strip().upper()
        local_date = str(item.get("local_date") or "").strip()
        if icao and not local_date:
            city_state = day_state.get(icao) if isinstance(day_state, Mapping) else {}
            if isinstance(city_state, Mapping):
                local_date = str(city_state.get("date") or "").strip()
                if local_date:
                    item["thermal_core_local_date"] = local_date
        if not icao or not local_date:
            item.setdefault("thermal_core_available", False)
            item.setdefault("thermal_core_label", "thermal_missing_identity")
            item.setdefault("thermal_core_trade_permission", "shadow_watch")
            item.setdefault("market_unit", infer_market_unit(icao, item.get("bucket_c")))
            output.append(item)
            continue
        key = (icao, local_date)
        snapshot = snapshots.get(key)
        if snapshot is None:
            snapshot = build_thermal_core_snapshot_from_rows(
                icao=icao,
                local_date=local_date,
                rows=feature_index.get(key, []),
                day_state_json=day_state_json,
            )
            snapshots[key] = snapshot
        item.update(snapshot)
        item.update(classify_row_with_thermal_core(item, snapshot))
        output.append(item)
    return output


def thermal_core_live_blockers(order: Mapping[str, Any]) -> list[str]:
    label = str(order.get("thermal_core_label") or "").strip()
    permission = str(order.get("thermal_core_trade_permission") or "").strip()
    side = str(order.get("side") or "").strip().upper()
    blockers: list[str] = []
    if (
        str(order.get("source") or "").strip() == "thermal_core_candidate_generator"
        and str(order.get("scanner_live_eligible") or "").strip().lower() not in {"1", "true", "yes", "on"}
    ):
        blockers.append("thermal_core:shadow_until_quote_and_closeout_review")
    if label in THERMAL_SOURCE_BLOCK_LABELS or permission == "live_block":
        blockers.append(f"thermal_core:{label or permission}")
    temp_age = safe_float(order.get("thermal_core_actual_temp_age_min"))
    if temp_age is not None and temp_age > MAX_LIVE_ACTUAL_TEMP_AGE_MIN:
        blockers.append(
            f"thermal_core:actual_temp_stale_for_live:{temp_age:.1f}m>{MAX_LIVE_ACTUAL_TEMP_AGE_MIN:.1f}m"
        )
    if str(order.get("thermal_core_city_passport_status") or "") == "degraded_actual_bucket_required":
        blockers.append("thermal_core:city_passport_degraded_actual_bucket_required")
    if side == "YES" and label in {"confirmed_bucket_lag", "fast_warm_breakout"}:
        blockers.append(f"thermal_core:{label}_shadow_only")
    if side == "NO" and label and label not in {"post_peak_upper_NO", "wrong_bucket_NO_watch", "thermal_observation"}:
        blockers.append(f"thermal_core:no_not_supported_by_{label}")
    if str(order.get("market_unit") or "").upper() == "F" and order.get("actual_market_bucket") is None:
        blockers.append("thermal_core:missing_actual_f_bucket")
    return blockers


__all__ = [
    "DAY_STATE_JSON",
    "DRY_RUN_FEATURE_LOG_JSONL",
    "DEGRADED_PASSPORT_ICAOS",
    "MAX_LIVE_ACTUAL_TEMP_AGE_MIN",
    "annotate_row",
    "annotate_rows",
    "build_thermal_core_snapshot",
    "build_thermal_core_snapshot_from_rows",
    "classify_row_with_thermal_core",
    "infer_market_unit",
    "market_bucket_for_c",
    "thermal_core_live_blockers",
]
