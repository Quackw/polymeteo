#!/usr/bin/env python3
"""Go/no-go control board for the current weather-brain paper lane.

This report is intentionally narrow. It answers one operator question:

Does the current weather-brain-supported paper lane justify continuing toward
money review, or should we stop and cut the path?

It joins current quality state with the supported paper-trade lane and keeps
the answer in one place instead of spreading it across multiple boards.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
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
    source_drilldown_present,
    source_gap_icaos,
    stage_name,
    summary_icao_list,
    timing_suppressed_quality_repair_detail,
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


def rows_grouped_by_icao(payload: Mapping[str, Any]) -> dict[str, list[Mapping[str, Any]]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            grouped[icao].append(row)
    return grouped


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any, default: int = 0) -> int:
    parsed = safe_float(value)
    return int(parsed) if parsed is not None else default


def ratio(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def supported_rows(payload: Mapping[str, Any]) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]]]:
    supported = [row for row in rows(payload) if str(row.get("paper_permission") or "") == SUPPORTED_PERMISSION]
    closed = [row for row in supported if str(row.get("paper_outcome") or "") in CLOSED_OUTCOMES]
    return supported, closed


def refine_wait_supported_rows_next_action(
    default_next_action: str,
    soft_summary: Mapping[str, Any],
) -> str:
    soft_next_action = str(soft_summary.get("next_action") or "").strip()
    if not soft_next_action:
        return default_next_action
    live_repair_focus_rows = safe_int(soft_summary.get("upstream_money_lane_current_live_repair_focus_rows"))
    repair_focus_rows = safe_int(soft_summary.get("upstream_money_lane_current_repair_focus_rows"))
    post_window_rows = safe_int(soft_summary.get("upstream_money_lane_post_window_repair_focus_rows"))
    source_shadow_rows = safe_int(soft_summary.get("upstream_money_lane_source_shadowed_quality_focus_rows"))
    if (
        live_repair_focus_rows > 0
        or repair_focus_rows > 0
        or post_window_rows > 0
        or source_shadow_rows > 0
    ):
        return f"money-lane supported rows are still at 0; {soft_next_action}"
    return default_next_action


def money_lane_strategies(payload: Mapping[str, Any]) -> set[str]:
    summary_map = summary(payload)
    strategies = {
        str(item).strip()
        for item in (summary_map.get("money_candidate_strategies") or [])
        if str(item).strip()
    }
    return strategies or set(FALLBACK_MONEY_LANE_STRATEGIES)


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
    telegram_blocker_by_icao = rows_grouped_by_icao(telegram_blocker_payload)

    supported_all, closed_all = supported_rows(paper_payload)
    money_strategies = money_lane_strategies(money_lane_payload)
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
    legacy_source_blocked = sorted(
        {str(item).upper() for item in (summary(temp_payload).get("source_blocked_icaos") or []) if str(item).strip()}
    )
    source_summary = summary(source_payload)
    source_rows_by_icao = rows_by_icao(source_payload)
    source_present = source_drilldown_present(source_payload)
    hard_source_repair = sorted(
        summary_icao_list(
            source_summary,
            "hard_source_repair_icaos",
            "active_hard_source_repair_icaos",
            "background_hard_source_repair_icaos",
        )
        | {
            icao
            for icao, row in source_rows_by_icao.items()
            if bool(row.get("source_hard_repair_required"))
        }
    )
    active_lane_source_blocked = sorted(
        summary_icao_list(source_summary, "active_lane_source_blocker_icaos", "active_hard_source_repair_icaos")
        | {
            icao
            for icao, row in source_rows_by_icao.items()
            if str(row.get("source_alert_scope") or "") == "active_lane_source_blocker"
            or (
                bool(row.get("source_hard_repair_required"))
                and bool(row.get("active_lane_exposure"))
            )
        }
    )
    if source_present:
        source_blocked = active_lane_source_blocked
    else:
        source_blocked = legacy_source_blocked
    legacy_source_only = (
        sorted(set(legacy_source_blocked) - set(source_blocked) - set(hard_source_repair))
        if source_present
        else []
    )
    legacy_source_block_policy_effect = (
        "diagnostic_only_ignored_for_active_repairs_when_source_drilldown_present"
        if source_present
        else "fallback_active_source_blocker_when_source_drilldown_missing"
    )
    source_replay_watch = sorted(
        (
            summary_icao_list(source_summary, "source_watch_or_timing_icaos")
            | {
                icao
                for icao, row in source_rows_by_icao.items()
                if str(row.get("current_flow_block_type") or "") in {
                    "source_context_replay",
                    "regime_replay_with_timing_context",
                    "bootstrap_or_watch",
                    "closeout_replay",
                    "timing_or_truth_wait",
                }
            }
        )
        | {
            icao
            for icao, row in source_rows_by_icao.items()
            if not row.get("source_hard_repair_required")
            and str(row.get("source_alert_scope") or "") == "watch_or_advisory_no_hard_source"
            and str(row.get("source_replay_priority") or "") in {"P2", "watch"}
        }
    )
    background_source_repair = sorted(
        {
            icao
            for icao, row in source_rows_by_icao.items()
            if str(row.get("current_flow_block_type") or "") == "hard_source_background_repair"
        }
    )
    background_source_repair = sorted(
        (set(hard_source_repair) | set(background_source_repair)) - set(source_blocked)
    )
    source_replay_watch = sorted(set(source_replay_watch) - set(background_source_repair) - set(source_blocked))
    no_current_exposure_source_watch = {
        icao
        for icao, row in source_rows_by_icao.items()
        if icao in source_replay_watch
        and not bool(row.get("source_hard_repair_required"))
        and not bool(row.get("active_lane_exposure"))
        and str(row.get("current_lane_exposure_state") or "") in {"", "no_current_lane_exposure"}
        and str(row.get("source_alert_scope") or "") == "watch_or_advisory_no_hard_source"
    }
    source_gap_downgraded_from_p0 = sorted(
        set(active_p0) & source_gap_icaos(gap_payload) & (set(background_source_repair) | no_current_exposure_source_watch)
    )
    source_gap_downgraded_from_p1 = sorted(set(raw_active_p1) & source_gap_icaos(gap_payload) & set(source_replay_watch))
    timing_suppressed_p1, timing_suppressed_p1_details = timing_suppressed_quality_repair_detail(
        raw_active_p1,
        city_timing_payload,
        timing_suppressed_quality_repair_statuses=TIMING_SUPPRESSED_QUALITY_REPAIR_STATUSES,
    )
    active_p0 = sorted(set(active_p0) - set(source_gap_downgraded_from_p0))
    active_p1 = sorted(set(raw_active_p1) - set(source_gap_downgraded_from_p1) - set(timing_suppressed_p1))
    strict_s = summary(strict_signal_payload)
    strict_rows = rows(strict_signal_payload)
    strict_effective_flow = strict_effective_flow_detail(strict_s, strict_rows)
    strict_rows_by_icao = rows_by_icao(strict_signal_payload)
    strict_rows_grouped = rows_grouped_by_icao(strict_signal_payload)
    city_timing_by_icao = rows_by_icao(city_timing_payload)
    historical_timing_suppressed_p0 = sorted(
        {
            icao
            for icao in active_p0
            if str((strict_rows_by_icao.get(icao, {}) or {}).get("effective_flow_blocker_class") or "")
            == "historical_local_date"
            and str(
                (strict_rows_by_icao.get(icao, {}) or {}).get("city_timing_status")
                or (city_timing_by_icao.get(icao, {}) or {}).get("timing_status")
                or ""
            )
            in TIMING_SUPPRESSED_QUALITY_REPAIR_STATUSES
        }
    )
    active_p0_drilldown_live_by_icao: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in active_p0_drilldown_rows:
        if str(row.get("severity") or "").upper() != "P0":
            continue
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            active_p0_drilldown_live_by_icao[icao].append(row)

    model_quality_only_suppressed_p0 = sorted(
        {
            icao
            for icao in active_p0
            if any(
                bool(row.get("model_quality_only"))
                and not bool(row.get("strategy_inputs_used"))
                and not bool(row.get("market_inputs_used"))
                for row in active_p0_drilldown_live_by_icao.get(icao, [])
            )
            and not any(
                str(row.get("strategy") or "").strip() in money_strategies
                or bool(row.get("strict_paper_signal_candidate"))
                for row in strict_rows_grouped.get(icao, [])
            )
        }
    )
    preflip_not_selected_timing_suppressed_p0 = sorted(
        {
            icao
            for icao in active_p0
            if any(
                (
                    str(row.get("effective_flow_blocker_class") or "") == NON_ACTIONABLE_PREFLIP_NOT_SELECTED
                    or str(row.get("price_context_repair_class") or "")
                    == "strategy_not_selected_by_preflip_alignment"
                    or str(row.get("timing_allowed_failure_class") or "")
                    == "strategy_not_selected_by_preflip_alignment"
                )
                and str(
                    row.get("city_timing_status")
                    or (city_timing_by_icao.get(icao, {}) or {}).get("timing_status")
                    or ""
                )
                in NON_ACTIONABLE_TIMING_SUPPRESSED_STATUSES
                for row in strict_rows_grouped.get(icao, [])
            )
        }
    )
    active_p0 = sorted(
        set(active_p0)
        - set(historical_timing_suppressed_p0)
        - set(model_quality_only_suppressed_p0)
        - set(preflip_not_selected_timing_suppressed_p0)
    )
    active_quality_repair_icaos = sorted(set(active_p0) | set(active_p1) | set(source_blocked))
    background_quality_repair_icaos = sorted(
        set(background_source_repair)
        | set(source_gap_downgraded_from_p0)
        | set(source_gap_downgraded_from_p1)
        | set(timing_suppressed_p1)
        | set(historical_timing_suppressed_p0)
        | set(model_quality_only_suppressed_p0)
        | set(preflip_not_selected_timing_suppressed_p0)
    )
    active_repairs = len(active_quality_repair_icaos)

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
    current_money_lane_watch_focus = [
        {
            "icao": str(item.get("icao") or "").strip().upper(),
            "strategy": item.get("strategy"),
            "local_date": item.get("local_date"),
            "control_primary_blocker_class": item.get("control_primary_blocker_class"),
            "control_primary_next_action": item.get("control_primary_next_action"),
            "control_secondary_blockers": item.get("control_secondary_blockers"),
            "post_timing_primary_blocker_class": item.get("post_timing_primary_blocker_class"),
            "post_timing_primary_next_action": item.get("post_timing_primary_next_action"),
            "post_timing_secondary_blockers": item.get("post_timing_secondary_blockers"),
            **(
                {
                    "post_timing_deferred_repair_class": item.get("post_timing_deferred_repair_class"),
                    "post_timing_deferred_repair_next_action": item.get("post_timing_deferred_repair_next_action"),
                }
                if str(item.get("post_timing_deferred_repair_class") or "").strip()
                else {}
            ),
        }
        for item in money_lane_watchlist
    ]

    def current_detail_class(item: Mapping[str, Any]) -> str:
        control_class = str(item.get("control_primary_blocker_class") or "unknown")
        if control_class == "strict_review_gate_block":
            return (
                str(item.get("timing_allowed_failure_class") or "").strip()
                or str(item.get("timing_allowed_core_repair_class") or "").strip()
                or control_class
            )
        return control_class

    current_primary_counts = dict(
        Counter(str(item.get("control_primary_blocker_class") or "unknown") for item in current_money_lane_watch_focus)
    )
    current_detail_counts = dict(Counter(current_detail_class(item) for item in money_lane_watchlist))
    model_quality_only_current_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in money_lane_watchlist
            if bool(item.get("telegram_model_quality_only")) and str(item.get("icao") or "").strip()
        }
    )
    model_quality_only_current_primary_counts = dict(
        Counter(
            str(item.get("control_primary_blocker_class") or "unknown")
            for item in money_lane_watchlist
            if bool(item.get("telegram_model_quality_only"))
        )
    )
    model_quality_only_current_detail_counts = dict(
        Counter(
            current_detail_class(item)
            for item in money_lane_watchlist
            if bool(item.get("telegram_model_quality_only"))
        )
    )
    model_quality_only_upstream_current_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in money_lane_watchlist
            if bool(item.get("telegram_model_quality_only_upstream")) and str(item.get("icao") or "").strip()
        }
    )
    model_quality_only_suppressed_current_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in money_lane_watchlist
            if bool(item.get("telegram_model_quality_only_upstream"))
            and not bool(item.get("telegram_model_quality_only"))
            and str(item.get("icao") or "").strip()
        }
    )
    model_quality_only_suppressed_override_reason_counts = dict(
        Counter(
            str(item.get("telegram_model_quality_only_override_reason") or "unknown")
            for item in money_lane_watchlist
            if bool(item.get("telegram_model_quality_only_upstream"))
            and not bool(item.get("telegram_model_quality_only"))
        )
    )
    source_first_strategy_without_bucket_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in money_lane_watchlist
            if bool(item.get("source_first_strategy_without_bucket"))
            and str(item.get("icao") or "").strip()
        }
    )
    source_first_strategy_without_bucket_primary_counts = dict(
        Counter(
            str(item.get("control_primary_blocker_class") or "unknown")
            for item in money_lane_watchlist
            if bool(item.get("source_first_strategy_without_bucket"))
        )
    )
    model_quality_only_suppressed_post_timing_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in money_lane_watchlist
            if str(item.get("control_primary_blocker_class") or "") in {
                "timing_preheat_wait",
                "timing_waiting_near_peak_confirmation",
            }
            if bool(item.get("telegram_model_quality_only_upstream"))
            and not bool(item.get("telegram_model_quality_only"))
            and str(item.get("icao") or "").strip()
        }
    )
    post_timing_watch_focus = [
        item
        for item in current_money_lane_watch_focus
        if str(item.get("control_primary_blocker_class") or "") in {
            "timing_preheat_wait",
            "timing_waiting_near_peak_confirmation",
        }
    ]
    post_timing_primary_counts = dict(
        Counter(str(item.get("post_timing_primary_blocker_class") or "unknown") for item in post_timing_watch_focus)
    )
    post_timing_secondary_blocker_counts = dict(
        Counter(
            str(blocker)
            for item in post_timing_watch_focus
            for blocker in (item.get("post_timing_secondary_blockers") or [])
            if str(blocker)
        )
    )
    post_timing_secondary_blocker_set_counts = dict(
        Counter(
            "|".join(str(blocker) for blocker in (item.get("post_timing_secondary_blockers") or []))
            for item in post_timing_watch_focus
            if item.get("post_timing_secondary_blockers")
        )
    )
    post_timing_repair_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in post_timing_watch_focus
            if str(item.get("post_timing_primary_blocker_class") or "") not in {"", "pure_timing_wait"}
            and str(item.get("icao") or "").strip()
        }
    )
    model_quality_only_watch_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in money_lane_watchlist
            if str(item.get("control_primary_blocker_class") or "") in {
                "timing_preheat_wait",
                "timing_waiting_near_peak_confirmation",
            }
            if bool(item.get("telegram_model_quality_only")) and str(item.get("icao") or "").strip()
        }
    )
    model_quality_only_post_timing_primary_counts = dict(
        Counter(
            str(item.get("post_timing_primary_blocker_class") or "unknown")
            for item in money_lane_watchlist
            if str(item.get("control_primary_blocker_class") or "") in {
                "timing_preheat_wait",
                "timing_waiting_near_peak_confirmation",
            }
            if bool(item.get("telegram_model_quality_only"))
        )
    )
    model_quality_only_suppressed_post_timing_primary_counts = dict(
        Counter(
            str(item.get("post_timing_primary_blocker_class") or "unknown")
            for item in money_lane_watchlist
            if str(item.get("control_primary_blocker_class") or "") in {
                "timing_preheat_wait",
                "timing_waiting_near_peak_confirmation",
            }
            if bool(item.get("telegram_model_quality_only_upstream"))
            and not bool(item.get("telegram_model_quality_only"))
        )
    )
    strategy_not_selected_deferred_repair_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in money_lane_watchlist
            if str(item.get("post_timing_primary_blocker_class") or "")
            == "strategy_not_selected_by_preflip_alignment"
            if str(item.get("post_timing_deferred_repair_class") or "").strip()
            and str(item.get("icao") or "").strip()
        }
    )
    strategy_not_selected_deferred_repair_counts = dict(
        Counter(
            str(item.get("post_timing_deferred_repair_class") or "unknown")
            for item in money_lane_watchlist
            if str(item.get("post_timing_primary_blocker_class") or "")
            == "strategy_not_selected_by_preflip_alignment"
            if str(item.get("post_timing_deferred_repair_class") or "").strip()
        )
    )
    pure_timing_wait_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in post_timing_watch_focus
            if str(item.get("post_timing_primary_blocker_class") or "") == "pure_timing_wait"
            and str(item.get("icao") or "").strip()
        }
    )
    money_lane_watch_zero_reason: str | None = None
    money_lane_watch_zero_upstream_icaos: list[str] = []
    money_lane_watch_zero_next_action: str | None = None
    if not money_lane_watchlist:
        downgraded_source_watch = sorted(set(source_gap_downgraded_from_p0) | set(source_gap_downgraded_from_p1))
        if downgraded_source_watch:
            money_lane_watch_zero_reason = "upstream_source_replay_watch_before_strict_row"
            money_lane_watch_zero_upstream_icaos = downgraded_source_watch
            money_lane_watch_zero_next_action = (
                "repair source replay and candidate-bucket formation before expecting strict current money-lane watch rows"
            )
        elif source_replay_watch:
            money_lane_watch_zero_reason = "upstream_source_replay_watch_before_strict_row"
            money_lane_watch_zero_upstream_icaos = list(source_replay_watch)
            money_lane_watch_zero_next_action = (
                "repair source replay and candidate-bucket formation before expecting strict current money-lane watch rows"
            )
        elif background_quality_repair_icaos:
            money_lane_watch_zero_reason = "background_quality_repairs_before_current_money_lane_watch"
            money_lane_watch_zero_upstream_icaos = list(background_quality_repair_icaos)
            money_lane_watch_zero_next_action = (
                "clear background quality repairs or wait for a fresh local entry window before expecting current money-lane watch rows"
            )
        elif strict_effective_flow["strict_active_effective_flow_icaos"]:
            money_lane_watch_zero_reason = "active_strict_effective_flow_repairs_before_current_money_lane_watch"
            money_lane_watch_zero_upstream_icaos = list(strict_effective_flow["strict_active_effective_flow_icaos"])
            money_lane_watch_zero_next_action = (
                "repair active strict flow blockers before expecting current money-lane watch rows"
            )
        else:
            money_lane_watch_zero_reason = "no_current_money_lane_watch_rows"
            money_lane_watch_zero_next_action = (
                "wait for a fresh strict/watch-capable money-lane row or rebuild upstream boards if this remains empty unexpectedly"
            )
    active_p0_drilldown_live_rows = [
        row
        for row in active_p0_drilldown_rows
        if str(row.get("severity") or "").upper() == "P0"
        and str(row.get("icao") or "").strip().upper() in set(active_p0)
    ]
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
        next_action = refine_wait_supported_rows_next_action(next_action, soft_s)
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

    summary_map = {
        "stage": stage,
        "go_no_go_stage": stage,
        "go_no_go_verdict": verdict,
        "next_action": next_action,
        "active_p0_icaos": active_p0,
        "active_p1_icaos": active_p1,
        "raw_active_p1_icaos": raw_active_p1,
        "source_blocked_icaos": source_blocked,
        "legacy_source_blocked_icaos": legacy_source_blocked,
        "legacy_source_only_icaos": legacy_source_only,
        "legacy_source_block_policy_effect": legacy_source_block_policy_effect,
        "source_drilldown_present": source_present,
        "background_source_repair_icaos": background_source_repair,
        "source_replay_watch_icaos": source_replay_watch,
        "source_downgraded_from_p0_icaos": source_gap_downgraded_from_p0,
        "source_downgraded_from_p1_icaos": source_gap_downgraded_from_p1,
        "historical_timing_suppressed_p0_icaos": historical_timing_suppressed_p0,
        "model_quality_only_suppressed_p0_icaos": model_quality_only_suppressed_p0,
        "preflip_not_selected_timing_suppressed_p0_icaos": preflip_not_selected_timing_suppressed_p0,
        "timing_suppressed_p1_icaos": timing_suppressed_p1,
        "timing_suppressed_p1_details": timing_suppressed_p1_details,
        "hard_source_repair_icaos": hard_source_repair,
        "background_quality_repair_icaos": background_quality_repair_icaos,
        "active_quality_repair_icaos": active_quality_repair_icaos,
        "active_quality_repair_count": active_repairs,
        "supported_rows": len(supported),
        "supported_closed_rows": len(closed),
        "supported_pending_truth_rows": supported_pending,
        "supported_wins": wins,
        "supported_losses": losses,
        "supported_win_rate": win_rate,
        "supported_pnl_usd": pnl,
        "supported_rows_all": len(supported_all),
        "supported_closed_rows_all": len(closed_all),
        "supported_pending_truth_rows_all": supported_pending_all,
        "money_lane_strategies": sorted(money_strategies),
        "supported_counter_scope": "supported_rows counts only paper_sim_weather_supported rows whose strategy is in money_lane_strategies; other supported rows are reported as research_supported_*",
        "supported_strategy_counts_all": strategy_counts(supported_all),
        "money_supported_strategy_counts": strategy_counts(supported),
        "research_supported_strategy_counts": strategy_counts(research_supported),
        "research_supported_closed_strategy_counts": strategy_counts(research_closed),
        "counter_reconciliation": counter_reconciliation,
        "counter_reconciliation_status": counter_reconciliation["status"],
        "counter_reconciliation_interpretation": counter_reconciliation["interpretation"],
        "money_lane_excluded_supported_rows": len(research_supported),
        "money_lane_excluded_supported_closed_rows": len(research_closed),
        "money_lane_excluded_strategies": sorted(
            {
                str(row.get("strategy") or "unknown").strip() or "unknown"
                for row in research_supported
            }
        ),
        "research_supported_closed_details": research_supported_details(research_closed),
        "strict_lane_empty_reason": strict_empty_reason,
        "strict_paper_signal_candidates": safe_int(strict_s.get("strict_paper_signal_candidates")),
        "strict_candidate_icaos": strict_s.get("candidate_icaos") if isinstance(strict_s.get("candidate_icaos"), list) else [],
        "strict_effective_flow_status": strict_effective_flow["strict_effective_flow_status"],
        "strict_effective_flow_blocker_classes": strict_effective_flow[
            "strict_effective_flow_blocker_classes"
        ],
        "strict_active_effective_flow_blocker_classes": strict_effective_flow[
            "strict_active_effective_flow_blocker_classes"
        ],
        "strict_active_effective_flow_repair_classes": strict_effective_flow[
            "strict_active_effective_flow_repair_classes"
        ],
        "strict_active_effective_flow_icaos": strict_effective_flow[
            "strict_active_effective_flow_icaos"
        ],
        "strict_active_effective_flow_details": strict_effective_flow[
            "strict_active_effective_flow_details"
        ],
        "strict_effective_flow_next_action": strict_effective_flow[
            "strict_effective_flow_next_action"
        ],
        "current_money_lane_watchlist": money_lane_watchlist,
        "current_money_lane_watch_focus": current_money_lane_watch_focus,
        "current_money_lane_watch_current_primary_counts": current_primary_counts,
        "current_money_lane_watch_current_detail_counts": current_detail_counts,
        "current_money_lane_watch_model_quality_only_upstream_current_icaos": model_quality_only_upstream_current_icaos,
        "current_money_lane_watch_model_quality_only_current_icaos": model_quality_only_current_icaos,
        "current_money_lane_watch_model_quality_only_current_primary_counts": model_quality_only_current_primary_counts,
        "current_money_lane_watch_model_quality_only_current_detail_counts": model_quality_only_current_detail_counts,
        "current_money_lane_watch_model_quality_only_suppressed_current_icaos": model_quality_only_suppressed_current_icaos,
        "current_money_lane_watch_model_quality_only_suppressed_override_reason_counts": model_quality_only_suppressed_override_reason_counts,
        "current_money_lane_watch_source_first_strategy_without_bucket_icaos": source_first_strategy_without_bucket_icaos,
        "current_money_lane_watch_source_first_strategy_without_bucket_primary_counts": source_first_strategy_without_bucket_primary_counts,
        "current_money_lane_watch_model_quality_only_suppressed_post_timing_icaos": model_quality_only_suppressed_post_timing_icaos,
        "current_money_lane_watch_post_timing_primary_counts": post_timing_primary_counts,
        "current_money_lane_watch_post_timing_secondary_blocker_counts": post_timing_secondary_blocker_counts,
        "current_money_lane_watch_post_timing_secondary_blocker_set_counts": post_timing_secondary_blocker_set_counts,
        "current_money_lane_watch_post_timing_repair_icaos": post_timing_repair_icaos,
        "current_money_lane_watch_model_quality_only_icaos": model_quality_only_watch_icaos,
        "current_money_lane_watch_model_quality_only_post_timing_primary_counts": model_quality_only_post_timing_primary_counts,
        "current_money_lane_watch_model_quality_only_suppressed_post_timing_primary_counts": model_quality_only_suppressed_post_timing_primary_counts,
        "current_money_lane_watch_strategy_not_selected_deferred_repair_icaos": strategy_not_selected_deferred_repair_icaos,
        "current_money_lane_watch_strategy_not_selected_deferred_repair_counts": strategy_not_selected_deferred_repair_counts,
        "current_money_lane_watch_pure_timing_wait_icaos": pure_timing_wait_icaos,
        "current_money_lane_watch_icaos": [
            item["icao"] for item in money_lane_watchlist if str(item.get("icao") or "").strip()
        ],
        "current_money_lane_watch_zero_reason": money_lane_watch_zero_reason,
        "current_money_lane_watch_zero_upstream_icaos": money_lane_watch_zero_upstream_icaos,
        "current_money_lane_watch_zero_next_action": money_lane_watch_zero_next_action,
        "strict_flow_repair_worklist": strict_s.get("strict_flow_repair_worklist") if isinstance(strict_s.get("strict_flow_repair_worklist"), list) else [],
        "by_strict_flow_repair_class": strict_s.get("by_strict_flow_repair_class") if isinstance(strict_s.get("by_strict_flow_repair_class"), Mapping) else {},
        "strict_review_backlog_rows": safe_int(strict_s.get("strict_review_backlog_rows")),
        "strict_review_backlog_closed_rows": safe_int(strict_s.get("strict_review_backlog_closed_rows")),
        "strict_review_backlog_pending_rows": safe_int(strict_s.get("strict_review_backlog_pending_rows")),
        "strict_review_backlog_pnl_usd": safe_float(strict_s.get("strict_review_backlog_pnl_usd"), 0.0),
        "strict_review_backlog_win_rate": safe_float(strict_s.get("strict_review_backlog_win_rate")),
        "strict_review_backlog_icaos": strict_s.get("strict_review_backlog_icaos") if isinstance(strict_s.get("strict_review_backlog_icaos"), list) else [],
        "strict_review_next_unlocks": strict_unlocks,
        "active_p0_by_diagnostic_lane": active_p0_by_lane,
        "active_p0_top_repairs": active_p0_top_repairs,
        "strict_supported_rows": safe_int(closeout_s.get("strict_supported_rows")),
        "strict_closed_rows": safe_int(closeout_s.get("strict_closed_rows")),
        "soft_supported_rows": safe_int(soft_s.get("soft_supported_rows")),
        "soft_supported_closed_rows": safe_int(soft_s.get("soft_supported_closed_rows")),
        "soft_supported_pending_truth_rows": safe_int(soft_s.get("soft_supported_pending_truth_rows")),
        "soft_supported_pnl_usd": safe_float(soft_s.get("soft_supported_pnl_usd"), 0.0),
        "soft_supported_win_rate": safe_float(soft_s.get("soft_supported_win_rate")),
        "soft_closed_rows": safe_int(closeout_s.get("soft_closed_rows")),
        "soft_support_verdict": soft_s.get("soft_support_verdict"),
        "soft_support_next_action": soft_s.get("next_action"),
        "soft_zero_reason": soft_s.get("soft_zero_reason"),
        "soft_rows_to_10": safe_int(soft_s.get("rows_to_10")),
        "soft_rows_to_25": safe_int(soft_s.get("rows_to_25")),
        "soft_rows_to_40": safe_int(soft_s.get("rows_to_40")),
        "soft_promotion_target": soft_s.get("promotion_target"),
        "soft_promotion_not_tg_live": bool(soft_s.get("promotion_not_tg_live")),
        "soft_class_next_unlocks": soft_s.get("soft_class_next_unlocks") if isinstance(soft_s.get("soft_class_next_unlocks"), list) else [],
        "soft_class_decisions": soft_s.get("by_soft_class_decision") if isinstance(soft_s.get("by_soft_class_decision"), Mapping) else {},
        "soft_upstream_money_lane_rows": safe_int(soft_s.get("upstream_money_lane_rows")),
        "soft_upstream_money_lane_blocked_rows": safe_int(soft_s.get("upstream_money_lane_blocked_rows")),
        "soft_upstream_money_lane_actionable_blocked_rows": safe_int(soft_s.get("upstream_money_lane_actionable_blocked_rows")),
        "soft_upstream_money_lane_current_actionable_blocked_rows": safe_int(soft_s.get("upstream_money_lane_current_actionable_blocked_rows")),
        "soft_upstream_money_lane_current_repair_focus_rows": safe_int(soft_s.get("upstream_money_lane_current_repair_focus_rows")),
        "soft_upstream_money_lane_current_repair_focus_icaos": soft_s.get("upstream_money_lane_current_repair_focus_icaos") if isinstance(soft_s.get("upstream_money_lane_current_repair_focus_icaos"), list) else [],
        "soft_upstream_money_lane_current_repair_focus_details": soft_s.get("upstream_money_lane_current_repair_focus_details") if isinstance(soft_s.get("upstream_money_lane_current_repair_focus_details"), list) else [],
        "soft_upstream_money_lane_current_live_repair_focus_rows": safe_int(soft_s.get("upstream_money_lane_current_live_repair_focus_rows")),
        "soft_upstream_money_lane_current_live_repair_focus_icaos": soft_s.get("upstream_money_lane_current_live_repair_focus_icaos") if isinstance(soft_s.get("upstream_money_lane_current_live_repair_focus_icaos"), list) else [],
        "soft_upstream_money_lane_current_live_repair_focus_details": soft_s.get("upstream_money_lane_current_live_repair_focus_details") if isinstance(soft_s.get("upstream_money_lane_current_live_repair_focus_details"), list) else [],
        "soft_upstream_money_lane_zero_reason": soft_s.get("upstream_money_lane_zero_reason"),
        "soft_upstream_money_lane_actionable_blocker_class_counts": soft_s.get("upstream_money_lane_actionable_blocker_class_counts") if isinstance(soft_s.get("upstream_money_lane_actionable_blocker_class_counts"), Mapping) else {},
        "soft_upstream_money_lane_actionable_reason_group_counts": soft_s.get("upstream_money_lane_actionable_reason_group_counts") if isinstance(soft_s.get("upstream_money_lane_actionable_reason_group_counts"), Mapping) else {},
        "soft_upstream_money_lane_actionable_timing_counts": soft_s.get("upstream_money_lane_actionable_timing_counts") if isinstance(soft_s.get("upstream_money_lane_actionable_timing_counts"), Mapping) else {},
        "soft_upstream_money_lane_current_actionable_blocker_class_counts": soft_s.get("upstream_money_lane_current_actionable_blocker_class_counts") if isinstance(soft_s.get("upstream_money_lane_current_actionable_blocker_class_counts"), Mapping) else {},
        "soft_upstream_money_lane_current_actionable_reason_group_counts": soft_s.get("upstream_money_lane_current_actionable_reason_group_counts") if isinstance(soft_s.get("upstream_money_lane_current_actionable_reason_group_counts"), Mapping) else {},
        "soft_upstream_money_lane_current_actionable_timing_counts": soft_s.get("upstream_money_lane_current_actionable_timing_counts") if isinstance(soft_s.get("upstream_money_lane_current_actionable_timing_counts"), Mapping) else {},
        "soft_upstream_money_lane_current_repair_focus_blocker_class_counts": soft_s.get("upstream_money_lane_current_repair_focus_blocker_class_counts") if isinstance(soft_s.get("upstream_money_lane_current_repair_focus_blocker_class_counts"), Mapping) else {},
        "soft_upstream_money_lane_current_repair_focus_reason_group_counts": soft_s.get("upstream_money_lane_current_repair_focus_reason_group_counts") if isinstance(soft_s.get("upstream_money_lane_current_repair_focus_reason_group_counts"), Mapping) else {},
        "soft_upstream_money_lane_current_repair_focus_timing_counts": soft_s.get("upstream_money_lane_current_repair_focus_timing_counts") if isinstance(soft_s.get("upstream_money_lane_current_repair_focus_timing_counts"), Mapping) else {},
        "soft_upstream_money_lane_current_live_repair_focus_blocker_class_counts": soft_s.get("upstream_money_lane_current_live_repair_focus_blocker_class_counts") if isinstance(soft_s.get("upstream_money_lane_current_live_repair_focus_blocker_class_counts"), Mapping) else {},
        "soft_upstream_money_lane_current_live_repair_focus_reason_group_counts": soft_s.get("upstream_money_lane_current_live_repair_focus_reason_group_counts") if isinstance(soft_s.get("upstream_money_lane_current_live_repair_focus_reason_group_counts"), Mapping) else {},
        "soft_upstream_money_lane_current_live_repair_focus_timing_counts": soft_s.get("upstream_money_lane_current_live_repair_focus_timing_counts") if isinstance(soft_s.get("upstream_money_lane_current_live_repair_focus_timing_counts"), Mapping) else {},
        "soft_upstream_money_lane_top_blocker_class": soft_s.get("upstream_money_lane_top_blocker_class"),
        "soft_upstream_money_lane_top_reason_group": soft_s.get("upstream_money_lane_top_reason_group"),
        "soft_upstream_money_lane_top_timing_label": soft_s.get("upstream_money_lane_top_timing_label"),
        "soft_upstream_money_lane_current_top_blocker_class": soft_s.get("upstream_money_lane_current_top_blocker_class"),
        "soft_upstream_money_lane_current_top_reason_group": soft_s.get("upstream_money_lane_current_top_reason_group"),
        "soft_upstream_money_lane_current_top_timing_label": soft_s.get("upstream_money_lane_current_top_timing_label"),
        "soft_upstream_money_lane_current_repair_focus_top_blocker_class": soft_s.get("upstream_money_lane_current_repair_focus_top_blocker_class"),
        "soft_upstream_money_lane_current_repair_focus_top_reason_group": soft_s.get("upstream_money_lane_current_repair_focus_top_reason_group"),
        "soft_upstream_money_lane_current_repair_focus_top_timing_label": soft_s.get("upstream_money_lane_current_repair_focus_top_timing_label"),
        "soft_upstream_money_lane_current_live_repair_focus_top_blocker_class": soft_s.get("upstream_money_lane_current_live_repair_focus_top_blocker_class"),
        "soft_upstream_money_lane_current_live_repair_focus_top_reason_group": soft_s.get("upstream_money_lane_current_live_repair_focus_top_reason_group"),
        "soft_upstream_money_lane_current_live_repair_focus_top_timing_label": soft_s.get("upstream_money_lane_current_live_repair_focus_top_timing_label"),
        "soft_upstream_money_lane_interpretation": soft_s.get("upstream_money_lane_interpretation"),
        "missed_opportunity_counter_scope": "diagnostic-only; does not affect money-lane, strict promotion, or TG/live eligibility",
        "missed_opportunity_rows": safe_int(missed_s.get("rows")),
        "missed_opportunity_closed_rows": safe_int(missed_s.get("missed_opportunity_closed_rows")),
        "blocked_seen_closed_rows": safe_int(missed_s.get("blocked_seen_closed_rows")),
        "trial_diagnostic_closed_rows": safe_int(missed_s.get("trial_closed_rows")),
        "missed_opportunity_missing_truth_source_rows": safe_int(missed_s.get("missing_truth_source_rows")),
        "missed_opportunity_missing_closeout_rows": safe_int(missed_s.get("missing_closeout_rows")),
        "missed_opportunity_pending_open_day_rows": safe_int(missed_s.get("pending_open_day_rows")),
        "missed_opportunity_by_lane": missed_s.get("by_lane") if isinstance(missed_s.get("by_lane"), Mapping) else {},
        "missed_opportunity_by_status": missed_s.get("by_closeout_status") if isinstance(missed_s.get("by_closeout_status"), Mapping) else {},
        "missed_opportunity_lineage_missing_by_field": missed_s.get("lineage_missing_by_field") if isinstance(missed_s.get("lineage_missing_by_field"), Mapping) else {},
        "missed_opportunity_current_unjoinable_rows": safe_int(missed_s.get("current_unjoinable_rows")),
        "missed_opportunity_historical_unrecoverable_rows": safe_int(missed_s.get("historical_unrecoverable_rows")),
        "missed_opportunity_current_unjoinable_lineage_gaps": missed_s.get("current_unjoinable_lineage_gaps") if isinstance(missed_s.get("current_unjoinable_lineage_gaps"), list) else [],
        "missed_opportunity_historical_unrecoverable_lineage_gaps": missed_s.get("historical_unrecoverable_lineage_gaps") if isinstance(missed_s.get("historical_unrecoverable_lineage_gaps"), list) else [],
        "missed_opportunity_next_action": missed_s.get("next_action"),
        "research_supported_rows": len(research_supported),
        "research_supported_closed_rows": len(research_closed),
        "research_supported_pending_truth_rows": research_pending,
        "research_supported_wins": research_wins,
        "research_supported_losses": research_losses,
        "research_supported_win_rate": research_win_rate,
        "research_supported_pnl_usd": research_pnl,
        "distinct_closed_icaos": len(distinct_closed_icaos),
        "closed_icaos": distinct_closed_icaos,
        "top_icao": top_icao,
        "top_icao_share": top_icao_share,
        "top_strategy": top_strategy,
        "top_strategy_share": top_strategy_share,
        "wide_historical_pnl_usd": safe_float(wide_s.get("paper_pnl_usd"), 0.0),
        "broad_attribution_pnl_usd": safe_float(attr_s.get("paper_pnl_usd"), 0.0),
        "curated_reference_pnl_usd": safe_float(curated_s.get("paper_pnl_usd"), 0.0),
        "truth_quality": truth_s.get("quality"),
        "truth_scored_snapshots": truth_s.get("scored_snapshots"),
        "truth_usable_hit_rate": truth_s.get("usable_hit_rate"),
        "automation_verdict": verdict,
    }

    compatibility_aliases = {
        "stage": summary_map["stage"],
        "automation_verdict": summary_map["automation_verdict"],
        "go_no_go_stage": summary_map["go_no_go_stage"],
        "go_no_go_verdict": summary_map["go_no_go_verdict"],
        "strict_supported_rows": summary_map["strict_supported_rows"],
        "soft_supported_rows": summary_map["soft_supported_rows"],
        "strict_closed_rows": summary_map["strict_closed_rows"],
        "soft_closed_rows": summary_map["soft_closed_rows"],
        "supported_closed_rows": summary_map["supported_closed_rows"],
        "supported_pnl_usd": summary_map["supported_pnl_usd"],
        "supported_win_rate": summary_map["supported_win_rate"],
        "active_p0_icaos": summary_map["active_p0_icaos"],
        "active_p1_icaos": summary_map["active_p1_icaos"],
        "background_quality_repair_icaos": summary_map["background_quality_repair_icaos"],
        "background_source_repair_icaos": summary_map["background_source_repair_icaos"],
        "current_money_lane_watch_icaos": summary_map["current_money_lane_watch_icaos"],
        "strict_paper_signal_candidates": summary_map["strict_paper_signal_candidates"],
        "strict_candidate_icaos": summary_map["strict_candidate_icaos"],
        "next_action": summary_map["next_action"],
    }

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
    print(
        "weather_brain_go_no_go_control_board "
        f"stage={s['stage']} verdict={s['go_no_go_verdict']} "
        f"closed={s['supported_closed_rows']} pnl={s['supported_pnl_usd']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
