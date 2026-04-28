# ARCH_TAG: parked
# ARCH_ROLE: legacy helper/context layer for the older city_reply presentation stack.

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional


@dataclass
class GrowthContext:
    confidence: Optional[float] = None
    day_state_info: Dict[str, Any] = field(default_factory=dict)
    time_of_day_info: Dict[str, Any] = field(default_factory=dict)
    key_signal_lines: List[str] = field(default_factory=list)
    fallback_context_lines: List[str] = field(default_factory=list)
    trajectory_info: Dict[str, Any] = field(default_factory=dict)
    consensus_info: Dict[str, Any] = field(default_factory=dict)
    nowcast_info: Dict[str, Any] = field(default_factory=dict)
    early_warning_info: Dict[str, Any] = field(default_factory=dict)
    airport_live_info: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SafetyContext:
    runtime_status: Optional[str] = None
    runtime_publish_status: Optional[str] = None
    runtime_last_error_stage: Optional[str] = None
    runtime_last_error: Optional[str] = None
    safety_audit: Dict[str, Any] = field(default_factory=dict)
    safety_lines: List[str] = field(default_factory=list)


@dataclass
class MarketContext:
    market_alignment_line: Optional[str] = None
    market_opportunity_info: Any = None
    best_signal_snapshot: Optional[Dict[str, Any]] = None
    decision_timeline: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class ExpertContext:
    expert_lines: List[str] = field(default_factory=list)
    satellite_expert_line: Optional[str] = None
    trajectory_detail_line: Optional[str] = None


@dataclass
class FreshnessContext:
    metar_age_min: Optional[float] = None
    airport_quality_score: Optional[float] = None
    airport_truth_line: Optional[str] = None
    model_spread: Optional[float] = None
    model_count: int = 0


@dataclass
class HistoryContext:
    last_stat: Optional[Dict[str, Any]] = None
    yesterday_explanations: List[str] = field(default_factory=list)
    resolution_note: Optional[str] = None
    source_url: Optional[str] = None


@dataclass
class LtacContext:
    is_ltac: bool = False


@dataclass
class CityReplyContextContract:
    growth_context: GrowthContext = field(default_factory=GrowthContext)
    safety_context: SafetyContext = field(default_factory=SafetyContext)
    market_context: MarketContext = field(default_factory=MarketContext)
    expert_context: ExpertContext = field(default_factory=ExpertContext)
    freshness_context: FreshnessContext = field(default_factory=FreshnessContext)
    history_context: HistoryContext = field(default_factory=HistoryContext)
    ltac_context: LtacContext = field(default_factory=LtacContext)


def build_station_compact_key_signal_fragment(
    *,
    growth_context: GrowthContext,
) -> List[str]:
    airport_live_info = growth_context.airport_live_info or {}
    consensus_info = growth_context.consensus_info or {}
    trajectory_info = growth_context.trajectory_info or {}
    early_warning_info = growth_context.early_warning_info or {}
    nowcast_info = growth_context.nowcast_info or {}
    fallback_context_lines = list(growth_context.fallback_context_lines or [])

    try:
        quality = float(airport_live_info.get("quality_score"))
    except Exception:
        quality = None
    consensus_status = consensus_info.get("status")
    trajectory_risk = trajectory_info.get("risk")
    nowcast_status = nowcast_info.get("status")
    early_status = early_warning_info.get("status")

    fragile = (
        early_status in {"break_risk", "upstream_risk", "fragile", "stalling"}
        or consensus_status in {"local_hotspot", "local_cool_bias", "mixed"}
        or trajectory_risk in {"medium", "high"}
        or nowcast_status in {"medium", "high"}
        or (quality is not None and quality < 0.7)
    )
    strong = (
        not fragile
        and float(growth_context.confidence or 0) >= 80
        and consensus_status in {"confirmed", "soft_confirmed", None}
        and nowcast_status in {"low", None}
    )

    if strong:
        reliability = "🟢 Надёжность: высокая — сценарий аэропорта пока подтверждается."
    elif fragile:
        reasons = []
        if consensus_status in {"local_hotspot", "local_cool_bias", "mixed"}:
            reasons.append("аэропорт отличается от соседних станций")
        if trajectory_risk in {"medium", "high"}:
            reasons.append("темп к прогнозу ещё не подтверждён")
        if nowcast_status in {"medium", "high"}:
            reasons.append("есть краткосрочный риск смены погоды")
        if early_status in {"break_risk", "upstream_risk", "stalling"}:
            reasons.append(early_warning_info.get("summary") or "есть ранний риск")
        reason = "; ".join(reasons[:2]) or "нужно ещё одно обновление аэропорта"
        reliability = f"🟡 Надёжность: средняя — {reason}."
    else:
        reliability = "🟡 Надёжность: рабочая, но без большого запаса."

    lines = [reliability]

    airport_lines = airport_live_info.get("lines") or []
    freshness_line = next((line for line in airport_lines if "Свежесть станции" in line), None)
    trend_line = next((line for line in airport_lines if "Темп аэропорта" in line), None)
    if freshness_line:
        lines.append(str(freshness_line).replace("Свежесть станции", "Свежесть данных"))

    trajectory_line = trajectory_info.get("line")
    if trajectory_line:
        lines.append(trajectory_line)
    elif trend_line:
        lines.append(trend_line)

    if strong:
        verdict = "🎯 Вывод: прогноз можно использовать как основной сценарий."
    elif fragile:
        verdict = "🎯 Вывод: сценарий рабочий, но лучше дождаться следующего обновления аэропорта."
    else:
        verdict = "🎯 Вывод: сценарий нормальный, но около границы исхода нужен запас."
    lines.append(verdict)

    if len(lines) < 3:
        lines.extend(str(line).strip() for line in fallback_context_lines[: 3 - len(lines)])

    compact: List[str] = []
    seen = set()
    for line in lines:
        line = str(line).strip()
        if not line or line in seen:
            continue
        seen.add(line)
        compact.append(line)
    return compact[:4]


def build_history_context(
    *,
    stats_log: Optional[Iterable[Dict[str, Any]]] = None,
    explain_forecast_day_fn=None,
    resolution_note: Optional[str] = None,
    source_url: Optional[str] = None,
) -> HistoryContext:
    entries = list(stats_log or [])
    last_stat = entries[-1] if entries else None
    yesterday_explanations: List[str] = []
    if last_stat and explain_forecast_day_fn:
        try:
            yesterday_explanations = [
                str(line)
                for line in (explain_forecast_day_fn(last_stat) or [])
                if line
            ][:2]
        except Exception:
            yesterday_explanations = []
    return HistoryContext(
        last_stat=last_stat if isinstance(last_stat, dict) else None,
        yesterday_explanations=yesterday_explanations,
        resolution_note=resolution_note,
        source_url=source_url,
    )


def build_city_reply_context_contract(
    *,
    confidence: Optional[float],
    day_state_info: Optional[Dict[str, Any]],
    time_of_day_info: Optional[Dict[str, Any]] = None,
    trajectory_info: Optional[Dict[str, Any]],
    consensus_info: Optional[Dict[str, Any]],
    nowcast_info: Optional[Dict[str, Any]],
    early_warning_info: Optional[Dict[str, Any]],
    airport_live_info: Optional[Dict[str, Any]],
    build_growth_focus_lines_fn=None,
    build_decision_context_lines_fn=None,
    build_today_expert_lines_fn=None,
    growth_focus_kwargs: Optional[Dict[str, Any]] = None,
    decision_context_kwargs: Optional[Dict[str, Any]] = None,
    expert_context_kwargs: Optional[Dict[str, Any]] = None,
    detailed: bool = False,
    safety_audit: Optional[Dict[str, Any]] = None,
    format_safety_lines_fn=None,
    runtime_status: Optional[str] = None,
    runtime_publish_status: Optional[str] = None,
    runtime_last_error_stage: Optional[str] = None,
    runtime_last_error: Optional[str] = None,
    market_alignment_line: Optional[str] = None,
    market_opportunity_info: Any = None,
    best_signal_snapshot: Optional[Dict[str, Any]] = None,
    decision_timeline: Optional[Iterable[Dict[str, Any]]] = None,
    metar_age_min: Optional[float] = None,
    airport_quality_score: Optional[float] = None,
    airport_truth_line: Optional[str] = None,
    model_spread: Optional[float] = None,
    model_count: int = 0,
    stats_log: Optional[Iterable[Dict[str, Any]]] = None,
    explain_forecast_day_fn=None,
    resolution_note: Optional[str] = None,
    source_url: Optional[str] = None,
    satellite_expert_line: Optional[str] = None,
    is_ltac: bool = False,
) -> CityReplyContextContract:
    growth_focus_kwargs = dict(growth_focus_kwargs or {})
    decision_context_kwargs = dict(decision_context_kwargs or {})
    expert_context_kwargs = dict(expert_context_kwargs or {})

    key_signal_lines: List[str] = []
    if build_growth_focus_lines_fn:
        key_signal_lines = [
            str(line)
            for line in (build_growth_focus_lines_fn(**growth_focus_kwargs) or [])
            if line
        ]

    fallback_context_lines: List[str] = []
    if build_decision_context_lines_fn:
        fallback_context_lines = [
            f"  {line}"
            for line in (build_decision_context_lines_fn(**decision_context_kwargs) or [])
            if line
        ]

    growth_context = GrowthContext(
        confidence=confidence,
        day_state_info=dict(day_state_info or {}),
        time_of_day_info=dict(time_of_day_info or {}),
        key_signal_lines=key_signal_lines,
        fallback_context_lines=fallback_context_lines,
        trajectory_info=dict(trajectory_info or {}),
        consensus_info=dict(consensus_info or {}),
        nowcast_info=dict(nowcast_info or {}),
        early_warning_info=dict(early_warning_info or {}),
        airport_live_info=dict(airport_live_info or {}),
    )
    if detailed and not growth_context.key_signal_lines:
        growth_context.key_signal_lines = build_station_compact_key_signal_fragment(
            growth_context=growth_context,
        )

    safety_lines: List[str] = []
    if format_safety_lines_fn:
        safety_lines = [
            str(line)
            for line in (format_safety_lines_fn(safety_audit or {}, detailed=detailed) or [])
            if line
        ]

    expert_lines: List[str] = []
    if build_today_expert_lines_fn:
        expert_lines = [
            str(line)
            for line in (build_today_expert_lines_fn(**expert_context_kwargs) or [])
            if line
        ]

    return CityReplyContextContract(
        growth_context=growth_context,
        safety_context=SafetyContext(
            runtime_status=runtime_status,
            runtime_publish_status=runtime_publish_status,
            runtime_last_error_stage=runtime_last_error_stage,
            runtime_last_error=runtime_last_error,
            safety_audit=dict(safety_audit or {}),
            safety_lines=safety_lines,
        ),
        market_context=MarketContext(
            market_alignment_line=market_alignment_line,
            market_opportunity_info=market_opportunity_info,
            best_signal_snapshot=dict(best_signal_snapshot or {}) or None,
            decision_timeline=[dict(item) for item in (decision_timeline or []) if isinstance(item, dict)],
        ),
        expert_context=ExpertContext(
            expert_lines=expert_lines,
            satellite_expert_line=satellite_expert_line,
            trajectory_detail_line=(trajectory_info or {}).get("detail_line"),
        ),
        freshness_context=FreshnessContext(
            metar_age_min=metar_age_min,
            airport_quality_score=airport_quality_score,
            airport_truth_line=airport_truth_line,
            model_spread=model_spread,
            model_count=int(model_count or 0),
        ),
        history_context=build_history_context(
            stats_log=stats_log,
            explain_forecast_day_fn=explain_forecast_day_fn,
            resolution_note=resolution_note,
            source_url=source_url,
        ),
        ltac_context=LtacContext(is_ltac=is_ltac),
    )
