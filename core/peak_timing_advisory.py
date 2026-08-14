"""Non-blocking time-layer advisory for local Tmax peak timing.

The module deliberately does not expose a trading permission.  It estimates a
time window, records uncertainty, and compares weather timing with a sustained
market move for paper research.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from statistics import median
from typing import Any, Mapping, Sequence

try:  # pragma: no cover - available on supported production Python versions.
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None


SCHEMA_VERSION = "peak_timing_advisory_v1"
SYNC_TOLERANCE_MINUTES = 30
ICAO_TIMEZONES = {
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
    "ZGGG": "Asia/Shanghai",
    "ZUUU": "Asia/Shanghai",
    "WSSS": "Asia/Singapore",
    "KDEN": "America/Denver",
    "KBKF": "America/Denver",
    "MPMG": "America/Panama",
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


def _parse_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _parse_local_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value or ""))
    except ValueError:
        return None


def _clock_minutes(value: Any) -> int | None:
    text = str(value or "").strip()
    if not text or ":" not in text:
        return None
    try:
        hour, minute = text.split(":", 1)
        result = int(hour) * 60 + int(minute[:2])
    except (TypeError, ValueError):
        return None
    return result if 0 <= result < 24 * 60 else None


def _clock_label(minutes: int) -> str:
    minutes %= 24 * 60
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _bounded_clock_label(minutes: int) -> str:
    return _clock_label(max(0, min(24 * 60 - 1, minutes)))


def _quantile(values: Sequence[int], fraction: float) -> int:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return int(round(ordered[lower] * (1.0 - weight) + ordered[upper] * weight))


def _safe_timezone(
    icao: str,
    timezone_name: str | None,
) -> tuple[str, Any, bool]:
    configured = timezone_name or ICAO_TIMEZONES.get(icao.upper())
    selected = str(configured or "UTC")
    if ZoneInfo is None:
        return "UTC", timezone.utc, selected == "UTC" and configured is not None
    try:
        return selected, ZoneInfo(selected), configured is not None
    except Exception:
        return "UTC", ZoneInfo("UTC"), False


def _city_passport(profile: Mapping[str, Any]) -> dict[str, Any] | None:
    """Return an observational passport with hard-coded non-trading safety."""

    raw = profile.get("city_passport")
    if not isinstance(raw, Mapping):
        return None
    return {
        "passport_version": raw.get("passport_version"),
        "passport_scope": raw.get("passport_scope") or "deep_city_review",
        "city": raw.get("city"),
        "timezone": raw.get("timezone"),
        "settlement_station": raw.get("settlement_station"),
        "timing_basis": raw.get("timing_basis"),
        "evidence": dict(raw.get("evidence") or {}),
        "baseline_watch_window_local": dict(
            raw.get("baseline_watch_window_local") or {}
        ),
        "weather_scenarios_to_record": list(
            raw.get("weather_scenarios_to_record") or []
        ),
        "market_patterns_to_compare": list(
            raw.get("market_patterns_to_compare") or []
        ),
        "operator_note": raw.get("operator_note"),
        "advisory_only": True,
        "non_blocking": True,
        "decision_influence": False,
        "close_permission": False,
        "orders_allowed": False,
        "telegram_allowed": False,
        "risk_change_allowed": False,
    }


def _historical_minutes(
    samples: Sequence[Mapping[str, Any]],
    *,
    target_date: date | None,
    settlement_station: str,
    knowledge_cutoff_utc: datetime | None,
) -> tuple[list[int], list[str]]:
    accepted: list[int] = []
    rejected: list[str] = []
    for sample in samples:
        sample_date = _parse_local_date(sample.get("local_date"))
        station = str(
            sample.get("settlement_station")
            or sample.get("station")
            or sample.get("icao")
            or ""
        ).upper()
        official = bool(sample.get("official_confirmed"))
        confirmed_at = _parse_datetime(sample.get("official_confirmed_at_utc"))
        peak = _clock_minutes(
            sample.get("first_reached_local")
            or sample.get("peak_start_local")
            or sample.get("peak_local")
        )
        if target_date is not None and (sample_date is None or sample_date >= target_date):
            rejected.append("future_or_same_day_sample")
            continue
        if settlement_station and station != settlement_station:
            rejected.append("settlement_station_mismatch")
            continue
        if not official:
            rejected.append("not_officially_confirmed")
            continue
        if (
            confirmed_at is None
            or knowledge_cutoff_utc is None
            or confirmed_at > knowledge_cutoff_utc
        ):
            rejected.append("official_confirmation_not_known_at_cutoff")
            continue
        if peak is None:
            rejected.append("missing_peak_time")
            continue
        accepted.append(peak)
    return accepted, rejected


def _physical_adjustment(context: Mapping[str, Any]) -> tuple[int, int, list[str]]:
    """Return center shift, uncertainty widening, and observed reasons."""

    shift = 0
    widen = 0
    reasons: list[str] = []
    cloud_signal = str(
        context.get("satellite_cloud_change_signal")
        or context.get("cloud_change_signal")
        or ""
    ).lower()
    precip_rate = context.get("precip_mm_h")
    recent_precip = bool(context.get("recent_precipitation_60m"))
    heating_continues = str(context.get("fifth_layer_verdict") or "").upper() == (
        "HEATING_CONTINUES"
    )

    if cloud_signal in {"clearing", "clouds_decreasing", "decreasing"}:
        shift += 20
        widen += 15
        reasons.append("cloud_clearing_can_extend_heating")
    elif cloud_signal in {"thickening", "clouds_increasing", "increasing"}:
        shift -= 15
        widen += 20
        reasons.append("cloud_thickening_can_end_heating_early")

    try:
        raining = float(precip_rate or 0.0) > 0.1
    except (TypeError, ValueError):
        raining = False
    if raining:
        widen += 35
        reasons.append("active_precipitation_widens_peak_window")
    elif recent_precip and heating_continues:
        shift += 25
        widen += 25
        reasons.append("post_rain_reheating_possible")

    if bool(context.get("sea_breeze_arrived")):
        shift -= 20
        widen += 20
        reasons.append("sea_breeze_can_cap_heating")
    if bool(context.get("cold_advection")):
        shift -= 20
        widen += 20
        reasons.append("cold_advection_can_end_heating_early")
    if heating_continues:
        shift += 15
        reasons.append("fifth_layer_supports_continued_heating")
    return shift, widen, reasons


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _timing_anomalies(
    context: Mapping[str, Any],
    *,
    current_minute: int | None,
    p10: int,
    p90: int,
) -> list[dict[str, Any]]:
    """Describe unusual timing/physics without blocking an observation."""

    anomalies: list[dict[str, Any]] = []
    current = _number(context.get("current_temp_c"))
    observed_max = _number(context.get("observed_max_c"))
    precip = _number(context.get("precip_mm_h")) or 0.0
    cloud_signal = str(
        context.get("satellite_cloud_change_signal")
        or context.get("cloud_change_signal")
        or ""
    ).lower()
    verdict = str(context.get("fifth_layer_verdict") or "").upper()
    heating = verdict == "HEATING_CONTINUES"
    cooling_from_max = (
        current is not None
        and observed_max is not None
        and current <= observed_max - 0.6
    )

    def add(code: str, meaning: str) -> None:
        anomalies.append(
            {
                "code": code,
                "meaning": meaning,
                "advisory_only": True,
                "blocking": False,
                "decision_influence": False,
            }
        )

    if current_minute is not None and current_minute < p10 and heating:
        add(
            "EARLY_HEATING_AHEAD_OF_WINDOW",
            "Прогрев идёт раньше обычного городского окна.",
        )
    if current_minute is not None and current_minute < p10 and cooling_from_max:
        add(
            "EARLY_PEAK_CANDIDATE",
            "Температура уже отошла от записанного максимума раньше обычного окна.",
        )
    if current_minute is not None and current_minute > p90 and heating:
        add(
            "LATE_HEATING",
            "Прогрев продолжается позже обычного городского окна.",
        )
    if bool(context.get("recent_precipitation_60m")) and heating:
        add(
            "POST_RAIN_REHEATING",
            "После дождевого отката снова есть физические признаки прогрева.",
        )
    if (
        precip > 0.1
        or cloud_signal in {"thickening", "clouds_increasing", "increasing"}
        or bool(context.get("sea_breeze_arrived"))
        or bool(context.get("cold_advection"))
    ):
        add(
            "WEATHER_SHOCK_CAN_CAP_NEXT_BUCKET",
            "Дождь, облака, бриз или холодный перенос могут остановить следующий градус.",
        )
    if cooling_from_max:
        add(
            "COOLING_AFTER_RECORDED_MAX",
            "Текущая температура снизилась, но уже записанный максимум не отменяется.",
        )
    return anomalies


@dataclass(frozen=True)
class PeakTimingAdvisory:
    payload: Mapping[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return dict(self.payload)


def build_peak_timing_advisory(
    *,
    icao: str,
    city: str,
    local_date: str,
    as_of_utc: str | datetime,
    source_cutoff_utc: str | datetime | None = None,
    historical_samples: Sequence[Mapping[str, Any]] = (),
    historical_profile: Mapping[str, Any] | None = None,
    forecast_peak_local: str | None = None,
    forecast_issued_at_utc: str | datetime | None = None,
    timezone_name: str | None = None,
    settlement_station: str | None = None,
    physical_context: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a paper-only timing estimate from information known at cutoff."""

    station = str(icao or "").upper()
    settlement_station = str(settlement_station or station).upper()
    as_of = _parse_datetime(as_of_utc)
    cutoff = _parse_datetime(source_cutoff_utc) or as_of
    if as_of is None:
        raise ValueError("as_of_utc must be a valid timestamp")
    if cutoff is not None and cutoff > as_of:
        raise ValueError("source_cutoff_utc cannot be after as_of_utc")
    target_date = _parse_local_date(local_date)
    tz_name, tz, timezone_known = _safe_timezone(station, timezone_name)
    local_now = as_of.astimezone(tz) if as_of else None
    accepted, rejected = _historical_minutes(
        historical_samples,
        target_date=target_date,
        settlement_station=settlement_station,
        knowledge_cutoff_utc=cutoff,
    )
    forecast_minutes = _clock_minutes(forecast_peak_local)
    forecast_issued_at = _parse_datetime(forecast_issued_at_utc)
    if forecast_minutes is not None and (
        forecast_issued_at is None
        or cutoff is None
        or forecast_issued_at > cutoff
    ):
        forecast_minutes = None
        rejected.append("forecast_not_known_at_cutoff")
    profile = historical_profile or {}
    profile_source_end = _parse_local_date(profile.get("source_end_local_date"))
    profile_generated_at = _parse_datetime(profile.get("profile_generated_at_utc"))
    profile_eligible = bool(
        profile
        and bool(profile.get("official_clean"))
        and target_date is not None
        and profile_source_end is not None
        and profile_source_end < target_date
        and profile_generated_at is not None
        and cutoff is not None
        and profile_generated_at <= cutoff
    )
    profile_p10 = _clock_minutes(profile.get("p10_local"))
    profile_p50 = _clock_minutes(
        profile.get("p50_local") or profile.get("median_peak_local")
    )
    profile_p90 = _clock_minutes(profile.get("p90_local"))
    observed_min = _clock_minutes(profile.get("observed_min_peak_local"))
    observed_median = _clock_minutes(
        profile.get("observed_median_peak_local")
        or profile.get("median_peak_local")
    )
    observed_max = _clock_minutes(profile.get("observed_max_peak_local"))
    try:
        profile_count = int(profile.get("sample_count") or 0)
    except (TypeError, ValueError):
        profile_count = 0
    if profile and not profile_eligible:
        rejected.append("profile_not_cutoff_safe_or_not_clean")

    evidence: list[int] = list(accepted)
    if profile_eligible and profile_p50 is not None:
        evidence.append(profile_p50)
    if forecast_minutes is not None:
        evidence.append(forecast_minutes)

    fallback_used = not evidence
    if fallback_used:
        # A broad physical prior: solar noon plus a typical thermal lag.
        evidence = [14 * 60]

    p50 = int(round(median(evidence)))
    effective_historical_count = len(accepted) + (
        profile_count if profile_eligible else 0
    )
    if (
        profile_eligible
        and profile_p10 is not None
        and profile_p90 is not None
    ):
        p10 = profile_p10
        p90 = profile_p90
    elif len(accepted) >= 5:
        p10 = _quantile(accepted, 0.10) - 30
        p90 = _quantile(accepted, 0.90) + 30
    else:
        half_width = {0: 180, 1: 120, 2: 100, 3: 85, 4: 70}.get(
            effective_historical_count, 60
        )
        p10 = p50 - half_width
        p90 = p50 + half_width

    shift, widen, physical_reasons = _physical_adjustment(physical_context or {})
    p10 = max(0, p10 + shift - widen)
    p50 = max(0, min(24 * 60 - 1, p50 + shift))
    p90 = min(24 * 60 - 1, p90 + shift + widen)
    p10 = min(p10, p50)
    p90 = max(p50, p90)

    minutes_to = {"p10": None, "p50": None, "p90": None}
    phase = "UNCERTAIN"
    watch_status = "UNKNOWN"
    attention_level = "normal"
    observation_priority = False
    prepare_start = max(0, p10 - 60)
    extended_end = min(24 * 60 - 1, p90 + 90)
    if local_now is not None and target_date is not None:
        current_minute = local_now.hour * 60 + local_now.minute
        if local_now.date() < target_date:
            day_offset = (target_date - local_now.date()).days * 24 * 60
        elif local_now.date() > target_date:
            day_offset = -(local_now.date() - target_date).days * 24 * 60
        else:
            day_offset = 0
        minutes_to = {
            "p10": p10 + day_offset - current_minute,
            "p50": p50 + day_offset - current_minute,
            "p90": p90 + day_offset - current_minute,
        }
        if minutes_to["p10"] > 0:
            phase = "BEFORE_EXPECTED_WINDOW"
        elif minutes_to["p90"] >= 0:
            phase = "EXPECTED_PEAK_WINDOW"
        else:
            phase = "AFTER_EXPECTED_WINDOW"
        current_on_target_day = current_minute - day_offset
        reheating_possible = any(
            reason
            in {
                "cloud_clearing_can_extend_heating",
                "post_rain_reheating_possible",
                "fifth_layer_supports_continued_heating",
            }
            for reason in physical_reasons
        )
        if current_on_target_day < prepare_start:
            watch_status = "NORMAL_MONITORING"
        elif current_on_target_day < p10:
            watch_status = "PREPARE_WINDOW"
            attention_level = "elevated"
            observation_priority = True
        elif current_on_target_day <= p90:
            watch_status = "INTENSIVE_WINDOW"
            attention_level = "high"
            observation_priority = True
        elif current_on_target_day <= extended_end and reheating_possible:
            watch_status = "REHEATING_EXTENSION"
            attention_level = "high"
            observation_priority = True
        elif current_on_target_day <= extended_end:
            watch_status = "POST_WINDOW_REVIEW"
            attention_level = "elevated"
            observation_priority = True
        else:
            watch_status = "DAILY_REVIEW"
    if not timezone_known:
        phase = "UNCERTAIN"
        watch_status = "TIMEZONE_UNKNOWN"
        attention_level = "normal"
        observation_priority = False

    current_minute_for_anomalies = None
    if (
        local_now is not None
        and target_date is not None
        and local_now.date() == target_date
    ):
        current_minute_for_anomalies = local_now.hour * 60 + local_now.minute
    timing_anomalies = _timing_anomalies(
        physical_context or {},
        current_minute=current_minute_for_anomalies,
        p10=p10,
        p90=p90,
    )

    confidence = (
        "very_low"
        if fallback_used
        else "low"
        if effective_historical_count < 3
        else "medium"
        if effective_historical_count < 8
        else "high"
    )
    uncertainty_reasons: list[str] = []
    if fallback_used:
        uncertainty_reasons.append("no_prior_official_city_samples")
    elif effective_historical_count < 3:
        uncertainty_reasons.append("sparse_city_history")
    if rejected:
        uncertainty_reasons.append("historical_samples_rejected")
    uncertainty_reasons.extend(physical_reasons)

    return {
        "schema_version": SCHEMA_VERSION,
        "station": station,
        "settlement_station": settlement_station,
        "city": city,
        "local_date": local_date,
        "as_of_utc": as_of.isoformat() if as_of else None,
        "source_cutoff_utc": cutoff.isoformat() if cutoff else None,
        "timezone": tz_name,
        "timezone_status": "known" if timezone_known else "unknown",
        "expected_peak_local": {
            "p10": _clock_label(p10),
            "p50": _clock_label(p50),
            "p90": _clock_label(p90),
        },
        "historical_peak_range_local": {
            "earliest": (
                _clock_label(observed_min) if observed_min is not None else None
            ),
            "median": (
                _clock_label(observed_median)
                if observed_median is not None
                else None
            ),
            "latest": (
                _clock_label(observed_max) if observed_max is not None else None
            ),
            "spread_minutes": profile.get("observed_spread_minutes"),
            "variability": profile.get("timing_variability"),
            "basis": (
                "city_observations"
                if profile_eligible and profile.get("profile_basis") == "city_history"
                else "regional_prior"
                if profile_eligible
                else "unavailable"
            ),
        },
        "watch_window_local": {
            "prepare_start": _bounded_clock_label(prepare_start),
            "intensive_start": _bounded_clock_label(p10),
            "center": _bounded_clock_label(p50),
            "intensive_end": _bounded_clock_label(p90),
            "review_end": _bounded_clock_label(extended_end),
        },
        "minutes_to_peak": minutes_to,
        "phase": phase,
        "watch_status": watch_status,
        "attention_level": attention_level,
        "observation_priority": observation_priority,
        "recommended_observation_cadence": {
            "market_book_seconds": (
                60
                if attention_level == "high"
                else 300
                if attention_level == "elevated"
                else 900
            ),
            "weather_refresh_seconds": (
                300 if attention_level in {"high", "elevated"} else 900
            ),
            "note": "weather refresh respects source cadence and shared cache",
        },
        "window_checklist": [
            "settlement_station_temperature_and_recorded_max",
            "cloud_rain_radiation_and_reheating",
            "current_and_adjacent_bucket_bid_ask_depth",
            "first_sustained_market_repricing",
            "entry_and_exit_timestamps_for_later_audit",
        ],
        "sample_count": effective_historical_count,
        "raw_sample_count": len(accepted),
        "profile_sample_count": profile_count if profile_eligible else 0,
        "profile_basis": (
            profile.get("profile_basis") if profile_eligible else None
        ),
        "profile_source": (
            profile.get("profile_source") if profile_eligible else None
        ),
        "profile_region": (
            profile.get("profile_region") if profile_eligible else None
        ),
        "profile_source_end_local_date": (
            profile_source_end.isoformat() if profile_eligible else None
        ),
        "effective_sample_size": len(evidence),
        "confidence": confidence,
        "fallback_used": fallback_used,
        "forecast_peak_local": (
            _clock_label(forecast_minutes)
            if forecast_minutes is not None
            else None
        ),
        "forecast_issued_at_utc": (
            forecast_issued_at.isoformat()
            if forecast_minutes is not None and forecast_issued_at is not None
            else None
        ),
        "physical_adjustment_minutes": shift,
        "uncertainty_widening_minutes": widen,
        "uncertainty_reasons": sorted(set(uncertainty_reasons)),
        "timing_anomalies": timing_anomalies,
        "city_passport": _city_passport(profile),
        "rejected_sample_reasons": sorted(set(rejected)),
        "paper_only": True,
        "shadow_only": True,
        "advisory_only": True,
        "non_blocking": True,
        "decision_influence": False,
        "close_permission": False,
        "orders_allowed": False,
        "telegram_allowed": False,
        "risk_change_allowed": False,
    }


def evaluate_window_action(
    *,
    watch_start_utc: str | datetime | None,
    watch_end_utc: str | datetime | None,
    entry_utc: str | datetime | None,
    first_sustained_market_move_utc: str | datetime | None,
    first_peak_utc: str | datetime | None,
) -> dict[str, Any]:
    """Describe timing quality without approving or rejecting a trade."""

    start = _parse_datetime(watch_start_utc)
    end = _parse_datetime(watch_end_utc)
    entry = _parse_datetime(entry_utc)
    market_move = _parse_datetime(first_sustained_market_move_utc)
    peak = _parse_datetime(first_peak_utc)
    if start is None or end is None or start > end:
        return {
            "status": "INSUFFICIENT_WINDOW",
            "entry_timing": "UNKNOWN",
            "entry_minus_market_move_minutes": None,
            "entry_minus_peak_minutes": None,
            "advisory_only": True,
        }
    if entry is None:
        timing = "OBSERVED_WITHOUT_ENTRY"
    elif entry < start:
        timing = "ENTRY_BEFORE_WATCH_WINDOW"
    elif entry > end:
        timing = "ENTRY_AFTER_WATCH_WINDOW"
    elif market_move is not None and entry > market_move:
        timing = "ENTRY_AFTER_MARKET_MOVE"
    else:
        timing = "ENTRY_INSIDE_WINDOW_BEFORE_MOVE"

    def delta(left: datetime | None, right: datetime | None) -> int | None:
        if left is None or right is None:
            return None
        return int(round((left - right).total_seconds() / 60.0))

    return {
        "status": "EVALUATED",
        "entry_timing": timing,
        "entry_minus_market_move_minutes": delta(entry, market_move),
        "entry_minus_peak_minutes": delta(entry, peak),
        "market_weather_relation": classify_weather_market_timing(
            first_peak_utc=peak,
            first_sustained_market_move_utc=market_move,
        ),
        "advisory_only": True,
        "decision_influence": False,
    }


def classify_weather_market_timing(
    *,
    first_peak_utc: str | datetime | None,
    first_sustained_market_move_utc: str | datetime | None,
    tolerance_minutes: int = SYNC_TOLERANCE_MINUTES,
) -> dict[str, Any]:
    peak = _parse_datetime(first_peak_utc)
    move = _parse_datetime(first_sustained_market_move_utc)
    if peak is None or move is None:
        return {
            "relation": "UNKNOWN",
            "market_move_minus_peak_minutes": None,
            "tolerance_minutes": tolerance_minutes,
        }
    delta = int(round((move - peak).total_seconds() / 60.0))
    if delta > tolerance_minutes:
        relation = "WEATHER_AHEAD_OF_MARKET"
    elif delta < -tolerance_minutes:
        relation = "MARKET_AHEAD_OF_WEATHER"
    else:
        relation = "SYNCHRONIZED"
    return {
        "relation": relation,
        "market_move_minus_peak_minutes": delta,
        "tolerance_minutes": tolerance_minutes,
    }


def detect_first_sustained_repricing(
    quotes: Sequence[Mapping[str, Any]],
    *,
    absolute_threshold: float = 0.50,
    rise_threshold: float = 0.15,
    sustain_points: int = 2,
    sustain_tolerance: float = 0.10,
    baseline_points: int = 6,
    max_gap_minutes: int = 10,
    minimum_depth_usd: float = 1.0,
    require_executable_book: bool = True,
    require_book_hash: bool = True,
) -> dict[str, Any]:
    """Detect a repeatable winner move without using a future settlement price."""

    normalized: list[tuple[datetime, float, Mapping[str, Any]]] = []
    for quote in quotes:
        timestamp = _parse_datetime(
            quote.get("captured_at_utc") or quote.get("timestamp_utc")
        )
        try:
            price = float(
                quote.get("yes_mid")
                if quote.get("yes_mid") is not None
                else quote.get("price")
            )
        except (TypeError, ValueError):
            continue
        if timestamp is not None and 0.0 <= price <= 1.0:
            normalized.append((timestamp, price, quote))
    normalized.sort(key=lambda item: item[0])
    deduplicated: list[tuple[datetime, float, Mapping[str, Any]]] = []
    for item in normalized:
        if deduplicated and deduplicated[-1][0] == item[0]:
            deduplicated[-1] = item
        else:
            deduplicated.append(item)
    normalized = deduplicated
    if not normalized:
        return {"status": "insufficient_quotes", "first_sustained_at_utc": None}

    for index, (timestamp, price, quote) in enumerate(normalized):
        prior = normalized[max(0, index - baseline_points) : index]
        if len(prior) < 2:
            continue
        baseline = float(median([item[1] for item in prior]))
        threshold = max(absolute_threshold, baseline + rise_threshold)
        if price < threshold:
            continue
        future = normalized[index : index + sustain_points]
        if len(future) < sustain_points:
            continue
        if any(
            (future[position][0] - future[position - 1][0]).total_seconds()
            > max_gap_minutes * 60
            for position in range(1, len(future))
        ):
            continue
        if not all(item[1] >= threshold - sustain_tolerance for item in future):
            continue
        if require_executable_book:
            executable = True
            for _, _, item in future:
                try:
                    best_bid = float(item.get("best_bid"))
                    best_ask = float(item.get("best_ask"))
                    bid_depth = float(item.get("bid_depth_usd"))
                    ask_depth = float(item.get("ask_depth_usd"))
                except (TypeError, ValueError):
                    executable = False
                    break
                if (
                    best_bid < 0
                    or best_ask > 1
                    or best_bid > best_ask
                    or bid_depth < minimum_depth_usd
                    or ask_depth < minimum_depth_usd
                    or (require_book_hash and not item.get("book_hash"))
                ):
                    executable = False
                    break
            if not executable:
                continue
        if all(item[1] >= threshold - sustain_tolerance for item in future):
            return {
                "status": "detected",
                "first_sustained_at_utc": timestamp.isoformat(),
                "price": round(price, 6),
                "baseline_price": round(baseline, 6),
                "threshold_price": round(threshold, 6),
                "book_hash": quote.get("book_hash"),
                "best_bid": quote.get("best_bid"),
                "best_ask": quote.get("best_ask"),
                "bid_depth_usd": quote.get("bid_depth_usd"),
                "ask_depth_usd": quote.get("ask_depth_usd"),
            }
    if len(normalized) < 3:
        return {"status": "insufficient_quotes", "first_sustained_at_utc": None}
    final_prior = normalized[: min(baseline_points, len(normalized))]
    baseline = float(median([item[1] for item in final_prior]))
    threshold = max(absolute_threshold, baseline + rise_threshold)
    return {
        "status": "not_detected",
        "first_sustained_at_utc": None,
        "baseline_price": round(baseline, 6),
        "threshold_price": round(threshold, 6),
    }
