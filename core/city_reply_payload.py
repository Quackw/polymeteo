# ARCH_TAG: live
# ARCH_ROLE: legacy payload schema still used by tomorrow/fallback live paths; not the canonical user-facing renderer.

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class CityReplyPresentationPayload:
    headline: str
    subheadline: Optional[str] = None
    status_label: Optional[str] = None
    card_kind: str = "today"
    verdict_line: Optional[str] = None
    now_lines: List[str] = field(default_factory=list)
    tmax_lines: List[str] = field(default_factory=list)
    timing_lines: List[str] = field(default_factory=list)
    why_lines: List[str] = field(default_factory=list)
    risk_lines: List[str] = field(default_factory=list)
    change_lines: List[str] = field(default_factory=list)
    scenario_lines: List[str] = field(default_factory=list)
    market_lines: List[str] = field(default_factory=list)
    reliability_lines: List[str] = field(default_factory=list)
    current_summary: str = ""
    current_details: List[str] = field(default_factory=list)
    forecast_summary: str = ""
    trust_label: str = ""
    freshness_label: str = ""
    reason_lines: List[str] = field(default_factory=list)
    risk_line: Optional[str] = None
    conclusion_line: Optional[str] = None
    detailed_lines: List[str] = field(default_factory=list)
    time_of_day_phase: Optional[str] = None
    temperature_phase: Optional[str] = None
    display_tmax: Optional[float] = None
    forecast_max: Optional[float] = None
    daymax: Optional[float] = None
    hours_to_peak: Optional[float] = None
    past_peak: Optional[bool] = None
    peak_locked: Optional[bool] = None
    closeout_mode: Optional[bool] = None
    rain_window: Optional[str] = None
    thunder_window: Optional[str] = None
    confidence_reason: Optional[str] = None
    primary_driver: Optional[str] = None
    secondary_driver: Optional[str] = None
    main_limiter: Optional[str] = None
    forecast_conflict_reason: Optional[str] = None
    conflict_flags: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CityDetailedPresentationPayload:
    base_payload: CityReplyPresentationPayload
    current_block_lines: List[str] = field(default_factory=list)
    current_extra_lines: List[str] = field(default_factory=list)
    forecast_block_lines: List[str] = field(default_factory=list)
    forecast_extra_lines: List[str] = field(default_factory=list)
    key_signal_lines: List[str] = field(default_factory=list)
    trust_lines: List[str] = field(default_factory=list)
    expert_heading: str = "🧠 <b>ПОДРОБНЫЙ РАЗБОР</b>"
    expert_lines: List[str] = field(default_factory=list)
    opportunity_lines: List[str] = field(default_factory=list)
    decision_meta_lines: List[str] = field(default_factory=list)
    yesterday_lines: List[str] = field(default_factory=list)
    footer_lines: List[str] = field(default_factory=list)


def build_city_reply_payload(
    *,
    headline: str,
    subheadline: Optional[str] = None,
    status_label: Optional[str] = None,
    card_kind: str = "today",
    verdict_line: Optional[str] = None,
    now_lines: Optional[List[str]] = None,
    tmax_lines: Optional[List[str]] = None,
    timing_lines: Optional[List[str]] = None,
    why_lines: Optional[List[str]] = None,
    risk_lines: Optional[List[str]] = None,
    change_lines: Optional[List[str]] = None,
    scenario_lines: Optional[List[str]] = None,
    market_lines: Optional[List[str]] = None,
    reliability_lines: Optional[List[str]] = None,
    current_summary: str,
    current_details: Optional[List[str]] = None,
    forecast_summary: str,
    trust_label: str,
    freshness_label: str,
    reason_lines: Optional[List[str]] = None,
    risk_line: Optional[str] = None,
    conclusion_line: Optional[str] = None,
    detailed_lines: Optional[List[str]] = None,
    time_of_day_phase: Optional[str] = None,
    temperature_phase: Optional[str] = None,
    display_tmax: Optional[float] = None,
    forecast_max: Optional[float] = None,
    daymax: Optional[float] = None,
    hours_to_peak: Optional[float] = None,
    past_peak: Optional[bool] = None,
    peak_locked: Optional[bool] = None,
    closeout_mode: Optional[bool] = None,
    rain_window: Optional[str] = None,
    thunder_window: Optional[str] = None,
    confidence_reason: Optional[str] = None,
    primary_driver: Optional[str] = None,
    secondary_driver: Optional[str] = None,
    main_limiter: Optional[str] = None,
    forecast_conflict_reason: Optional[str] = None,
    conflict_flags: Optional[List[str]] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> CityReplyPresentationPayload:
    now_limit = 4 if card_kind == "tomorrow" else 3
    tmax_limit = 4 if card_kind == "tomorrow" else 3
    why_limit = 3 if card_kind == "tomorrow" else 1
    return CityReplyPresentationPayload(
        headline=headline,
        subheadline=subheadline,
        status_label=status_label,
        card_kind=card_kind,
        verdict_line=verdict_line,
        now_lines=[line for line in (now_lines or []) if line][:now_limit],
        tmax_lines=[line for line in (tmax_lines or []) if line][:tmax_limit],
        timing_lines=[line for line in (timing_lines or []) if line][:2],
        why_lines=[line for line in (why_lines or []) if line][:why_limit],
        risk_lines=[line for line in (risk_lines or []) if line][:3],
        change_lines=[line for line in (change_lines or []) if line][:2],
        scenario_lines=[line for line in (scenario_lines or []) if line][:2],
        market_lines=[line for line in (market_lines or []) if line][:1],
        reliability_lines=[line for line in (reliability_lines or []) if line][:3],
        current_summary=current_summary,
        current_details=[line for line in (current_details or []) if line],
        forecast_summary=forecast_summary,
        trust_label=trust_label,
        freshness_label=freshness_label,
        reason_lines=[line for line in (reason_lines or []) if line][:4],
        risk_line=risk_line,
        conclusion_line=conclusion_line,
        detailed_lines=[line for line in (detailed_lines or []) if line],
        time_of_day_phase=time_of_day_phase,
        temperature_phase=temperature_phase,
        display_tmax=display_tmax,
        forecast_max=forecast_max,
        daymax=daymax,
        hours_to_peak=hours_to_peak,
        past_peak=past_peak,
        peak_locked=peak_locked,
        closeout_mode=closeout_mode,
        rain_window=rain_window,
        thunder_window=thunder_window,
        confidence_reason=confidence_reason,
        primary_driver=primary_driver,
        secondary_driver=secondary_driver,
        main_limiter=main_limiter,
        forecast_conflict_reason=forecast_conflict_reason,
        conflict_flags=[flag for flag in (conflict_flags or []) if flag],
        metadata=dict(metadata or {}),
    )
