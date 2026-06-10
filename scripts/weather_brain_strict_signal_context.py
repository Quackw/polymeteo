"""Context helpers for strict paper signal diagnostics.

Pure helpers only: no file IO, no Telegram sends, no live/risk/order side
effects, and no gate relaxation.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from core.time_oracle import ICAO_TIMEZONES


LOCAL_TIMEZONE_FALLBACKS = {
    "LLBG": "Asia/Jerusalem",
    "LTFM": "Europe/Istanbul",
    "UUWW": "Europe/Moscow",
    "LTAC": "Europe/Istanbul",
    "EGLC": "Europe/London",
    "ZSPD": "Asia/Shanghai",
    "ZSQD": "Asia/Shanghai",
    "RJTT": "Asia/Tokyo",
    "EDDM": "Europe/Berlin",
    "LFPG": "Europe/Paris",
    "LFPB": "Europe/Paris",
    "EPWA": "Europe/Warsaw",
    "EHAM": "Europe/Amsterdam",
    "LEMD": "Europe/Madrid",
    "EFHK": "Europe/Helsinki",
    "NZWN": "Pacific/Auckland",
    "HKO": "Asia/Hong_Kong",
    "VHHH": "Asia/Hong_Kong",
    "KLGA": "America/New_York",
    "KLAX": "America/Los_Angeles",
    "KSEA": "America/Los_Angeles",
    "KAUS": "America/Chicago",
    "KDAL": "America/Chicago",
    "KATL": "America/New_York",
    "KHOU": "America/Chicago",
    "KORD": "America/Chicago",
    "KMIA": "America/New_York",
    "LIMC": "Europe/Rome",
    "RKSI": "Asia/Seoul",
    "RKPK": "Asia/Seoul",
    "RCSS": "Asia/Taipei",
    "ZGSZ": "Asia/Shanghai",
    "ZUUU": "Asia/Shanghai",
    "WSSS": "Asia/Singapore",
    "KDEN": "America/Denver",
    "KBKF": "America/Denver",
    "MMMX": "America/Mexico_City",
    "ZBAA": "Asia/Shanghai",
    "SAEZ": "America/Argentina/Buenos_Aires",
    "WMKK": "Asia/Kuala_Lumpur",
    "RPLL": "Asia/Manila",
    "OEJN": "Asia/Riyadh",
    "VILK": "Asia/Kolkata",
    "ZHHH": "Asia/Shanghai",
    "KSFO": "America/Los_Angeles",
    "ZUCK": "Asia/Shanghai",
    "SBGR": "America/Sao_Paulo",
    "FACT": "Africa/Johannesburg",
    "OPKC": "Asia/Karachi",
    "CYYZ": "America/Toronto",
}


def current_decision_source_trust(
    row: Mapping[str, Any],
    decision_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
) -> str:
    icao = str(row.get("icao") or "").strip().upper()
    current = (decision_by_icao or {}).get(icao)
    if not isinstance(current, Mapping):
        return ""
    return str(current.get("source_trust") or "")


def source_diagnostic_class(
    row: Mapping[str, Any],
    source_by_icao: Mapping[str, Mapping[str, Any]],
    decision_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
) -> str:
    icao = str(row.get("icao") or "").strip().upper()
    current_source = current_decision_source_trust(row, decision_by_icao)
    if current_source == "source_repair_required":
        return "source_repair_required"
    if not source_by_icao:
        return "source_check_unavailable"
    source_row = source_by_icao.get(icao)
    if not isinstance(source_row, Mapping):
        return "source_status_missing"
    recommendation = str(source_row.get("brain_gate_recommendation") or "")
    conflict_class = str(source_row.get("conflict_class") or "")
    text = "|".join(
        str(item or "")
        for item in (
            source_row.get("issues"),
            source_row.get("source_flags"),
            recommendation,
            conflict_class,
        )
    ).lower()
    if recommendation == "source_repair_required" or conflict_class == "hard_source_conflict":
        if current_source:
            return "source_advisory_conflict"
        return "source_repair_required"
    if any(token in text for token in ("taf_conflict", "taf_missing", "nowcast_conflict", "source_conflict")):
        return "source_advisory_conflict"
    return "clean_source"


def parse_dt(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def local_hour(row: Mapping[str, Any], generated_at_utc: str) -> float | None:
    icao = str(row.get("icao") or "").strip().upper()
    tz_name = LOCAL_TIMEZONE_FALLBACKS.get(icao) or ICAO_TIMEZONES.get(icao)
    generated = parse_dt(generated_at_utc)
    if not tz_name or generated is None:
        return None
    try:
        local_dt = generated.astimezone(ZoneInfo(tz_name))
    except Exception:
        return None
    return round(local_dt.hour + local_dt.minute / 60.0 + local_dt.second / 3600.0, 4)
