#!/usr/bin/env python3
from __future__ import annotations

"""Capture Hong Kong Observatory live and settlement temperature separately.

HKO Regional Weather is the provisional intraday truth for the Hong Kong
market.  HKO Daily Extract / Absolute Daily Max is the final settlement truth.
VHHH is retained as nearby aviation context and can never set HKO temperature.
"""

import argparse
import hashlib
import html
import json
import math
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.hko_official_history import (
    DAILY_EXTRACT_URL,
    HKO_FINAL_SOURCE_CONTRACT_VERSION,
    MONTHLY_METEOROLOGICAL_REPORT_URL,
    parse_daily_extract,
    parse_monthly_meteorological_report,
)


OUT = ROOT / "outputs"
REGIONAL_URL = "https://www.weather.gov.hk/textonly/v2/forecast/text_readings_v2_e.htm"
HOURLY_RAINFALL_URL = "https://data.weather.gov.hk/weatherAPI/opendata/hourlyRainfall.php?lang=en"
CURRENT_WEATHER_URL = "https://data.weather.gov.hk/weatherAPI/opendata/weather.php?dataType=rhrread&lang=en"
VHHH_METAR_URL = "https://aviationweather.gov/api/data/metar?ids=VHHH&format=json"
HKO_TZ = ZoneInfo("Asia/Hong_Kong")
SCHEMA_VERSION = "hko_official_temperature_v5"
COLLECTOR_VERSION = "hko_source_roles_v5"
VHHH_RUNNING_MAX_CONTRACT_VERSION = "vhhh_metar_only_running_max_v1"
ROLLOVER_GUARD_MINUTES = 30


def collector_sha256(path: Path | None = None) -> str:
    return hashlib.sha256((path or Path(__file__).resolve()).read_bytes()).hexdigest()


def fetch_text(url: str, *, timeout: float = 15.0) -> str:
    request = urllib.request.Request(
        url, headers={"User-Agent": "PolymeteoHKOCollector/2.0"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def fetch_json(url: str, *, timeout: float = 15.0) -> Any:
    return json.loads(fetch_text(url, timeout=timeout))


def number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def parse_regional_weather(raw_html: str) -> dict[str, Any]:
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw_html)).replace("\r", "")
    timestamp_match = re.search(
        r"Latest readings recorded at\s+(\d{1,2}:\d{2})\s+Hong Kong Time\s+"
        r"(\d{1,2}\s+[A-Za-z]+\s+\d{4})",
        text,
    )
    row_match = re.search(
        r"HK Observatory\s+(-?\d+(?:\.\d+)?)\s+(\d+|N/A)\s+"
        r"(-?\d+(?:\.\d+)?)\s*/\s*(-?\d+(?:\.\d+)?)",
        text,
    )
    if not timestamp_match or not row_match:
        raise ValueError("HKO regional weather row or timestamp not found")
    airport_match = re.search(
        r"Chek Lap Kok\s+(-?\d+(?:\.\d+)?)\s+(\d+|N/A)\s+"
        r"(-?\d+(?:\.\d+)?)\s*/\s*(-?\d+(?:\.\d+)?)",
        text,
    )
    observed_local = datetime.strptime(
        f"{timestamp_match.group(1)} {timestamp_match.group(2)}",
        "%H:%M %d %B %Y",
    ).replace(tzinfo=HKO_TZ)
    return {
        "date": observed_local.date().isoformat(),
        "observed_at_local": observed_local.isoformat(),
        "observed_at_utc": observed_local.astimezone(timezone.utc).isoformat(),
        "current_temp_c": float(row_match.group(1)),
        "relative_humidity_pct": (
            float(row_match.group(2)) if row_match.group(2) != "N/A" else None
        ),
        "daily_max_c": float(row_match.group(3)),
        "daily_min_c": float(row_match.group(4)),
        "hka_current_temp_c": (
            float(airport_match.group(1)) if airport_match else None
        ),
        "hka_daily_max_c": (
            float(airport_match.group(3)) if airport_match else None
        ),
        "hka_daily_min_c": (
            float(airport_match.group(4)) if airport_match else None
        ),
    }


def parse_hourly_rainfall(payload: Any) -> dict[str, Any]:
    if isinstance(payload, dict) and payload.get("_fetch_error"):
        return {"status": "unavailable", "error": payload["_fetch_error"]}
    rows = payload.get("hourlyRainfall") if isinstance(payload, dict) else []
    row = next(
        (
            item
            for item in rows or []
            if isinstance(item, dict)
            and (
                str(item.get("automaticWeatherStationID") or "") == "RF023"
                or str(item.get("automaticWeatherStation") or "")
                == "Hong Kong Observatory"
            )
        ),
        None,
    )
    if not isinstance(row, dict):
        return {"status": "unavailable", "error": "HKO rainfall row absent"}
    observed = datetime.fromisoformat(str(payload.get("obsTime") or ""))
    rainfall = number(row.get("value"))
    return {
        "status": "available" if rainfall is not None else "unavailable",
        "observed_at_utc": observed.astimezone(timezone.utc).isoformat(),
        "rainfall_last_hour_mm": rainfall,
        "source": "Hong Kong Observatory automatic weather station",
        "source_url": HOURLY_RAINFALL_URL,
        "provisional": True,
    }


def parse_current_weather(payload: Any) -> dict[str, Any]:
    if isinstance(payload, dict) and payload.get("_fetch_error"):
        return {"status": "unavailable", "error": payload["_fetch_error"]}
    if not isinstance(payload, dict):
        return {"status": "unavailable", "error": "invalid current weather"}
    try:
        observed = datetime.fromisoformat(str(payload.get("updateTime") or ""))
    except ValueError:
        return {"status": "unavailable", "error": "current weather time absent"}
    warnings = [str(value) for value in payload.get("warningMessage") or [] if str(value)]
    return {
        "status": "available",
        "observed_at_utc": observed.astimezone(timezone.utc).isoformat(),
        "weather_icon_codes": [
            int(value) for value in payload.get("icon") or [] if str(value).isdigit()
        ],
        "thunderstorm_warning": any("thunderstorm" in value.lower() for value in warnings),
        "warning_messages": warnings,
        "source": "Hong Kong Observatory current weather report",
        "source_url": CURRENT_WEATHER_URL,
    }


def parse_vhhh_metar(payload: Any) -> dict[str, Any]:
    unavailable = {
        "station": "VHHH",
        "role": "nearby_aviation_reference",
        "decision_influence": False,
        "cannot_set_hko_maximum": True,
    }
    if isinstance(payload, dict) and payload.get("_fetch_error"):
        return {**unavailable, "status": "unavailable", "error": payload["_fetch_error"]}
    row = payload[0] if isinstance(payload, list) and payload else None
    if not isinstance(row, dict) or str(row.get("icaoId") or "").upper() != "VHHH":
        return {**unavailable, "status": "unavailable", "error": "VHHH METAR absent"}
    try:
        observed = datetime.fromisoformat(
            str(row.get("reportTime") or "").replace("Z", "+00:00")
        )
    except ValueError:
        observed = None
    return {
        **unavailable,
        "status": "available",
        "observed_at_utc": (
            observed.astimezone(timezone.utc).isoformat() if observed else None
        ),
        "temp_c": number(row.get("temp")),
        "dew_point_c": number(row.get("dewp")),
        "wind_direction_deg": number(row.get("wdir")),
        "wind_speed_kt": number(row.get("wspd")),
        "visibility": str(row.get("visib") or ""),
        "pressure_hpa": number(row.get("altim")),
        "phenomena": str(row.get("wxString") or ""),
        "cloud_cover": str(row.get("cover") or ""),
        "raw_metar": str(row.get("rawOb") or ""),
        "source": "NOAA Aviation Weather global METAR",
        "source_url": VHHH_METAR_URL,
    }


def same_date_previous(previous: Any, target_date: date) -> dict[str, Any]:
    if isinstance(previous, dict) and str(previous.get("date") or "") == target_date.isoformat():
        return previous
    return {}


def vhhh_observation_day(aviation: dict[str, Any]) -> tuple[str | None, str | None]:
    """Return the VHHH observation instant in Hong Kong local time.

    The HKO regional page and VHHH METAR are independent sources.  In
    particular, the regional page timestamp cannot be used to make an old
    METAR look like a current station-day observation.
    """

    try:
        observed_utc = datetime.fromisoformat(
            str(aviation.get("observed_at_utc") or "").replace("Z", "+00:00")
        )
    except ValueError:
        return None, None
    if observed_utc.tzinfo is None:
        observed_utc = observed_utc.replace(tzinfo=timezone.utc)
    observed_local = observed_utc.astimezone(HKO_TZ)
    return observed_local.date().isoformat(), observed_local.isoformat()


def vhhh_previous_contract_state(
    previous: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Isolate legacy mixed HKA/VHHH state without deleting its evidence."""

    previous_contract = str(
        previous.get("vhhh_running_max_contract_version") or ""
    )
    retained = previous.get("vhhh_legacy_contamination_evidence")
    retained_evidence = dict(retained) if isinstance(retained, dict) else None
    if previous_contract == VHHH_RUNNING_MAX_CONTRACT_VERSION:
        return previous, retained_evidence

    legacy_fields = {
        key: previous.get(key)
        for key in (
            "vhhh_running_daily_max_c",
            "vhhh_observation_derived_daily_max_c",
            "vhhh_reported_running_daily_max_c",
            "vhhh_source_day_epoch_status",
            "vhhh_source_day_epoch_confirmed",
        )
        if previous.get(key) is not None
    }
    if legacy_fields:
        retained_evidence = {
            "status": "retained_not_inherited",
            "reason": "legacy_vhhh_state_may_mix_hka_regional_and_vhhh_metar",
            "previous_contract_version": previous_contract or None,
            "previous_values": legacy_fields,
            "decision_influence": False,
        }
    return {}, retained_evidence


def minutes_after_local_midnight(observed_at_local: Any) -> int | None:
    try:
        observed = datetime.fromisoformat(str(observed_at_local or ""))
    except ValueError:
        return None
    return observed.hour * 60 + observed.minute


def resolve_rollover_running_max(
    *,
    prefix: str,
    reported_max: float | None,
    current_values: list[float | None],
    previous: dict[str, Any],
    observed_at_local: Any,
) -> dict[str, Any]:
    """Keep a local-day maximum monotonic without carrying a stale midnight value.

    HKO can briefly label a new local date while the "maximum since midnight"
    cell still contains the previous day.  The raw value is always retained,
    but a value first seen during the rollover guard becomes decision-safe only
    after it changes or a same-day observation reaches it.
    """

    running_key = f"{prefix}_running_daily_max_c"
    derived_key = f"{prefix}_observation_derived_daily_max_c"
    status_key = f"{prefix}_source_day_epoch_status"
    baseline_key = f"{prefix}_rollover_baseline_reported_max_c"
    observed_values = [value for value in current_values if value is not None]
    previous_derived = number(previous.get(derived_key))
    previous_running = number(previous.get(running_key))
    previous_status = str(previous.get(status_key) or "")
    baseline = number(previous.get(baseline_key))
    minute = minutes_after_local_midnight(observed_at_local)
    inside_guard = minute is not None and minute <= ROLLOVER_GUARD_MINUTES
    versioned_previous = bool(previous_status) or derived_key in previous

    if previous and not versioned_previous and not inside_guard:
        previous_derived = max(
            value for value in (previous_derived, previous_running) if value is not None
        ) if any(value is not None for value in (previous_derived, previous_running)) else None
        previous_status = "legacy_same_date_state_confirmed_outside_rollover_guard"

    derived = max(
        value for value in (previous_derived, *observed_values) if value is not None
    ) if any(value is not None for value in (previous_derived, *observed_values)) else None

    confirmed = previous_status in {
        "confirmed_after_reported_max_changed",
        "confirmed_by_same_day_observation",
        "confirmed_outside_rollover_guard",
        "legacy_same_date_state_confirmed_outside_rollover_guard",
    }
    status = previous_status or "reported_max_missing_observation_derived"

    if reported_max is not None:
        if confirmed:
            derived = max(value for value in (derived, reported_max) if value is not None)
        elif not previous and not inside_guard:
            confirmed = True
            status = "confirmed_outside_rollover_guard"
            derived = max(value for value in (derived, reported_max) if value is not None)
        elif previous and not versioned_previous and not inside_guard:
            confirmed = True
            status = "legacy_same_date_state_confirmed_outside_rollover_guard"
            derived = max(value for value in (derived, reported_max) if value is not None)
        else:
            if baseline is None:
                baseline = reported_max
            reached_by_observation = any(value >= baseline for value in observed_values)
            if not math.isclose(reported_max, baseline, abs_tol=1e-9):
                confirmed = True
                status = "confirmed_after_reported_max_changed"
                derived = max(value for value in (derived, reported_max) if value is not None)
            elif reached_by_observation:
                confirmed = True
                status = "confirmed_by_same_day_observation"
                derived = max(value for value in (derived, reported_max) if value is not None)
            else:
                status = "rollover_unconfirmed_raw_retained"

    return {
        "running_daily_max_c": derived,
        "observation_derived_daily_max_c": derived,
        "reported_running_daily_max_c": reported_max,
        "rollover_baseline_reported_max_c": baseline,
        "source_day_epoch_status": status,
        "source_day_epoch_confirmed": confirmed,
    }


def build_snapshot(
    target_date: date,
    *,
    regional_html: str | None,
    daily_extract_json: str | None,
    final_source_status: str,
    monthly_report_html: str | None = None,
    source_errors: dict[str, str] | None = None,
    hourly_rainfall_json: Any | None = None,
    current_weather_json: Any | None = None,
    vhhh_metar_json: Any | None = None,
    previous_snapshot: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    generated = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)
    previous = same_date_previous(previous_snapshot, target_date)
    errors = dict(source_errors or {})
    regional: dict[str, Any] = {}
    if regional_html:
        try:
            regional = parse_regional_weather(regional_html)
        except (TypeError, ValueError) as exc:
            errors["hko_live"] = f"{type(exc).__name__}: {exc}"
    same_live_date = regional.get("date") == target_date.isoformat()
    observed_at = (
        datetime.fromisoformat(str(regional["observed_at_utc"]))
        if same_live_date and regional.get("observed_at_utc")
        else None
    )
    age_minutes = (
        round((generated - observed_at).total_seconds() / 60.0, 1)
        if observed_at
        else None
    )
    live_current = number(regional.get("current_temp_c")) if same_live_date else None
    live_max = number(regional.get("daily_max_c")) if same_live_date else None
    hko_epoch = resolve_rollover_running_max(
        prefix="hko",
        reported_max=live_max,
        current_values=[live_current],
        previous=previous,
        observed_at_local=regional.get("observed_at_local") if same_live_date else None,
    )
    hko_running_max = number(hko_epoch.get("running_daily_max_c"))

    final_max = None
    final_source_url = DAILY_EXTRACT_URL.format(
        year=target_date.year, month=target_date.month
    )
    final_source_family = "hko_daily_extract_absolute_daily_max"
    final_source_detail: dict[str, Any] = {}
    final_source_payload_sha256 = (
        hashlib.sha256(daily_extract_json.encode("utf-8")).hexdigest()
        if daily_extract_json is not None
        else None
    )
    if daily_extract_json:
        try:
            final_max = parse_daily_extract(daily_extract_json, target_date)
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            errors["hko_final"] = f"{type(exc).__name__}: {exc}"
            final_source_status = "final_fetch_error"
    if final_max is not None:
        final_source_status = "final_published"
    elif monthly_report_html:
        try:
            report = parse_monthly_meteorological_report(
                monthly_report_html, target_date
            )
        except (TypeError, ValueError) as exc:
            errors["hko_monthly_final"] = f"{type(exc).__name__}: {exc}"
            report = None
        if report is not None:
            final_max = number(report.get("maximum_temp_c"))
            final_source_status = "final_published_from_monthly_report_fallback"
            final_source_url = MONTHLY_METEOROLOGICAL_REPORT_URL.format(
                year=target_date.year, month=target_date.month
            )
            final_source_family = "hko_monthly_meteorological_report"
            final_source_detail = report
            final_source_payload_sha256 = hashlib.sha256(
                monthly_report_html.encode("utf-8")
            ).hexdigest()

    if live_current is not None and age_minutes is not None and -5 <= age_minutes <= 35:
        live_source_status = "live_provisional_available"
    elif live_current is not None:
        live_source_status = "live_provisional_stale"
    else:
        live_source_status = "live_source_missing"
    selected_max = final_max if final_max is not None else hko_running_max
    if final_max is not None:
        settlement_status = "verified_final"
    elif live_source_status == "live_provisional_available" and selected_max is not None:
        settlement_status = "verified_live_provisional"
    elif selected_max is not None:
        settlement_status = "stale_live_provisional"
    else:
        settlement_status = "unavailable"

    aviation = parse_vhhh_metar(vhhh_metar_json) if vhhh_metar_json is not None else {
        "station": "VHHH",
        "role": "nearby_aviation_reference",
        "decision_influence": False,
        "cannot_set_hko_maximum": True,
        "status": "unavailable",
    }
    vhhh_current = number(aviation.get("temp_c"))
    vhhh_local_date, vhhh_observed_at_local = vhhh_observation_day(aviation)
    vhhh_date_aligned = bool(vhhh_local_date == target_date.isoformat())
    aviation = {
        **aviation,
        "observation_local_date": vhhh_local_date,
        "date_aligned": vhhh_date_aligned,
    }
    hka_regional_current = (
        number(regional.get("hka_current_temp_c")) if same_live_date else None
    )
    hka_regional_max = (
        number(regional.get("hka_daily_max_c")) if same_live_date else None
    )
    vhhh_previous, vhhh_legacy_contamination = vhhh_previous_contract_state(
        previous
    )
    vhhh_epoch = resolve_rollover_running_max(
        prefix="vhhh",
        # VHHH is the aviation observation stream.  Keep the HKO Regional
        # Weather values for Chek Lap Kok (HKA) in their dedicated fields
        # below; merging them here would make a non-METAR value look like a
        # VHHH observation and blur the source boundary in replay evidence.
        reported_max=None,
        current_values=[vhhh_current] if vhhh_date_aligned else [],
        previous=vhhh_previous,
        observed_at_local=vhhh_observed_at_local,
    )
    vhhh_running_max = number(vhhh_epoch.get("running_daily_max_c"))
    current_delta = (
        round(live_current - vhhh_current, 3)
        if live_current is not None and vhhh_current is not None and vhhh_date_aligned
        else None
    )
    max_delta = (
        round(hko_running_max - vhhh_running_max, 3)
        if hko_running_max is not None and vhhh_running_max is not None
        else None
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "collector_version": COLLECTOR_VERSION,
        "collector_sha256": collector_sha256(),
        "generated_at_utc": generated.isoformat(),
        "station": "HKO",
        "market_station": "HKO",
        "actual_observation_station": "HKO",
        "physical_pass_station": "HKO",
        "settlement_station": "HKO",
        "nearby_aviation_reference": "VHHH",
        "date": target_date.isoformat(),
        "settlement_source_status": settlement_status,
        "live_source_status": live_source_status,
        "final_source_status": final_source_status,
        "settlement_source": (
            "Hong Kong Observatory Daily Extract / Absolute Daily Max; "
            "official monthly meteorological report fallback"
        ),
        "live_source": "Hong Kong Observatory Regional Weather",
        "live_source_url": REGIONAL_URL,
        "final_source_url": final_source_url,
        "final_source_family": final_source_family,
        "final_source_contract_version": HKO_FINAL_SOURCE_CONTRACT_VERSION,
        "final_source_payload_sha256": final_source_payload_sha256,
        "final_source_detail": final_source_detail,
        "observed_at_local": regional.get("observed_at_local") if same_live_date else None,
        "observed_at_utc": regional.get("observed_at_utc") if same_live_date else None,
        "age_minutes": age_minutes,
        "hko_current_temp_c": live_current,
        "hko_running_daily_max_c": hko_running_max,
        "hko_reported_running_daily_max_c": hko_epoch.get(
            "reported_running_daily_max_c"
        ),
        "hko_observation_derived_daily_max_c": hko_epoch.get(
            "observation_derived_daily_max_c"
        ),
        "hko_rollover_baseline_reported_max_c": hko_epoch.get(
            "rollover_baseline_reported_max_c"
        ),
        "hko_source_day_epoch_status": hko_epoch.get("source_day_epoch_status"),
        "hko_source_day_epoch_confirmed": hko_epoch.get(
            "source_day_epoch_confirmed"
        ),
        "hko_final_daily_max_c": final_max,
        "current_temp_c": live_current,
        "relative_humidity_pct": regional.get("relative_humidity_pct") if same_live_date else None,
        "daily_min_c": number(regional.get("daily_min_c")) if same_live_date else None,
        "daily_max_c": selected_max,
        "provisional_daily_max_c": hko_running_max,
        "final_daily_max_c": final_max,
        "market_bucket": math.floor(selected_max) if selected_max is not None else None,
        "bucket_rule": "one_decimal_floor",
        "final_published": final_max is not None,
        "vhhh_current_temp_c": vhhh_current,
        "vhhh_observed_at_utc": aviation.get("observed_at_utc"),
        "vhhh_observed_at_local": vhhh_observed_at_local,
        "vhhh_observation_local_date": vhhh_local_date,
        "vhhh_date_aligned": vhhh_date_aligned,
        "vhhh_running_max_contract_version": VHHH_RUNNING_MAX_CONTRACT_VERSION,
        "vhhh_legacy_contamination_evidence": vhhh_legacy_contamination,
        "vhhh_running_daily_max_c": vhhh_running_max,
        "vhhh_reported_running_daily_max_c": vhhh_epoch.get(
            "reported_running_daily_max_c"
        ),
        "vhhh_observation_derived_daily_max_c": vhhh_epoch.get(
            "observation_derived_daily_max_c"
        ),
        "vhhh_rollover_baseline_reported_max_c": vhhh_epoch.get(
            "rollover_baseline_reported_max_c"
        ),
        "vhhh_source_day_epoch_status": vhhh_epoch.get(
            "source_day_epoch_status"
        ),
        "vhhh_source_day_epoch_confirmed": vhhh_epoch.get(
            "source_day_epoch_confirmed"
        ),
        "hka_regional_current_temp_c": hka_regional_current,
        "hka_regional_daily_max_c": hka_regional_max,
        "hko_vhhh_delta_c": current_delta,
        "hko_vhhh_running_max_delta_c": max_delta,
        "official_rainfall": parse_hourly_rainfall(hourly_rainfall_json) if hourly_rainfall_json is not None else {},
        "official_current_weather": parse_current_weather(current_weather_json) if current_weather_json is not None else {},
        "aviation_context": aviation,
        "source_errors": errors,
        "source_roles": {
            "HKO": "live_temperature_and_final_settlement",
            "VHHH": "nearby_aviation_reference_no_decision_influence",
        },
        "safety": {
            "paper_only": True,
            "live_enabled": False,
            "orders_sent": False,
            "telegram_sent": False,
            "risk_changed": False,
        },
    }


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    return payload if isinstance(payload, dict) else {}


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def append_archive(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")


def collect_snapshot(
    target_date: date,
    *,
    previous_snapshot: dict[str, Any] | None = None,
    text_fetcher: Callable[..., str] = fetch_text,
    json_fetcher: Callable[..., Any] = fetch_json,
    now: datetime | None = None,
    response_archive: Path | None = None,
) -> dict[str, Any]:
    archive_errors = []
    if response_archive is not None:
        from core.source_response_archive_v1 import retain
        original_fetcher = text_fetcher
        def archived_fetcher(url):
            body = original_fetcher(url)
            family = "HKO_DAILY_EXTRACT" if "/dailyExtract/" in url else "HKO_OTHER_TEXT"
            try:
                retain(response_archive, body.encode("utf-8"), source=family,
                       station="HKO", day=target_date.isoformat(),
                       representation="decoded_text_utf8_not_wire_bytes")
            except (OSError, ValueError) as exc:
                archive_errors.append(type(exc).__name__)
            return body
        text_fetcher = archived_fetcher
    errors: dict[str, str] = {}
    try:
        regional_html = text_fetcher(REGIONAL_URL)
    except Exception as exc:
        regional_html = None
        errors["hko_live"] = f"{type(exc).__name__}: {exc}"
    try:
        daily_extract_json = text_fetcher(
            DAILY_EXTRACT_URL.format(year=target_date.year, month=target_date.month)
        )
        final_status = "final_not_published"
    except urllib.error.HTTPError as exc:
        daily_extract_json = None
        final_status = "final_not_published" if exc.code == 404 else "final_fetch_error"
        if exc.code != 404:
            errors["hko_final"] = f"HTTPError: {exc}"
    except Exception as exc:
        daily_extract_json = None
        final_status = "final_fetch_error"
        errors["hko_final"] = f"{type(exc).__name__}: {exc}"

    monthly_report_html = None
    try:
        daily_final_available = (
            daily_extract_json is not None
            and parse_daily_extract(daily_extract_json, target_date) is not None
        )
    except (json.JSONDecodeError, TypeError, ValueError):
        daily_final_available = False
    if not daily_final_available:
        try:
            monthly_report_html = text_fetcher(
                MONTHLY_METEOROLOGICAL_REPORT_URL.format(
                    year=target_date.year, month=target_date.month
                )
            )
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                errors["hko_monthly_final"] = f"HTTPError: {exc}"
        except Exception as exc:
            errors["hko_monthly_final"] = f"{type(exc).__name__}: {exc}"

    optional: dict[str, Any] = {}
    for name, url in (
        ("hourly_rainfall_json", HOURLY_RAINFALL_URL),
        ("current_weather_json", CURRENT_WEATHER_URL),
        ("vhhh_metar_json", VHHH_METAR_URL),
    ):
        try:
            optional[name] = json_fetcher(url)
        except Exception as exc:
            optional[name] = {"_fetch_error": f"{type(exc).__name__}: {exc}"}
    if archive_errors:
        errors["response_archive"] = ",".join(archive_errors)
    return build_snapshot(
        target_date,
        regional_html=regional_html,
        daily_extract_json=daily_extract_json,
        monthly_report_html=monthly_report_html,
        final_source_status=final_status,
        source_errors=errors,
        previous_snapshot=previous_snapshot,
        now=now,
        **optional,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture official HKO live and final temperature.")
    parser.add_argument("--date", default=datetime.now(HKO_TZ).date().isoformat())
    parser.add_argument("--output", type=Path, default=OUT / "hko_official_temperature_latest.json")
    parser.add_argument("--archive-dir", type=Path, default=OUT / "hko_official_temperature_archive")
    parser.add_argument("--response-archive", type=Path)
    args = parser.parse_args()
    target_date = date.fromisoformat(args.date)
    snapshot = collect_snapshot(target_date, previous_snapshot=read_json(args.output), response_archive=args.response_archive)
    atomic_json(args.output, snapshot)
    append_archive(args.archive_dir / f"snapshots_{target_date.isoformat()}.jsonl", snapshot)
    print(json.dumps(snapshot, ensure_ascii=False, sort_keys=True))
    return 0 if snapshot["settlement_source_status"] != "unavailable" else 2


if __name__ == "__main__":
    raise SystemExit(main())
