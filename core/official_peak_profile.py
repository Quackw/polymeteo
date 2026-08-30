"""Causal station-specific peak profiles from official weather closeouts."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Mapping


ForwardPeakIndex = dict[str, list[tuple[date, int, datetime, str]]]


def _parse_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value or ""))
    except ValueError:
        return None


def _parse_time(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _clock_minutes(value: Any) -> int | None:
    text = str(value or "").strip()
    try:
        hour_text, minute_text = text.split(":", 1)
        hour = int(hour_text)
        minute = int(minute_text)
    except (TypeError, ValueError):
        return None
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        return None
    return hour * 60 + minute


def _clock_text(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _percentile(values: list[int], quantile: float) -> int:
    ordered = sorted(values)
    position = (len(ordered) - 1) * quantile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return int(round(
        ordered[lower]
        + (ordered[upper] - ordered[lower]) * (position - lower)
    ))


def _closeout_peak_time(
    detail: Mapping[str, Any],
) -> tuple[int | None, str | None]:
    web = (
        detail.get("wu_web_history_observation")
        if isinstance(detail.get("wu_web_history_observation"), Mapping)
        else {}
    )
    if web.get("status") == "PROVEN":
        peak = _clock_minutes(web.get("first_daily_max_local_time"))
        if peak is not None:
            return peak, "wu_web_history_station_observations"
    if detail.get("peak_timing_status") == "PROVEN":
        peak = _clock_minutes(detail.get("first_daily_max_local_time"))
        if peak is not None:
            return peak, str(
                detail.get("peak_timing_source") or "station_specific"
            )
    return None, None


def _peak_source_identity_proven(
    raw: Mapping[str, Any],
    detail: Mapping[str, Any],
    peak_source: str | None,
) -> bool:
    station = str(raw.get("station") or "").upper()
    source_kind = str(raw.get("source_kind") or "")
    if peak_source == "wu_web_history_station_observations":
        return raw.get("settlement_source_identity_status") == "PROVEN"
    if source_kind == "noaa_wrh_timeseries":
        return bool(
            peak_source == "noaa_wrh_station_timeseries"
            and str(detail.get("peak_timing_station") or "").upper()
            == station
        )
    if source_kind == "hko_daily_extract":
        return bool(
            station == "HKO"
            and peak_source
            == "hko_regional_weather_aligned_to_daily_extract_final"
            and detail.get("peak_timing_station") == "HKO"
            and detail.get("nearby_aviation_reference_excluded") == "VHHH"
        )
    return False


def build_forward_peak_index(closeouts: Mapping[str, Any]) -> ForwardPeakIndex:
    """Parse invariant closeout evidence once for many cutoff-safe queries.

    The target date and decision clock remain query-specific.  Only predicates
    which are invariant across queries are evaluated here, so indexed and
    direct results retain identical causal semantics.
    """

    result: ForwardPeakIndex = {}
    for key, raw in (closeouts.get("passports") or {}).items():
        if not isinstance(raw, Mapping):
            continue
        raw_station, _, raw_date = str(key).partition("|")
        sample_date = _parse_date(raw.get("market_date") or raw_date)
        collected = _parse_time(
            raw.get("market_contract_frozen_at_utc")
            or raw.get("collected_at_utc")
        )
        detail = (
            raw.get("source_detail")
            if isinstance(raw.get("source_detail"), Mapping)
            else {}
        )
        peak_minutes, peak_source = _closeout_peak_time(detail)
        if not (
            sample_date is not None
            and collected is not None
            and raw.get("status") == "PROVEN"
            and raw.get("source_finalized") is True
            and raw.get("date_aligned") is True
            and raw.get("station_aligned") is True
            and _peak_source_identity_proven(raw, detail, peak_source)
            and peak_minutes is not None
            and peak_source is not None
        ):
            continue
        result.setdefault(raw_station.upper(), []).append(
            (sample_date, peak_minutes, collected, peak_source)
        )
    return result


def forward_peak_for_station(
    closeouts: Mapping[str, Any],
    station: str,
    *,
    local_date: str,
    captured_at_utc: Any,
    prepared_index: ForwardPeakIndex | None = None,
) -> dict[str, Any]:
    """Build a cutoff-safe profile known at ``captured_at_utc``.

    A historical station day is eligible only when it predates the target
    market day and its finalized closeout was collected no later than the
    decision snapshot.  This prevents a later backfill from changing an older
    causal replay.
    """

    target = _parse_date(local_date)
    captured = _parse_time(captured_at_utc)
    index = (
        prepared_index
        if prepared_index is not None
        else build_forward_peak_index(closeouts)
    )
    samples: list[tuple[str, int, str, str]] = [
        (
            sample_date.isoformat(),
            peak_minutes,
            collected.isoformat(),
            peak_source,
        )
        for sample_date, peak_minutes, collected, peak_source in index.get(
            station.upper(), []
        )
        if target is not None
        and sample_date < target
        and captured is not None
        and collected <= captured
    ]

    unique_by_date = {item[0]: item for item in samples}
    ordered = [unique_by_date[key] for key in sorted(unique_by_date)]
    minutes = [item[1] for item in ordered]
    profile_sources = sorted({item[3] for item in ordered})
    if len(minutes) < 3:
        return {
            "status": "NO_EVIDENCE",
            "reason": "official_forward_peak_history_insufficient",
            "sample_count": len(minutes),
            "source_dates": [item[0] for item in ordered],
            "decision_influence": False,
        }
    return {
        "status": "PROVEN",
        "reason": "official_forward_peak_history_available_and_cutoff_safe",
        "sample_count": len(minutes),
        "p10_local": _clock_text(_percentile(minutes, 0.1)),
        "median_peak_local": _clock_text(_percentile(minutes, 0.5)),
        "p90_local": _clock_text(_percentile(minutes, 0.9)),
        "observed_min_peak_local": _clock_text(min(minutes)),
        "observed_median_peak_local": _clock_text(_percentile(minutes, 0.5)),
        "observed_max_peak_local": _clock_text(max(minutes)),
        "source_dates": [item[0] for item in ordered],
        "source_end_local_date": ordered[-1][0],
        "profile_generated_at_utc": ordered[-1][2],
        "official_clean": True,
        "cutoff_safe": True,
        "profile_source": "official_weather_closeouts_station_specific",
        "profile_source_families": profile_sources,
        "decision_influence": False,
    }
