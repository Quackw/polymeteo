#!/usr/bin/env python3
"""Go/no-go control board for the current weather-brain paper lane.

This report is intentionally narrow. It answers one operator question:

Does the current weather-brain-supported paper lane justify continuing toward
money review, or should we stop and cut the path?

It joins current quality state with the supported paper-trade lane and keeps
the answer in one place instead of spreading it across multiple boards.
"""

from __future__ import annotations

import csv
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


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
GAP_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
TEMP_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
SOURCE_DRILLDOWN_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"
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
BENIGN_STRICT_EFFECTIVE_FLOW_CLASSES = {"passed", "timing", "historical_local_date"}
TIMING_SUPPRESSED_QUALITY_REPAIR_STATUSES = {
    "preheat_wait",
    "preheat_watch_only",
    "late_watch_only",
    "post_close_block",
    "late_local_time_for_tg_watch",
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


def money_lane_strategies(payload: Mapping[str, Any]) -> set[str]:
    summary_map = summary(payload)
    strategies = {
        str(item).strip()
        for item in (summary_map.get("money_candidate_strategies") or [])
        if str(item).strip()
    }
    return strategies or set(FALLBACK_MONEY_LANE_STRATEGIES)


def strict_lane_empty_reason(*, supported_count: int, strict_summary: Mapping[str, Any]) -> str:
    if supported_count > 0:
        return "strict_supported_rows_present"
    if safe_int(strict_summary.get("strict_paper_signal_candidates")) > 0:
        return "strict_signal_candidates_present"
    if safe_int(strict_summary.get("strict_review_backlog_rows")) > 0:
        return "waiting_strict_review_closeout_thresholds"
    if safe_int(strict_summary.get("passed_non_strict_rows")) > 0:
        return "passed_rows_not_promotable_to_strict"
    return "no_strict_or_review_candidates"


def strict_review_next_unlocks(strict_summary: Mapping[str, Any]) -> list[dict[str, Any]]:
    decisions = strict_summary.get("strict_review_backlog_class_decisions")
    if not isinstance(decisions, Mapping):
        return []
    out: list[dict[str, Any]] = []
    for klass, decision in sorted(decisions.items()):
        if not isinstance(decision, Mapping):
            continue
        closed = safe_int(decision.get("closed_rows"))
        out.append(
            {
                "class": str(klass),
                "decision": decision.get("decision"),
                "closed_rows": closed,
                "pending_rows": safe_int(decision.get("pending_rows")),
                "wins": safe_int(decision.get("wins")),
                "losses": safe_int(decision.get("losses")),
                "pnl_usd": safe_float(decision.get("pnl_usd"), 0.0),
                "win_rate": safe_float(decision.get("win_rate")),
                "rows_to_10": max(0, VALIDATION_MIN_CLOSED - closed),
                "rows_to_25": max(0, EDGE_MIN_CLOSED - closed),
                "rows_to_40": max(0, PROMOTION_MIN_CLOSED - closed),
                "next_action": decision.get("next_action"),
                "icaos": decision.get("icaos") if isinstance(decision.get("icaos"), list) else [],
            }
        )
    return out


def strict_effective_flow_detail(
    strict_summary: Mapping[str, Any],
    strict_rows: Sequence[Mapping[str, Any]],
    *,
    limit: int = 10,
) -> dict[str, Any]:
    raw_counts = strict_summary.get("by_effective_flow_blocker_class")
    if not isinstance(raw_counts, Mapping) or not raw_counts:
        return {
            "strict_effective_flow_status": "effective_flow_missing",
            "strict_effective_flow_blocker_classes": {},
            "strict_active_effective_flow_blocker_classes": {},
            "strict_active_effective_flow_icaos": [],
            "strict_active_effective_flow_details": [],
            "strict_effective_flow_next_action": "rebuild weather_brain_strict_paper_signal_board with effective_flow_blocker_class before judging active flow repairs",
        }

    by_effective = {
        str(klass): safe_int(count)
        for klass, count in raw_counts.items()
        if safe_int(count) > 0
    }
    active_classes = {
        klass: count
        for klass, count in by_effective.items()
        if klass not in BENIGN_STRICT_EFFECTIVE_FLOW_CLASSES
    }
    active_rows = [
        row
        for row in strict_rows
        if str(row.get("effective_flow_blocker_class") or "") in active_classes
    ]
    active_icaos = sorted(
        {
            str(row.get("icao") or "").strip().upper()
            for row in active_rows
            if str(row.get("icao") or "").strip()
        }
    )
    details: list[dict[str, Any]] = []
    for row in active_rows[:limit]:
        details.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "strategy_bucket": row.get("strategy_bucket"),
                "paper_permission": row.get("paper_permission"),
                "city_timing_status": row.get("city_timing_status"),
                "city_timing_local_date": row.get("city_timing_local_date"),
                "diagnostic_blocker_class": row.get("diagnostic_blocker_class"),
                "effective_flow_blocker_class": row.get("effective_flow_blocker_class"),
                "diagnostic_blocker_reason_group": row.get("diagnostic_blocker_reason_group"),
                "weather_brain_gate": row.get("weather_brain_gate"),
                "source_diagnostic_class": row.get("source_diagnostic_class"),
            }
        )

    if safe_int(strict_summary.get("strict_paper_signal_candidates")) > 0:
        status = "strict_candidate_available"
        next_action = "operator review strict paper candidates; TG/live still require strict watcher discipline"
    elif active_classes:
        status = "active_flow_repair_needed"
        next_action = "repair listed active effective flow blockers before treating timing/history rows as the bottleneck"
    else:
        status = "timing_or_historical_only"
        next_action = "wait for fresh local entry windows and supported closeout evidence; no active price/source/brain blocker is exposed now"

    return {
        "strict_effective_flow_status": status,
        "strict_effective_flow_blocker_classes": by_effective,
        "strict_active_effective_flow_blocker_classes": active_classes,
        "strict_active_effective_flow_icaos": active_icaos,
        "strict_active_effective_flow_details": details,
        "strict_effective_flow_next_action": next_action,
    }


def rows_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def source_gap_icaos(payload: Mapping[str, Any]) -> set[str]:
    out: set[str] = set()
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        gaps = {str(item) for item in (row.get("brain_gaps") or []) if str(item)}
        if icao and any("source" in gap or "taf" in gap or "nowcast" in gap for gap in gaps):
            out.add(icao)
    return out


def timing_suppressed_quality_repair_detail(
    raw_p1_icaos: Sequence[str],
    timing_payload: Mapping[str, Any],
) -> tuple[list[str], list[dict[str, Any]]]:
    timing_rows = rows_by_icao(timing_payload)
    suppressed: list[str] = []
    details: list[dict[str, Any]] = []
    for icao in sorted({str(item).strip().upper() for item in raw_p1_icaos if str(item).strip()}):
        row = timing_rows.get(icao)
        if not row:
            continue
        timing_status = str(row.get("timing_status") or row.get("city_timing_status") or "").strip()
        if timing_status not in TIMING_SUPPRESSED_QUALITY_REPAIR_STATUSES:
            continue
        suppressed.append(icao)
        details.append(
            {
                "icao": icao,
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "timing_status": timing_status,
                "recommended_action": row.get("recommended_action"),
                "brain_verdict": row.get("brain_verdict"),
                "source_trust": row.get("source_trust"),
                "local_open_hour": row.get("local_open_hour"),
                "local_close_hour": row.get("local_close_hour"),
                "scope": "timing_suppressed_background_quality_repair",
                "next_action": "keep TG/strict suppressed; repair source/brain only when a fresh entry window makes it gate-relevant",
            }
        )
    return suppressed, details


def source_drilldown_present(payload: Mapping[str, Any]) -> bool:
    return bool(summary(payload) or rows(payload))


def filter_rows_by_strategy(
    supported: Sequence[Mapping[str, Any]],
    strategies: set[str],
) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]]]:
    money_rows = [row for row in supported if str(row.get("strategy") or "").strip() in strategies]
    research_rows = [row for row in supported if row not in money_rows]
    return money_rows, research_rows


def strategy_counts(rows_: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    return dict(
        Counter(
            str(row.get("strategy") or "unknown").strip() or "unknown"
            for row in rows_
        )
    )


def research_supported_details(rows_: Sequence[Mapping[str, Any]], *, limit: int = 10) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows_[:limit]:
        out.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "strategy_bucket": row.get("strategy_bucket"),
                "paper_outcome": row.get("paper_outcome"),
                "paper_pnl_usd": row.get("paper_pnl_usd"),
                "paper_win": row.get("paper_win"),
                "truth_bucket": row.get("truth_bucket"),
                "scope_reason": "strategy_not_in_money_lane",
            }
        )
    return out


def maybe_int(value: Any) -> int | None:
    if value in (None, "", "—", "n/a"):
        return None
    return safe_int(value)


def counter_reconciliation_detail(
    *,
    money_supported_rows: int,
    money_closed_rows: int,
    all_supported_rows: int,
    all_closed_rows: int,
    research_supported_rows: int,
    research_closed_rows: int,
    strict_summary: Mapping[str, Any],
    soft_summary: Mapping[str, Any],
    closeout_summary: Mapping[str, Any],
) -> dict[str, Any]:
    closeout_supported_closed = maybe_int(closeout_summary.get("supported_closed_rows"))
    closeout_strict_closed = maybe_int(closeout_summary.get("strict_closed_rows"))
    closeout_soft_closed = maybe_int(closeout_summary.get("soft_closed_rows"))
    strict_review_closed = safe_int(strict_summary.get("strict_review_backlog_closed_rows"))
    strict_review_pending = safe_int(strict_summary.get("strict_review_backlog_pending_rows"))
    soft_closed = safe_int(soft_summary.get("soft_supported_closed_rows"))

    if money_closed_rows > 0:
        status = "money_lane_closed_rows_present"
        interpretation = "Go/no-go can start validating the money-lane supported sample, but 10/25/40 thresholds still apply."
        next_action = "continue collecting money-lane supported closeout"
    elif all_closed_rows > 0 or strict_review_closed > 0 or soft_closed > 0 or (closeout_supported_closed or 0) > 0:
        status = "closeout_exists_outside_money_lane_counter"
        interpretation = (
            "Closeout evidence exists, but the go/no-go money-lane counter is still zero because rows are research, "
            "strict-review backlog, or soft-supported evidence rather than accepted money-lane supported rows."
        )
        next_action = "inspect excluded/review/soft classes before promoting any class into the money-lane counter"
    elif money_supported_rows > 0:
        status = "money_lane_rows_pending_truth"
        interpretation = "Money-lane supported rows exist, but none are closed yet."
        next_action = "wait for official closeout/truth before judging edge"
    else:
        status = "no_money_lane_supported_rows_yet"
        interpretation = "No accepted money-lane supported rows are available for go/no-go validation."
        next_action = "repair timing/brain/bucket/source flow until strict money-lane rows reach paper simulation"

    return {
        "status": status,
        "interpretation": interpretation,
        "next_action": next_action,
        "money_lane_supported_rows": money_supported_rows,
        "money_lane_supported_closed_rows": money_closed_rows,
        "all_supported_rows": all_supported_rows,
        "all_supported_closed_rows": all_closed_rows,
        "research_supported_rows": research_supported_rows,
        "research_supported_closed_rows": research_closed_rows,
        "strict_review_backlog_closed_rows": strict_review_closed,
        "strict_review_backlog_pending_rows": strict_review_pending,
        "soft_supported_closed_rows": soft_closed,
        "closeout_diagnostic_supported_closed_rows": closeout_supported_closed,
        "closeout_diagnostic_strict_closed_rows": closeout_strict_closed,
        "closeout_diagnostic_soft_closed_rows": closeout_soft_closed,
    }


def counter_share(counter: Counter[str], total: int) -> tuple[str | None, int, float | None]:
    if total <= 0 or not counter:
        return None, 0, None
    name, count = counter.most_common(1)[0]
    return name, count, ratio(count, total)


def stage_name(*, supported_rows: int, closed_rows: int) -> str:
    if supported_rows <= 0:
        return "collecting_supported_rows"
    if closed_rows < VALIDATION_MIN_CLOSED:
        return "collecting_supported_closes"
    if closed_rows < EDGE_MIN_CLOSED:
        return "validation_window"
    if closed_rows < PROMOTION_MIN_CLOSED:
        return "edge_window"
    return "promotion_window"


def check_row(*, check: str, current: Any, threshold: str, status: str, note: str) -> dict[str, Any]:
    return {
        "check": check,
        "current": current,
        "threshold": threshold,
        "status": status,
        "note": note,
        "money_allowed_by_this_report": False,
    }


def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    gap_json: Path = GAP_JSON,
    temp_json: Path = TEMP_JSON,
    source_drilldown_json: Path = SOURCE_DRILLDOWN_JSON,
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
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    paper_payload = read_json(paper_json)
    gap_payload = read_json(gap_json)
    temp_payload = read_json(temp_json)
    source_payload = read_json(source_drilldown_json)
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

    active_p0 = sorted({str(item).upper() for item in (summary(gap_payload).get("p0_icaos") or []) if str(item).strip()})
    raw_active_p1 = sorted({str(item).upper() for item in (summary(gap_payload).get("p1_icaos") or []) if str(item).strip()})
    legacy_source_blocked = sorted(
        {str(item).upper() for item in (summary(temp_payload).get("source_blocked_icaos") or []) if str(item).strip()}
    )
    source_rows_by_icao = rows_by_icao(source_payload)
    source_present = source_drilldown_present(source_payload)
    hard_source_repair = sorted(
        {
            str(item).upper()
            for item in (summary(source_payload).get("hard_source_repair_icaos") or [])
            if str(item).strip()
        }
    )
    active_lane_source_blocked = sorted(
        {
            str(item).upper()
            for item in (summary(source_payload).get("active_lane_source_blocker_icaos") or [])
            if str(item).strip()
        }
        | {
            icao
            for icao, row in source_rows_by_icao.items()
            if str(row.get("source_alert_scope") or "") == "active_lane_source_blocker"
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
        {
            icao
            for icao, row in source_rows_by_icao.items()
            if not row.get("source_hard_repair_required")
            and str(row.get("source_alert_scope") or "") == "watch_or_advisory_no_hard_source"
            and str(row.get("source_replay_priority") or "") in {"P2", "watch"}
        }
    )
    background_source_repair = sorted(set(hard_source_repair) - set(source_blocked))
    source_gap_downgraded_from_p1 = sorted(set(raw_active_p1) & source_gap_icaos(gap_payload) & set(source_replay_watch))
    timing_suppressed_p1, timing_suppressed_p1_details = timing_suppressed_quality_repair_detail(
        raw_active_p1,
        city_timing_payload,
    )
    active_p1 = sorted(set(raw_active_p1) - set(source_gap_downgraded_from_p1) - set(timing_suppressed_p1))
    active_quality_repair_icaos = sorted(set(active_p0) | set(active_p1) | set(source_blocked))
    background_quality_repair_icaos = sorted(
        set(background_source_repair)
        | set(source_gap_downgraded_from_p1)
        | set(timing_suppressed_p1)
    )
    active_repairs = len(active_quality_repair_icaos)

    supported_pending = sum(1 for row in supported if str(row.get("paper_outcome") or "") == "paper_pending_truth")
    supported_pending_all = sum(1 for row in supported_all if str(row.get("paper_outcome") or "") == "paper_pending_truth")
    research_pending = sum(1 for row in research_supported if str(row.get("paper_outcome") or "") == "paper_pending_truth")
    distinct_closed_icaos = sorted(by_icao)
    stage = stage_name(supported_rows=len(supported), closed_rows=len(closed))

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

    strict_s = summary(strict_signal_payload)
    strict_effective_flow = strict_effective_flow_detail(strict_s, rows(strict_signal_payload))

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

    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_go_no_go_control_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "money_allowed_by_this_report": False,
        "summary": {
            "stage": stage,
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
            "source_downgraded_from_p1_icaos": source_gap_downgraded_from_p1,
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
            "strict_active_effective_flow_icaos": strict_effective_flow[
                "strict_active_effective_flow_icaos"
            ],
            "strict_active_effective_flow_details": strict_effective_flow[
                "strict_active_effective_flow_details"
            ],
            "strict_effective_flow_next_action": strict_effective_flow[
                "strict_effective_flow_next_action"
            ],
            "strict_flow_repair_worklist": strict_s.get("strict_flow_repair_worklist") if isinstance(strict_s.get("strict_flow_repair_worklist"), list) else [],
            "by_strict_flow_repair_class": strict_s.get("by_strict_flow_repair_class") if isinstance(strict_s.get("by_strict_flow_repair_class"), Mapping) else {},
            "strict_review_backlog_rows": safe_int(strict_s.get("strict_review_backlog_rows")),
            "strict_review_backlog_closed_rows": safe_int(strict_s.get("strict_review_backlog_closed_rows")),
            "strict_review_backlog_pending_rows": safe_int(strict_s.get("strict_review_backlog_pending_rows")),
            "strict_review_backlog_pnl_usd": safe_float(strict_s.get("strict_review_backlog_pnl_usd"), 0.0),
            "strict_review_backlog_win_rate": safe_float(strict_s.get("strict_review_backlog_win_rate")),
            "strict_review_backlog_icaos": strict_s.get("strict_review_backlog_icaos") if isinstance(strict_s.get("strict_review_backlog_icaos"), list) else [],
            "strict_review_next_unlocks": strict_unlocks,
            "soft_supported_rows": safe_int(soft_s.get("soft_supported_rows")),
            "soft_supported_closed_rows": safe_int(soft_s.get("soft_supported_closed_rows")),
            "soft_supported_pending_truth_rows": safe_int(soft_s.get("soft_supported_pending_truth_rows")),
            "soft_supported_pnl_usd": safe_float(soft_s.get("soft_supported_pnl_usd"), 0.0),
            "soft_supported_win_rate": safe_float(soft_s.get("soft_supported_win_rate")),
            "soft_rows_to_10": safe_int(soft_s.get("rows_to_10")),
            "soft_rows_to_25": safe_int(soft_s.get("rows_to_25")),
            "soft_rows_to_40": safe_int(soft_s.get("rows_to_40")),
            "soft_promotion_target": soft_s.get("promotion_target"),
            "soft_promotion_not_tg_live": bool(soft_s.get("promotion_not_tg_live")),
            "soft_class_next_unlocks": soft_s.get("soft_class_next_unlocks") if isinstance(soft_s.get("soft_class_next_unlocks"), list) else [],
            "soft_class_decisions": soft_s.get("by_soft_class_decision") if isinstance(soft_s.get("by_soft_class_decision"), Mapping) else {},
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
        },
        "rows": control_rows,
        "source_paths": {
            "paper_json": str(paper_json),
            "gap_json": str(gap_json),
            "temp_json": str(temp_json),
            "source_drilldown_json": str(source_drilldown_json),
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


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# Weather Brain Go / No-Go Control Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only control board**. This does not enable live, place orders, or change limits.",
        "",
        f"- Stage: **{s.get('stage')}**",
        f"- Verdict: **{s.get('go_no_go_verdict')}**",
        f"- Next action: **{s.get('next_action')}**",
        f"- Money lane strategies: `{s.get('money_lane_strategies')}`",
        f"- Supported counter scope: `{s.get('supported_counter_scope')}`",
        f"- Counter reconciliation: **{s.get('counter_reconciliation_status')}** — {s.get('counter_reconciliation_interpretation')}",
        f"- Strict lane empty reason: **{s.get('strict_lane_empty_reason')}**",
        f"- Strict candidates: **{s.get('strict_paper_signal_candidates')}** `{s.get('strict_candidate_icaos')}`",
        f"- Strict effective flow: **{s.get('strict_effective_flow_status')}** `{s.get('strict_effective_flow_blocker_classes')}`",
        f"- Strict active effective blockers: `{s.get('strict_active_effective_flow_icaos')}` `{s.get('strict_active_effective_flow_blocker_classes')}`",
        f"- Strict flow repair worklist: `{s.get('strict_flow_repair_worklist')}`",
        f"- Strict-review backlog closed/pending: **{s.get('strict_review_backlog_closed_rows')} / {s.get('strict_review_backlog_pending_rows')}**",
        f"- Strict-review next unlocks: `{s.get('strict_review_next_unlocks')}`",
        f"- Soft-supported closed/pending: **{s.get('soft_supported_closed_rows')} / {s.get('soft_supported_pending_truth_rows')}**",
        f"- Missed-opportunity diagnostics: `{s.get('missed_opportunity_by_lane')}` `{s.get('missed_opportunity_by_status')}`",
        f"- Missed-opportunity current/historical lineage gaps: **{s.get('missed_opportunity_current_unjoinable_rows')} / {s.get('missed_opportunity_historical_unrecoverable_rows')}**",
        f"- Missed-opportunity next action: **{s.get('missed_opportunity_next_action')}**",
        f"- Soft rows to validation/edge/promotion: **{s.get('soft_rows_to_10')} / {s.get('soft_rows_to_25')} / {s.get('soft_rows_to_40')}**",
        f"- Soft promotion target: **{s.get('soft_promotion_target')}**; TG/live: **{not s.get('soft_promotion_not_tg_live')}**",
        f"- Money-lane supported closed rows: **{s.get('supported_closed_rows')}**",
        f"- Money-lane supported PnL: **{s.get('supported_pnl_usd')}**",
        f"- Money-lane supported win rate: **{s.get('supported_win_rate')}**",
        f"- Research supported rows: **{s.get('research_supported_rows')}**",
        f"- Research supported closed strategy counts: `{s.get('research_supported_closed_strategy_counts')}`",
        f"- Research supported closed details: `{s.get('research_supported_closed_details')}`",
        f"- Active P0/P1: `{s.get('active_p0_icaos')}` / `{s.get('active_p1_icaos')}`",
        f"- Timing-suppressed P1: `{s.get('timing_suppressed_p1_icaos')}`",
        f"- Background quality repairs: `{s.get('background_quality_repair_icaos')}`",
        "",
        "| Check | Current | Threshold | Status | Note |",
        "|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {check} | `{current}` | `{threshold}` | `{status}` | {note} |".format(
                check=row.get("check"),
                current=row.get("current"),
                threshold=row.get("threshold"),
                status=row.get("status"),
                note=row.get("note"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = ["check", "current", "threshold", "status", "note"]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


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
