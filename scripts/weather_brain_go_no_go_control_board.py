#!/usr/bin/env python3
"""Go/no-go control board for the current weather-brain paper lane.

This report is intentionally narrow. It answers one operator question:

Does the current weather-brain-supported paper lane justify continuing toward
money review, or should we stop and cut the path?

It joins current quality state with the supported paper-trade lane and keeps
the answer in one place instead of spreading it across multiple boards.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.weather_brain_go_no_go_basics import (  # noqa: E402
    money_lane_strategies,
    now_utc,
    ratio,
    read_json,
    rows,
    rows_grouped_by_icao,
    safe_float,
    safe_int,
    summary,
    supported_rows,
)
from scripts.weather_brain_go_no_go_outputs import (  # noqa: E402
    CSV_FIELDS,
    render_markdown,
    write_outputs as write_go_no_go_outputs,
)
from scripts.weather_brain_go_no_go_helpers import (  # noqa: E402
    check_row,
    counter_share,
    current_money_lane_watchlist,
    rows_by_icao,
    stage_name,
    summary_icao_list,
)
from scripts.weather_brain_go_no_go_watch_summary import (  # noqa: E402
    build_current_money_lane_watch_focus,
    summarize_money_lane_watch,
)
from scripts.weather_brain_go_no_go_summary_payload import (  # noqa: E402
    build_compatibility_aliases,
    build_summary_map,
)
from scripts.weather_brain_go_no_go_quality_state import (  # noqa: E402
    build_quality_state,
)
from scripts.weather_brain_go_no_go_reconciliation import (  # noqa: E402,F401
    counter_reconciliation_detail,
    filter_rows_by_strategy,
    research_supported_details,
    strategy_counts,
    strict_effective_flow_detail as reconcile_strict_effective_flow_detail,
    strict_lane_empty_reason,
    strict_review_next_unlocks as reconcile_strict_review_next_unlocks,
)
from scripts.weather_brain_strict_repair_classes import (  # noqa: E402
    NON_ACTIONABLE_PAPER_REHEARSAL_BUCKET_MISMATCH,
    NON_ACTIONABLE_PREFLIP_NOT_SELECTED,
    NON_ACTIONABLE_REPAIR_FOCUS_DECISION,
    NON_ACTIONABLE_RESEARCH_STRATEGY,
    NON_ACTIONABLE_STRATEGY_WITHOUT_BUCKET,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
GAP_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
TEMP_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
SOURCE_DRILLDOWN_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"
ACTIVE_P0_DRILLDOWN_JSON = ANALYSIS_DIR / "weather_brain_active_p0_drilldown_board.json"
CITY_TIMING_JSON = ANALYSIS_DIR / "weather_brain_city_entry_timing_board.json"
TRUTH_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
ATTRIBUTION_JSON = ANALYSIS_DIR / "paper_pnl_attribution_board.json"
CURATED_JSON = ANALYSIS_DIR / "weather_core_paper_first_simulator.json"
WIDE_JSON = ANALYSIS_DIR / "thermal_core_paper_order_closeout.json"
MONEY_LANE_JSON = ANALYSIS_DIR / "strategy_money_lane_board.json"
STRICT_SIGNAL_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
SOFT_SUPPORT_JSON = ANALYSIS_DIR / "weather_brain_soft_support_control_board.json"
CLOSEOUT_DIAGNOSTIC_JSON = ANALYSIS_DIR / "weather_brain_supported_closeout_diagnostic_board.json"
MISSED_OPPORTUNITY_JSON = ANALYSIS_DIR / "weather_brain_missed_opportunity_closeout_board.json"
TELEGRAM_BLOCKER_JSON = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.json"
SOURCE_RUNTIME_TAIL_JSON = ANALYSIS_DIR / "source_runtime_tail_drilldown.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_go_no_go_control_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_go_no_go_control_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_go_no_go_control_board.csv"

SUPPORTED_PERMISSION = "paper_sim_weather_supported"
CLOSED_OUTCOMES = {"paper_win", "paper_loss"}

VALIDATION_MIN_CLOSED = 10
EDGE_MIN_CLOSED = 25
PROMOTION_MIN_CLOSED = 40
MIN_WIN_RATE = 0.50
MAX_ACTIVE_REPAIRS = 1
MAX_VALIDATION_TOP_ICAO_SHARE = 0.70
MAX_EDGE_TOP_ICAO_SHARE = 0.60
MAX_PROMOTION_TOP_ICAO_SHARE = 0.50
MIN_EDGE_DISTINCT_ICAOS = 3
MIN_PROMOTION_DISTINCT_ICAOS = 4
FALLBACK_MONEY_LANE_STRATEGIES = {"pre_peak_stall_upper_NO", "confirmed_bucket_lag"}
CURRENT_MONEY_LANE_WATCH_LIMIT = 100
BENIGN_STRICT_EFFECTIVE_FLOW_CLASSES = {
    "passed",
    "timing",
    "historical_local_date",
    "observation",
    NON_ACTIONABLE_REPAIR_FOCUS_DECISION,
    NON_ACTIONABLE_RESEARCH_STRATEGY,
    NON_ACTIONABLE_STRATEGY_WITHOUT_BUCKET,
    NON_ACTIONABLE_PREFLIP_NOT_SELECTED,
    NON_ACTIONABLE_PAPER_REHEARSAL_BUCKET_MISMATCH,
}
TIMING_SUPPRESSED_QUALITY_REPAIR_STATUSES = {
    "preheat_wait",
    "preheat_watch_only",
    "late_watch_only",
    "post_close_block",
    "late_local_time_for_tg_watch",
}
NON_ACTIONABLE_TIMING_SUPPRESSED_STATUSES = TIMING_SUPPRESSED_QUALITY_REPAIR_STATUSES | {
    "sniper_window_watch",
}


def refine_wait_supported_rows_next_action(
    default_next_action: str,
    soft_summary: Mapping[str, Any],
    source_runtime_tail_summary: Mapping[str, Any] | None = None,
    strict_effective_flow: Mapping[str, Any] | None = None,
    strict_summary: Mapping[str, Any] | None = None,
) -> str:
    soft_next_action = str(soft_summary.get("next_action") or "").strip()
    live_repair_focus_rows = safe_int(soft_summary.get("upstream_money_lane_current_live_repair_focus_rows"))
    repair_focus_rows = safe_int(soft_summary.get("upstream_money_lane_current_repair_focus_rows"))
    post_window_rows = safe_int(soft_summary.get("upstream_money_lane_post_window_repair_focus_rows"))
    source_shadow_rows = safe_int(soft_summary.get("upstream_money_lane_source_shadowed_quality_focus_rows"))
    source_tail_summary = source_runtime_tail_summary if isinstance(source_runtime_tail_summary, Mapping) else {}
    source_tail_counts = (
        source_tail_summary.get("by_root_cause")
        if isinstance(source_tail_summary.get("by_root_cause"), Mapping)
        else {}
    )
    advisory_rows = safe_int(source_tail_counts.get("advisory_validation"))
    advisory_shadow_rows = safe_int(source_tail_counts.get("advisory_shadow_wait"))
    conflict_rows = safe_int(source_tail_counts.get("runtime_source_conflict"))
    weak_grade_rows = safe_int(source_tail_counts.get("weak_runtime_grade"))
    actual_stream_rows = safe_int(source_tail_counts.get("actual_stream_stale"))
    hard_actionable_source_tail_rows = conflict_rows + weak_grade_rows + actual_stream_rows
    actionable_source_tail_rows = advisory_rows + advisory_shadow_rows + hard_actionable_source_tail_rows
    if hard_actionable_source_tail_rows > 0 and live_repair_focus_rows <= 0 and post_window_rows > 0:
        focus_icaos: list[str] = []
        for key in (
            "advisory_validation_icaos",
            "advisory_shadow_icaos",
            "runtime_source_conflict_icaos",
            "weak_runtime_grade_icaos",
            "actual_stream_repair_icaos",
        ):
            for item in source_tail_summary.get(key) or []:
                icao = str(item).strip().upper()
                if icao and icao not in focus_icaos:
                    focus_icaos.append(icao)
        cause_parts: list[str] = []
        if advisory_rows > 0:
            cause_parts.append(f"advisory_validation={advisory_rows}")
        if advisory_shadow_rows > 0:
            cause_parts.append(f"advisory_shadow_wait={advisory_shadow_rows}")
        if conflict_rows > 0:
            cause_parts.append(f"runtime_source_conflict={conflict_rows}")
        if weak_grade_rows > 0:
            cause_parts.append(f"weak_runtime_grade={weak_grade_rows}")
        if actual_stream_rows > 0:
            cause_parts.append(f"actual_stream_stale={actual_stream_rows}")
        focus_text = ", ".join(focus_icaos[:5])
        return (
            "money-lane supported rows are still at 0; repair source-runtime tail first "
            f"({actionable_source_tail_rows} rows: {'; '.join(cause_parts)}"
            + (f"; focus {focus_text}" if focus_text else "")
            + ")"
        )
    strict_flow = strict_effective_flow if isinstance(strict_effective_flow, Mapping) else {}
    strict_flow_status = str(strict_flow.get("strict_effective_flow_status") or "").strip()
    strict_active_icaos = [
        str(item).strip().upper()
        for item in (strict_flow.get("strict_active_effective_flow_icaos") or [])
        if str(item).strip()
    ]
    strict_active_repair_classes_raw = (
        strict_flow.get("strict_active_effective_flow_repair_classes")
        if isinstance(strict_flow.get("strict_active_effective_flow_repair_classes"), Mapping)
        else {}
    )
    strict_active_repair_classes = sorted(
        (
            (str(name).strip(), safe_int(count))
            for name, count in strict_active_repair_classes_raw.items()
            if str(name).strip()
        ),
        key=lambda item: (-item[1], item[0]),
    )
    if (
        strict_flow_status == "active_flow_repair_needed"
        and strict_active_icaos
        and hard_actionable_source_tail_rows <= 0
        and live_repair_focus_rows <= 0
        and repair_focus_rows <= 0
    ):
        strict_s = strict_summary if isinstance(strict_summary, Mapping) else {}
        worklist = strict_s.get("strict_flow_repair_worklist")
        concrete_items = [
            item
            for item in (worklist if isinstance(worklist, list) else [])
            if isinstance(item, Mapping)
            and str(item.get("priority") or "").strip().upper() in {"P1", "P2"}
            and str(item.get("repair_class") or "").strip()
            and str(item.get("next_action") or "").strip()
        ]
        if concrete_items:
            top = concrete_items[0]
            top_icaos = [
                str(item).strip().upper()
                for item in (top.get("affected_icaos") or [])
                if str(item).strip()
            ]
            top_focus = ", ".join(top_icaos[:5]) if top_icaos else ", ".join(strict_active_icaos[:5])
            return (
                "money-lane supported rows are still at 0; repair current strict effective-flow frontier first "
                f"(top repair: {top.get('repair_class')} @ {top_focus}; {top.get('next_action')})"
            )
        focus_text = ", ".join(strict_active_icaos[:5])
        repair_text = ", ".join(name for name, _count in strict_active_repair_classes[:3])
        return (
            "money-lane supported rows are still at 0; repair current strict effective-flow frontier first "
            f"({len(strict_active_icaos)} ICAO(s): {focus_text}"
            + (f"; repair classes: {repair_text}" if repair_text else "")
            + ")"
        )
    if not soft_next_action:
        return default_next_action
    if (
        live_repair_focus_rows > 0
        or repair_focus_rows > 0
        or post_window_rows > 0
        or source_shadow_rows > 0
    ):
        return f"money-lane supported rows are still at 0; {soft_next_action}"
    return default_next_action


def strict_review_next_unlocks(strict_summary: Mapping[str, Any]) -> list[dict[str, Any]]:
    return reconcile_strict_review_next_unlocks(
        strict_summary,
        validation_min_closed=VALIDATION_MIN_CLOSED,
        edge_min_closed=EDGE_MIN_CLOSED,
        promotion_min_closed=PROMOTION_MIN_CLOSED,
    )


def strict_effective_flow_detail(
    strict_summary: Mapping[str, Any],
    strict_rows: Sequence[Mapping[str, Any]],
    *,
    limit: int = 10,
) -> dict[str, Any]:
    return reconcile_strict_effective_flow_detail(
        strict_summary,
        strict_rows,
        benign_classes=BENIGN_STRICT_EFFECTIVE_FLOW_CLASSES,
        limit=limit,
    )


def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    gap_json: Path = GAP_JSON,
    temp_json: Path = TEMP_JSON,
    source_drilldown_json: Path = SOURCE_DRILLDOWN_JSON,
    active_p0_drilldown_json: Path = ACTIVE_P0_DRILLDOWN_JSON,
    city_timing_json: Path = CITY_TIMING_JSON,
    truth_json: Path = TRUTH_JSON,
    attribution_json: Path = ATTRIBUTION_JSON,
    curated_json: Path = CURATED_JSON,
    wide_json: Path = WIDE_JSON,
    money_lane_json: Path = MONEY_LANE_JSON,
    strict_signal_json: Path = STRICT_SIGNAL_JSON,
    soft_support_json: Path = SOFT_SUPPORT_JSON,
    closeout_diagnostic_json: Path = CLOSEOUT_DIAGNOSTIC_JSON,
    missed_opportunity_json: Path = MISSED_OPPORTUNITY_JSON,
    telegram_blocker_json: Path = TELEGRAM_BLOCKER_JSON,
    source_runtime_tail_json: Path = SOURCE_RUNTIME_TAIL_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    paper_payload = read_json(paper_json)
    gap_payload = read_json(gap_json)
    temp_payload = read_json(temp_json)
    source_payload = read_json(source_drilldown_json)
    active_p0_drilldown_payload = read_json(active_p0_drilldown_json)
    city_timing_payload = read_json(city_timing_json)
    truth_payload = read_json(truth_json)
    attribution_payload = read_json(attribution_json)
    curated_payload = read_json(curated_json)
    wide_payload = read_json(wide_json)
    money_lane_payload = read_json(money_lane_json)
    strict_signal_payload = read_json(strict_signal_json)
    soft_support_payload = read_json(soft_support_json)
    closeout_diagnostic_payload = read_json(closeout_diagnostic_json)
    missed_opportunity_payload = read_json(missed_opportunity_json)
    telegram_blocker_payload = read_json(telegram_blocker_json)
    source_runtime_tail_payload = read_json(source_runtime_tail_json)
    telegram_blocker_by_icao = rows_grouped_by_icao(telegram_blocker_payload)

    supported_all, closed_all = supported_rows(
        paper_payload,
        supported_permission=SUPPORTED_PERMISSION,
        closed_outcomes=CLOSED_OUTCOMES,
    )
    money_strategies = money_lane_strategies(
        money_lane_payload,
        fallback_strategies=FALLBACK_MONEY_LANE_STRATEGIES,
    )
    supported, research_supported = filter_rows_by_strategy(supported_all, money_strategies)
    closed = [row for row in supported if str(row.get("paper_outcome") or "") in CLOSED_OUTCOMES]
    research_closed = [row for row in research_supported if str(row.get("paper_outcome") or "") in CLOSED_OUTCOMES]

    wins = sum(1 for row in closed if str(row.get("paper_outcome") or "") == "paper_win")
    losses = sum(1 for row in closed if str(row.get("paper_outcome") or "") == "paper_loss")
    pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4)
    win_rate = ratio(wins, len(closed))

    research_wins = sum(1 for row in research_closed if str(row.get("paper_outcome") or "") == "paper_win")
    research_losses = sum(1 for row in research_closed if str(row.get("paper_outcome") or "") == "paper_loss")
    research_pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in research_closed), 4)
    research_win_rate = ratio(research_wins, len(research_closed))

    by_icao: Counter[str] = Counter(str(row.get("icao") or "").upper() for row in closed if str(row.get("icao") or "").strip())
    by_strategy: Counter[str] = Counter(str(row.get("strategy") or "").strip() for row in closed if str(row.get("strategy") or "").strip())
    top_icao, top_icao_count, top_icao_share = counter_share(by_icao, len(closed))
    top_strategy, top_strategy_count, top_strategy_share = counter_share(by_strategy, len(closed))

    active_p0_drilldown_summary = summary(active_p0_drilldown_payload)
    active_p0_drilldown_rows = rows(active_p0_drilldown_payload)
    drilldown_has_active_p0 = "active_p0_icaos" in active_p0_drilldown_summary
    drilldown_has_p1 = "p1_icaos" in active_p0_drilldown_summary
    active_p0 = sorted(
        summary_icao_list(active_p0_drilldown_summary, "active_p0_icaos")
        if drilldown_has_active_p0
        else {str(item).upper() for item in (summary(gap_payload).get("p0_icaos") or []) if str(item).strip()}
    )
    raw_active_p1 = sorted(
        summary_icao_list(active_p0_drilldown_summary, "p1_icaos")
        if drilldown_has_p1
        else {str(item).upper() for item in (summary(gap_payload).get("p1_icaos") or []) if str(item).strip()}
    )
    strict_s = summary(strict_signal_payload)
    strict_rows = rows(strict_signal_payload)
    strict_effective_flow = strict_effective_flow_detail(strict_s, strict_rows)
    strict_rows_by_icao = rows_by_icao(strict_signal_payload)
    strict_rows_grouped = rows_grouped_by_icao(strict_signal_payload)
    quality_state = build_quality_state(
        gap_payload=gap_payload,
        temp_payload=temp_payload,
        source_payload=source_payload,
        active_p0_drilldown_rows=active_p0_drilldown_rows,
        city_timing_payload=city_timing_payload,
        strict_rows_by_icao=strict_rows_by_icao,
        strict_rows_grouped=strict_rows_grouped,
        money_strategies=money_strategies,
        active_p0=active_p0,
        raw_active_p1=raw_active_p1,
        timing_suppressed_quality_repair_statuses=TIMING_SUPPRESSED_QUALITY_REPAIR_STATUSES,
        non_actionable_timing_suppressed_statuses=NON_ACTIONABLE_TIMING_SUPPRESSED_STATUSES,
        non_actionable_preflip_not_selected=NON_ACTIONABLE_PREFLIP_NOT_SELECTED,
        summary_getter=summary,
    )
    legacy_source_blocked = quality_state["legacy_source_blocked"]
    source_summary = quality_state["source_summary"]
    source_rows_by_icao = quality_state["source_rows_by_icao"]
    source_present = quality_state["source_present"]
    hard_source_repair = quality_state["hard_source_repair"]
    source_blocked = quality_state["source_blocked"]
    legacy_source_only = quality_state["legacy_source_only"]
    legacy_source_block_policy_effect = quality_state["legacy_source_block_policy_effect"]
    source_replay_watch = quality_state["source_replay_watch"]
    background_source_repair = quality_state["background_source_repair"]
    source_gap_downgraded_from_p0 = quality_state["source_gap_downgraded_from_p0"]
    source_gap_downgraded_from_p1 = quality_state["source_gap_downgraded_from_p1"]
    timing_suppressed_p1 = quality_state["timing_suppressed_p1"]
    timing_suppressed_p1_details = quality_state["timing_suppressed_p1_details"]
    historical_timing_suppressed_p0 = quality_state["historical_timing_suppressed_p0"]
    model_quality_only_suppressed_p0 = quality_state["model_quality_only_suppressed_p0"]
    model_quality_only_timing_only_suppressed_p0 = quality_state["model_quality_only_timing_only_suppressed_p0"]
    preflip_not_selected_timing_suppressed_p0 = quality_state["preflip_not_selected_timing_suppressed_p0"]
    active_p0 = quality_state["active_p0"]
    active_p1 = quality_state["active_p1"]
    active_quality_repair_icaos = quality_state["active_quality_repair_icaos"]
    background_quality_repair_icaos = quality_state["background_quality_repair_icaos"]
    active_repairs = quality_state["active_repairs"]
    active_p0_drilldown_live_rows = quality_state["active_p0_drilldown_live_rows"]

    supported_pending = sum(1 for row in supported if str(row.get("paper_outcome") or "") == "paper_pending_truth")
    supported_pending_all = sum(1 for row in supported_all if str(row.get("paper_outcome") or "") == "paper_pending_truth")
    research_pending = sum(1 for row in research_supported if str(row.get("paper_outcome") or "") == "paper_pending_truth")
    distinct_closed_icaos = sorted(by_icao)
    stage = stage_name(
        supported_rows=len(supported),
        closed_rows=len(closed),
        validation_min_closed=VALIDATION_MIN_CLOSED,
        edge_min_closed=EDGE_MIN_CLOSED,
        promotion_min_closed=PROMOTION_MIN_CLOSED,
    )

    quality_ok = not active_p0 and active_repairs <= MAX_ACTIVE_REPAIRS
    validation_ok = (
        len(closed) >= VALIDATION_MIN_CLOSED
        and pnl > 0
        and (win_rate or 0.0) >= MIN_WIN_RATE
        and (top_icao_share or 0.0) <= MAX_VALIDATION_TOP_ICAO_SHARE
    )
    edge_ok = (
        len(closed) >= EDGE_MIN_CLOSED
        and pnl > 0
        and (win_rate or 0.0) >= MIN_WIN_RATE
        and (top_icao_share or 0.0) <= MAX_EDGE_TOP_ICAO_SHARE
        and len(distinct_closed_icaos) >= MIN_EDGE_DISTINCT_ICAOS
    )
    promotion_ok = (
        len(closed) >= PROMOTION_MIN_CLOSED
        and pnl > 0
        and (win_rate or 0.0) >= MIN_WIN_RATE
        and (top_icao_share or 0.0) <= MAX_PROMOTION_TOP_ICAO_SHARE
        and len(distinct_closed_icaos) >= MIN_PROMOTION_DISTINCT_ICAOS
    )

    if not quality_ok:
        verdict = "hold_quality_repairs"
        next_action = "stabilize quality layer before judging edge"
    elif not supported:
        verdict = "wait_supported_rows"
        next_action = "collect first money-lane supported paper row before closeout validation"
    elif len(closed) < VALIDATION_MIN_CLOSED:
        verdict = "wait_more_supported_closes"
        next_action = "collect first validation sample of supported closed paper trades"
    elif len(closed) < EDGE_MIN_CLOSED:
        verdict = "validation_pass_so_far" if validation_ok else "validation_fail_stop"
        next_action = (
            "continue current lane and accumulate toward edge window"
            if validation_ok
            else "stop expanding this lane until supported paper closes turn positive"
        )
    elif len(closed) < PROMOTION_MIN_CLOSED:
        verdict = "edge_pass_so_far" if edge_ok else "edge_fail_stop"
        next_action = (
            "hold policy steady and accumulate toward promotion review"
            if edge_ok
            else "cut or redesign this lane; edge is not holding in supported closes"
        )
    else:
        verdict = "promotion_review_ready" if promotion_ok else "promotion_fail_stop"
        next_action = (
            "prepare explicit live review checklist"
            if promotion_ok
            else "do not promote; supported lane still lacks durable edge"
        )

    money_lane_watchlist = current_money_lane_watchlist(
        strict_rows,
        money_strategies,
        telegram_blocker_by_icao,
        source_rows_by_icao,
        limit=CURRENT_MONEY_LANE_WATCH_LIMIT,
    )
    current_money_lane_watch_focus = build_current_money_lane_watch_focus(money_lane_watchlist)
    watch_summary = summarize_money_lane_watch(
        money_lane_watchlist=money_lane_watchlist,
        current_money_lane_watch_focus=current_money_lane_watch_focus,
        source_gap_downgraded_from_p0=source_gap_downgraded_from_p0,
        source_gap_downgraded_from_p1=source_gap_downgraded_from_p1,
        source_replay_watch=source_replay_watch,
        background_quality_repair_icaos=background_quality_repair_icaos,
        strict_active_effective_flow_icaos=strict_effective_flow["strict_active_effective_flow_icaos"],
    )
    watch_summary = {
        **watch_summary,
        "post_timing_repair_icaos": sorted(
            {
                str(item.get("icao") or "").strip().upper()
                for item in current_money_lane_watch_focus
                if str(item.get("control_primary_blocker_class") or "") in {
                    "timing_preheat_wait",
                    "timing_waiting_near_peak_confirmation",
                }
                if str(item.get("post_timing_primary_blocker_class") or "") not in {
                    "",
                    "pure_timing_wait",
                    "source_policy_shadow_wait_after_window",
                }
                and str(item.get("icao") or "").strip()
            }
        ),
    }
    current_primary_counts = watch_summary["current_primary_counts"]
    current_detail_counts = watch_summary["current_detail_counts"]
    model_quality_only_current_icaos = watch_summary["model_quality_only_current_icaos"]
    model_quality_only_current_primary_counts = watch_summary["model_quality_only_current_primary_counts"]
    model_quality_only_current_detail_counts = watch_summary["model_quality_only_current_detail_counts"]
    model_quality_only_upstream_current_icaos = watch_summary["model_quality_only_upstream_current_icaos"]
    model_quality_only_suppressed_current_icaos = watch_summary["model_quality_only_suppressed_current_icaos"]
    model_quality_only_suppressed_override_reason_counts = watch_summary[
        "model_quality_only_suppressed_override_reason_counts"
    ]
    source_first_strategy_without_bucket_icaos = watch_summary["source_first_strategy_without_bucket_icaos"]
    source_first_strategy_without_bucket_primary_counts = watch_summary[
        "source_first_strategy_without_bucket_primary_counts"
    ]
    model_quality_only_suppressed_post_timing_icaos = watch_summary[
        "model_quality_only_suppressed_post_timing_icaos"
    ]
    post_timing_watch_focus = watch_summary["post_timing_watch_focus"]
    post_timing_primary_counts = watch_summary["post_timing_primary_counts"]
    post_timing_secondary_blocker_counts = watch_summary["post_timing_secondary_blocker_counts"]
    post_timing_secondary_blocker_set_counts = watch_summary["post_timing_secondary_blocker_set_counts"]
    post_timing_repair_icaos = watch_summary["post_timing_repair_icaos"]
    model_quality_only_watch_icaos = watch_summary["model_quality_only_watch_icaos"]
    model_quality_only_post_timing_primary_counts = watch_summary["model_quality_only_post_timing_primary_counts"]
    model_quality_only_suppressed_post_timing_primary_counts = watch_summary[
        "model_quality_only_suppressed_post_timing_primary_counts"
    ]
    strategy_not_selected_deferred_repair_icaos = watch_summary["strategy_not_selected_deferred_repair_icaos"]
    strategy_not_selected_deferred_repair_counts = watch_summary["strategy_not_selected_deferred_repair_counts"]
    pure_timing_wait_icaos = watch_summary["pure_timing_wait_icaos"]
    money_lane_watch_zero_reason = watch_summary["money_lane_watch_zero_reason"]
    money_lane_watch_zero_upstream_icaos = watch_summary["money_lane_watch_zero_upstream_icaos"]
    money_lane_watch_zero_next_action = watch_summary["money_lane_watch_zero_next_action"]
    active_p0_by_lane = dict(
        Counter(str(row.get("diagnostic_lane") or "unknown") for row in active_p0_drilldown_live_rows)
    )
    active_p0_top_repairs = [
        {
            "icao": str(row.get("icao") or "").strip().upper(),
            "lane": row.get("diagnostic_lane"),
            "next_repair": row.get("next_repair"),
            "severity": row.get("severity"),
        }
        for row in active_p0_drilldown_live_rows[:10]
    ]

    control_rows = [
        check_row(
            check="quality_repairs_clear",
            current={
                "active_p0": active_p0,
                "active_p1": active_p1,
                "source_blocked": source_blocked,
                "background_source_repairs": background_source_repair,
                "source_replay_watch": source_replay_watch,
                "source_downgraded_from_p1": source_gap_downgraded_from_p1,
                "timing_suppressed_p1": timing_suppressed_p1,
                "timing_suppressed_p1_details": timing_suppressed_p1_details,
                "background_quality_repairs": background_quality_repair_icaos,
                "legacy_source_only": legacy_source_only,
                "legacy_source_block_policy_effect": legacy_source_block_policy_effect,
                "distinct_quality_repair_icaos": active_quality_repair_icaos,
            },
            threshold=f"active repairs <= {MAX_ACTIVE_REPAIRS}",
            status="pass" if quality_ok else "fail",
            note="P0 always holds. Source drilldown active-lane blockers count as active; source replay/watch and timing-suppressed P1 rows stay visible as background repairs without blocking current go/no-go.",
        ),
        check_row(
            check="supported_closed_rows",
            current=len(closed),
            threshold=f"validation={VALIDATION_MIN_CLOSED}, edge={EDGE_MIN_CLOSED}, promotion={PROMOTION_MIN_CLOSED}",
            status=(
                "pass"
                if len(closed) >= PROMOTION_MIN_CLOSED
                else "track"
                if len(closed) >= VALIDATION_MIN_CLOSED
                else "wait"
            ),
            note="This is the money-lane count only: current supported rows filtered to strategies that survived strategy_money_lane_board.",
        ),
        check_row(
            check="counter_reconciliation",
            current=counter_reconciliation_detail(
                money_supported_rows=len(supported),
                money_closed_rows=len(closed),
                all_supported_rows=len(supported_all),
                all_closed_rows=len(closed_all),
                research_supported_rows=len(research_supported),
                research_closed_rows=len(research_closed),
                strict_summary=summary(strict_signal_payload),
                soft_summary=summary(soft_support_payload),
                closeout_summary=summary(closeout_diagnostic_payload),
            ),
            threshold="money-lane closed rows are separate from research/soft/strict-review closeout",
            status="track",
            note="Explains why closeout boards may show closed rows while go/no-go still waits for money-lane supported rows.",
        ),
        check_row(
            check="supported_pnl_positive",
            current=pnl,
            threshold="> 0",
            status="pass" if pnl > 0 else "fail" if len(closed) >= VALIDATION_MIN_CLOSED else "wait",
            note="Use only money-lane supported closed rows from weather_brain_paper_trade_simulator.",
        ),
        check_row(
            check="supported_win_rate",
            current=win_rate,
            threshold=f">= {MIN_WIN_RATE:.2f}",
            status="pass" if (win_rate or 0.0) >= MIN_WIN_RATE and len(closed) >= VALIDATION_MIN_CLOSED else "fail" if len(closed) >= VALIDATION_MIN_CLOSED else "wait",
            note="A small sample can still be noisy, so this gates validation/edge windows, not the initial wait phase.",
        ),
        check_row(
            check="top_icao_concentration",
            current={"icao": top_icao, "closed_rows": top_icao_count, "share": top_icao_share},
            threshold=f"validation<={MAX_VALIDATION_TOP_ICAO_SHARE:.2f}, edge<={MAX_EDGE_TOP_ICAO_SHARE:.2f}, promotion<={MAX_PROMOTION_TOP_ICAO_SHARE:.2f}",
            status=(
                "pass"
                if len(closed) >= PROMOTION_MIN_CLOSED and (top_icao_share or 0.0) <= MAX_PROMOTION_TOP_ICAO_SHARE
                else "pass"
                if len(closed) >= EDGE_MIN_CLOSED and (top_icao_share or 0.0) <= MAX_EDGE_TOP_ICAO_SHARE
                else "pass"
                if len(closed) >= VALIDATION_MIN_CLOSED and (top_icao_share or 0.0) <= MAX_VALIDATION_TOP_ICAO_SHARE
                else "fail"
                if len(closed) >= VALIDATION_MIN_CLOSED
                else "wait"
            ),
            note="If one city dominates all wins, we treat the lane as fragile.",
        ),
        check_row(
            check="distinct_closed_icaos",
            current=len(distinct_closed_icaos),
            threshold=f"edge>={MIN_EDGE_DISTINCT_ICAOS}, promotion>={MIN_PROMOTION_DISTINCT_ICAOS}",
            status=(
                "pass"
                if len(closed) >= PROMOTION_MIN_CLOSED and len(distinct_closed_icaos) >= MIN_PROMOTION_DISTINCT_ICAOS
                else "pass"
                if len(closed) >= EDGE_MIN_CLOSED and len(distinct_closed_icaos) >= MIN_EDGE_DISTINCT_ICAOS
                else "track"
                if len(closed) >= VALIDATION_MIN_CLOSED
                else "wait"
            ),
            note="We want more than one city carrying the result before any promotion review.",
        ),
        check_row(
            check="strict_effective_flow",
            current={
                "status": strict_effective_flow["strict_effective_flow_status"],
                "classes": strict_effective_flow["strict_effective_flow_blocker_classes"],
                "active_classes": strict_effective_flow["strict_active_effective_flow_blocker_classes"],
                "active_repair_classes": strict_effective_flow["strict_active_effective_flow_repair_classes"],
                "active_icaos": strict_effective_flow["strict_active_effective_flow_icaos"],
            },
            threshold="active effective blockers empty unless strict candidate is available",
            status=(
                "pass"
                if strict_effective_flow["strict_effective_flow_status"]
                in {"timing_or_historical_only", "strict_candidate_available"}
                else "track"
                if strict_effective_flow["strict_effective_flow_status"] == "active_flow_repair_needed"
                else "wait"
            ),
            note=strict_effective_flow["strict_effective_flow_next_action"],
        ),
    ]

    attr_s = summary(attribution_payload)
    curated_s = summary(curated_payload)
    wide_s = summary(wide_payload)
    truth_s = summary(truth_payload)
    soft_s = summary(soft_support_payload)
    closeout_s = summary(closeout_diagnostic_payload)
    missed_s = summary(missed_opportunity_payload)
    strict_unlocks = strict_review_next_unlocks(strict_s)
    strict_empty_reason = strict_lane_empty_reason(supported_count=len(supported), strict_summary=strict_s)
    if verdict == "wait_supported_rows" and not supported:
        next_action = refine_wait_supported_rows_next_action(
            next_action,
            soft_s,
            summary(source_runtime_tail_payload),
            strict_effective_flow,
            strict_s,
        )
    if (
        verdict == "wait_more_supported_closes"
        and len(closed) == 0
        and safe_int(closeout_s.get("untrusted_price_not_scored_rows")) > 0
    ):
        next_action = (
            "supported row exists but is not scoreable because its entry price is untrusted; "
            "require trusted paper entry price before counting supported PnL"
        )
    counter_reconciliation = counter_reconciliation_detail(
        money_supported_rows=len(supported),
        money_closed_rows=len(closed),
        all_supported_rows=len(supported_all),
        all_closed_rows=len(closed_all),
        research_supported_rows=len(research_supported),
        research_closed_rows=len(research_closed),
        strict_summary=strict_s,
        soft_summary=soft_s,
        closeout_summary=closeout_s,
    )

    summary_map = build_summary_map(
        stage=stage,
        verdict=verdict,
        next_action=next_action,
        active_p0=active_p0,
        active_p1=active_p1,
        raw_active_p1=raw_active_p1,
        source_blocked=source_blocked,
        legacy_source_blocked=legacy_source_blocked,
        legacy_source_only=legacy_source_only,
        legacy_source_block_policy_effect=legacy_source_block_policy_effect,
        source_present=source_present,
        background_source_repair=background_source_repair,
        source_replay_watch=source_replay_watch,
        source_gap_downgraded_from_p0=source_gap_downgraded_from_p0,
        source_gap_downgraded_from_p1=source_gap_downgraded_from_p1,
        historical_timing_suppressed_p0=historical_timing_suppressed_p0,
        model_quality_only_suppressed_p0=model_quality_only_suppressed_p0,
        model_quality_only_timing_only_suppressed_p0=model_quality_only_timing_only_suppressed_p0,
        preflip_not_selected_timing_suppressed_p0=preflip_not_selected_timing_suppressed_p0,
        timing_suppressed_p1=timing_suppressed_p1,
        timing_suppressed_p1_details=timing_suppressed_p1_details,
        hard_source_repair=hard_source_repair,
        background_quality_repair_icaos=background_quality_repair_icaos,
        active_quality_repair_icaos=active_quality_repair_icaos,
        active_repairs=active_repairs,
        supported_count=len(supported),
        closed_count=len(closed),
        supported_pending=supported_pending,
        wins=wins,
        losses=losses,
        win_rate=win_rate,
        pnl=pnl,
        supported_all_count=len(supported_all),
        closed_all_count=len(closed_all),
        supported_pending_all=supported_pending_all,
        money_strategies=money_strategies,
        strategy_counts_all=strategy_counts(supported_all),
        money_supported_strategy_counts=strategy_counts(supported),
        research_supported_strategy_counts=strategy_counts(research_supported),
        research_supported_closed_strategy_counts=strategy_counts(research_closed),
        counter_reconciliation=counter_reconciliation,
        research_supported=research_supported,
        research_supported_closed_details=research_supported_details(research_closed),
        strict_empty_reason=strict_empty_reason,
        strict_summary=strict_s,
        strict_effective_flow=strict_effective_flow,
        money_lane_watchlist=money_lane_watchlist,
        current_money_lane_watch_focus=current_money_lane_watch_focus,
        watch_summary=watch_summary,
        active_p0_by_lane=active_p0_by_lane,
        active_p0_top_repairs=active_p0_top_repairs,
        closeout_summary=closeout_s,
        soft_summary=soft_s,
        strict_unlocks=strict_unlocks,
        missed_summary=missed_s,
        research_supported_count=len(research_supported),
        research_closed_count=len(research_closed),
        research_pending=research_pending,
        research_wins=research_wins,
        research_losses=research_losses,
        research_win_rate=research_win_rate,
        research_pnl=research_pnl,
        distinct_closed_icaos=distinct_closed_icaos,
        top_icao=top_icao,
        top_icao_share=top_icao_share,
        top_strategy=top_strategy,
        top_strategy_share=top_strategy_share,
        wide_summary=wide_s,
        attribution_summary=attr_s,
        curated_summary=curated_s,
        truth_summary=truth_s,
    )

    compatibility_aliases = build_compatibility_aliases(summary_map)

    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_go_no_go_control_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "money_allowed_by_this_report": False,
        "summary": summary_map,
        **compatibility_aliases,
        "rows": control_rows,
        "source_paths": {
            "paper_json": str(paper_json),
            "gap_json": str(gap_json),
            "temp_json": str(temp_json),
            "source_drilldown_json": str(source_drilldown_json),
            "active_p0_drilldown_json": str(active_p0_drilldown_json),
            "city_timing_json": str(city_timing_json),
            "truth_json": str(truth_json),
            "attribution_json": str(attribution_json),
            "curated_json": str(curated_json),
            "wide_json": str(wide_json),
            "money_lane_json": str(money_lane_json),
            "strict_signal_json": str(strict_signal_json),
            "soft_support_json": str(soft_support_json),
            "closeout_diagnostic_json": str(closeout_diagnostic_json),
            "missed_opportunity_json": str(missed_opportunity_json),
        },
    }


def write_outputs(payload: Mapping[str, Any]) -> None:
    write_go_no_go_outputs(
        payload,
        output_json=OUTPUT_JSON,
        output_md=OUTPUT_MD,
        output_csv=OUTPUT_CSV,
        csv_fields=CSV_FIELDS,
    )


def run_weather_brain_go_no_go_control_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_go_no_go_control_board()
    s = payload["summary"]
    line = (
        "weather_brain_go_no_go_control_board "
        f"stage={s['stage']} verdict={s['go_no_go_verdict']} "
        f"closed={s['supported_closed_rows']} pnl={s['supported_pnl_usd']}"
    )
    if (
        s.get("supported_closed_rows") in (0, 0.0)
        and s.get("research_supported_closed_rows") not in (None, 0, 0.0)
    ):
        line += (
            f" research_closed={s['research_supported_closed_rows']} "
            f"reconciliation={s['counter_reconciliation_status']}"
        )
    print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
