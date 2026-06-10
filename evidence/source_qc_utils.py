from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, Optional


def _safe_float(value) -> Optional[float]:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def _safe_int(value) -> Optional[int]:
    try:
        return None if value is None else int(float(value))
    except (TypeError, ValueError):
        return None


def _valid_model_maxes(state_row: Dict) -> Dict[str, float]:
    model_maxes = state_row.get("model_maxes")
    if not isinstance(model_maxes, dict):
        return {}
    valid: Dict[str, float] = {}
    for name, value in model_maxes.items():
        parsed = _safe_float(value)
        if parsed is not None:
            valid[str(name)] = parsed
    return valid


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, round(float(value), 3)))


def _parse_timestamp_to_age_minutes(value, now_utc: Optional[datetime] = None) -> Optional[int]:
    if value in (None, "", 0):
        return None
    now_utc = now_utc or datetime.now(timezone.utc)

    if isinstance(value, (int, float)):
        try:
            dt = datetime.fromtimestamp(float(value), tz=timezone.utc)
            return max(0, int((now_utc - dt).total_seconds() / 60))
        except Exception:
            return None

    text = str(value).strip()
    if not text:
        return None
    normalized = text.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0, int((now_utc - dt.astimezone(timezone.utc)).total_seconds() / 60))
    except Exception:
        pass

    if len(text) >= 4 and text[2] == ":":
        try:
            hour = int(text[:2])
            minute = int(text[3:5])
            obs_dt = now_utc.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if obs_dt > now_utc:
                obs_dt = obs_dt - timedelta(days=1)
            return max(0, int((now_utc - obs_dt).total_seconds() / 60))
        except Exception:
            return None
    return None


def _metar_temp(metar: Optional[Dict]) -> Optional[float]:
    metar = metar or {}
    if metar.get("temp_c_precise") is not None:
        return _safe_float(metar.get("temp_c_precise"))
    return _safe_float(metar.get("temp_c"))


def _metar_dewpoint(metar: Optional[Dict]) -> Optional[float]:
    metar = metar or {}
    if metar.get("dewpoint_c_precise") is not None:
        return _safe_float(metar.get("dewpoint_c_precise"))
    return _safe_float(metar.get("dewpoint_c"))


def _fresh_nearby_count(nearby: Iterable[Dict], threshold_min: int = 20) -> int:
    total = 0
    for row in nearby or []:
        age = _safe_float((row or {}).get("obs_age_min"))
        if age is not None and age <= threshold_min:
            total += 1
    return total


def _observation_key(time_value, temp_value) -> Optional[str]:
    if time_value in (None, "") and temp_value in (None, ""):
        return None
    temp_part = "na" if temp_value is None else f"{float(temp_value):.1f}"
    time_part = str(time_value or "na")
    return f"{time_part}|{temp_part}"


def _detect_metar_report_type(raw_text: Optional[str]) -> str:
    text = str(raw_text or "").upper()
    if " SPECI " in f" {text} ":
        return "SPECI"
    return "METAR"


def _detect_metar_auto_flag(raw_text: Optional[str]) -> bool:
    text = str(raw_text or "").upper()
    return " AUTO " in f" {text} "


def _quality_grade(
    freshness_score: float,
    source_consistency_score: float,
    observation_trust_score: float,
    conflict_flags: Iterable[str],
    stale_flags: Iterable[str],
    parse_flags: Iterable[str],
) -> str:
    hard_conflict_flags = {
        "wu_metar_divergence",
        "pws_metar_divergence",
        "taf_conflict",
        "consensus_mixed",
        "consensus_local_hotspot",
        "consensus_local_cool_bias",
    }
    penalty = 0
    penalty += sum(1 for flag in conflict_flags if flag in hard_conflict_flags)
    penalty += len(list(parse_flags))
    if "stale_metar" in stale_flags:
        penalty += 2
    if "forecast_stale" in stale_flags or "model_cycle_stale" in stale_flags:
        penalty += 1
    if min(freshness_score, source_consistency_score, observation_trust_score) >= 0.85 and penalty == 0:
        return "A"
    if min(freshness_score, source_consistency_score, observation_trust_score) >= 0.65 and penalty <= 2:
        return "B"
    if min(freshness_score, source_consistency_score, observation_trust_score) >= 0.45 and penalty <= 5:
        return "C"
    return "D"


def _quality_reason(
    grade: str,
    *,
    source_conflict_flags: Iterable[str],
    stale_flags: Iterable[str],
    parse_flags: Iterable[str],
    observation_preference: str,
) -> str:
    conflicts = list(source_conflict_flags)
    stale = list(stale_flags)
    parse = list(parse_flags)
    if grade == "A":
        return f"quality grade A: fresh and internally consistent; preferred obs = {observation_preference}"
    if "stale_metar" in stale:
        return "quality grade degraded: airport METAR is stale"
    if "forecast_above_daymax_after_peak" in conflicts:
        return "quality grade degraded: forecast conflicts with fact-first closeout"
    if "wu_metar_divergence" in conflicts or "pws_metar_divergence" in conflicts:
        return "quality grade degraded: live sources diverge from airport observations"
    if parse:
        return "quality grade degraded: key source fields are missing or parse failed"
    return f"quality grade {grade}: usable but without strong source margin"
