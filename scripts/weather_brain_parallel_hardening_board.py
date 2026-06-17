#!/usr/bin/env python3
"""Parallel hardening board while strict/soft weather-brain rows await closeout.

Read-only. This report does not relax Telegram, does not enable live, does not
change risk limits, and does not place orders. It prepares the operator's next
decisions by joining:

- strict/soft closeout diagnostics,
- soft -> strict-review promotion rules,
- actionable P2 repairs,
- Telegram review blockers,
- evidence freshness, and
- historical/replay priors for current strict/soft rows.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.source_quality_execution_board import build_payload as build_source_quality_execution_payload  # noqa: E402
from scripts.weather_brain_p2_money_repair_worklist import build_payload as build_p2_money_repair_payload  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CLOSEOUT_DIAGNOSTIC_JSON = ANALYSIS_DIR / "weather_brain_supported_closeout_diagnostic_board.json"
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
P2_JSON = ANALYSIS_DIR / "weather_brain_p2_money_repair_worklist.json"
TG_BLOCKER_JSON = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.json"
STRICT_SIGNAL_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
FRESHNESS_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_freshness_board.json"
SOFT_CONTROL_JSON = ANALYSIS_DIR / "weather_brain_soft_support_control_board.json"
MONEY_LANE_JSON = ANALYSIS_DIR / "strategy_money_lane_board.json"
QUALITY_JSON = ANALYSIS_DIR / "weather_brain_quality_repair_action_board.json"
SOURCE_QUALITY_EXECUTION_JSON = ANALYSIS_DIR / "source_quality_execution_board.json"
HISTORICAL_PRIOR_JSON = ANALYSIS_DIR / "weather_brain_historical_station_prior.json"
HISTORICAL_COVERAGE_JSON = ANALYSIS_DIR / "weather_brain_historical_prior_coverage_audit.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_parallel_hardening_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_parallel_hardening_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_parallel_hardening_board.csv"

STRICT_LANE = "strict_supported"
SOFT_LANE = "soft_supported"
CLOSED_OUTCOMES = {"paper_win", "paper_loss"}
FALLBACK_MONEY_LANE_STRATEGIES = {"pre_peak_stall_upper_NO", "confirmed_bucket_lag"}
HARD_NO_PROMOTE_REASONS = {
    "shadow_only_strategy",
    "city_quarantine",
    "source_blocker",
    "active_p0",
    "active_p1",
    "missing_local_date",
    "date_mismatch",
    "missing_closeout",
    "missing_truth_bucket",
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


def load_source_quality_execution_payload(
    *,
    source_quality_execution_json: Path,
    generated_at_utc: str | None,
) -> Mapping[str, Any]:
    if source_quality_execution_json != SOURCE_QUALITY_EXECUTION_JSON:
        return read_json(source_quality_execution_json)
    try:
        return build_source_quality_execution_payload(generated_at_utc=generated_at_utc)
    except Exception:
        return read_json(source_quality_execution_json)


def load_p2_money_repair_payload(
    *,
    p2_json: Path,
    generated_at_utc: str | None,
) -> Mapping[str, Any]:
    if p2_json != P2_JSON:
        return read_json(p2_json)
    try:
        return build_p2_money_repair_payload(generated_at_utc=generated_at_utc)
    except Exception:
        return read_json(p2_json)


def operational_phase(
    *,
    freshness_summary: Mapping[str, Any],
    source_runtime_sampling: list[Mapping[str, Any]],
    source_watch_followups: list[Mapping[str, Any]],
    strict_frontier: list[Mapping[str, Any]],
    quality_focus: list[Mapping[str, Any]],
    p2: list[Mapping[str, Any]],
    tg: list[Mapping[str, Any]],
    soft_rules: list[Mapping[str, Any]],
) -> tuple[str, str]:
    """Return the single highest-priority operator phase for this board."""

    if str(freshness_summary.get("severity") or "") != "OK":
        return (
            "repair_evidence_freshness",
            "evidence queue is not fresh enough; repair runner/freshness before trusting downstream boards",
        )
    blocking_source_runtime = [
        row for row in source_runtime_sampling if source_runtime_row_blocks_phase(row)
    ]
    if blocking_source_runtime:
        return (
            "collect_source_runtime_samples",
            "source runtime repair has active blockers or clear-review rows before money/brain promotion review",
        )
    blocking_source_watch_followups = [
        row for row in source_watch_followups if source_watch_followup_row_blocks_phase(row)
    ]
    if blocking_source_watch_followups:
        state = str(blocking_source_watch_followups[0].get("source_quality_immediate_operator_state") or "")
        if state.startswith("wait_"):
            return (
                "wait_source_watch_followup_tail",
                "source watch tail is waiting for current truth/timing; do not force paper quality repair from it",
            )
        return (
            "resolve_source_watch_followup_tail",
            "source watch tail has review-ready replay evidence and should be resolved before paper quality repair",
        )
    if strict_frontier:
        strict_gap = str(strict_frontier[0].get("gap") or "")
        strict_repair_class = str(strict_frontier[0].get("repair_class") or "")
        if strict_gap == "soft_money_lane_wait_closeout" or strict_repair_class.endswith(
            ":soft_money_lane_wait_closeout"
        ):
            return (
                "wait_soft_money_lane_closeout",
                "soft-supported money-lane row is pending closeout; keep paper-only until closed evidence reaches promotion thresholds",
            )
        if strict_frontier[0].get("timing_masked"):
            return (
                "wait_strict_effective_flow_window",
                "strict effective-flow blocker is timing-masked; wait for a valid entry window",
            )
        return (
            "repair_strict_effective_flow_frontier",
            "current strict effective-flow blocker must be repaired before strict paper candidates can appear",
        )
    if quality_focus:
        if quality_focus[0].get("quality_wait"):
            return (
                "wait_quality_evidence",
                "top quality focus is waiting for truth/evidence before active repair",
            )
        if quality_focus[0].get("quality_review"):
            return (
                "review_quality_focus",
                "top quality focus is a review-only model/market confirmation gap; keep strict gates until confirmation improves",
            )
        if quality_focus[0].get("quality_shadow"):
            return (
                "review_shadow_quality_calibration",
                "top quality focus is shadow calibration evidence; keep it review-only and do not treat it as active repair",
            )
        return (
            "repair_top_quality_focus",
            "top quality focus is the next paper/brain repair item before promotion review",
        )
    if p2:
        return (
            "repair_p2_money_gap",
            "P2 money gap is the next repair queue after source/current strict frontier is clean",
        )
    if tg:
        return (
            "keep_telegram_strict",
            "Telegram rows are review-only/blocked; repair upstream blockers before any signal path changes",
        )
    if soft_rules:
        return (
            "wait_soft_closeout",
            "soft rows need closed evidence before any strict-review promotion consideration",
        )
    return (
        "steady_collecting_evidence",
        "no immediate repair queue is active; keep collecting evidence and monitoring go/no-go",
    )


def source_runtime_row_blocks_phase(row: Mapping[str, Any]) -> bool:
    """Return whether a source runtime row should block downstream quality repair."""

    decision = str(row.get("decision") or "")
    repair_status = str(row.get("repair_status") or "")
    action = str(row.get("action") or "")
    blockers = [item for item in row.get("source_quality_sample_blockers") or [] if str(item)]
    if blockers:
        return True
    if decision == "ready_for_operator_clear_to_watch":
        return True
    if repair_status in {"still_blocked", "repair_blocked", "repair_ready_to_clear_to_watch"}:
        return True
    return action not in {"monitor_clean_samples"}


def source_watch_followup_row_blocks_phase(row: Mapping[str, Any]) -> bool:
    """Return whether a source watch follow-up should block downstream quality repair."""

    decision = str(row.get("decision") or "")
    if decision == "review_source_replay_tail_before_paper_quality":
        return True
    next_action = str(row.get("next_action") or "").strip().lower()
    if "no replay action required" in next_action:
        return False
    state = str(row.get("source_quality_immediate_operator_state") or "")
    if state in {"wait_current_truth_and_timing", "wait_current_truth", "wait_timing_window"}:
        return True
    if state.startswith("wait_") and next_action:
        return True
    return False


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def ratio(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def money_lane_strategies(payload: Mapping[str, Any]) -> set[str]:
    strategies = {
        str(item).strip()
        for item in (summary(payload).get("money_candidate_strategies") or [])
        if str(item).strip()
    }
    return strategies or set(FALLBACK_MONEY_LANE_STRATEGIES)


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def text_has_any(text: str, needles: Iterable[str]) -> bool:
    lowered = text.lower()
    return any(needle.lower() in lowered for needle in needles)


def hard_reason(row: Mapping[str, Any]) -> str:
    reason = str(row.get("pending_reason") or "")
    detail = str(row.get("pending_detail") or row.get("operational_policy_reason") or "")
    if reason in HARD_NO_PROMOTE_REASONS:
        return reason
    if text_has_any(detail, HARD_NO_PROMOTE_REASONS):
        return detail
    return ""


def closed_stats(closed_rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    wins = sum(1 for row in closed_rows if str(row.get("paper_outcome") or "") == "paper_win")
    losses = sum(1 for row in closed_rows if str(row.get("paper_outcome") or "") == "paper_loss")
    pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed_rows), 4)
    return {
        "closed_rows": len(closed_rows),
        "wins": wins,
        "losses": losses,
        "win_rate": ratio(wins, len(closed_rows)),
        "pnl_usd": pnl,
    }


def similar_rows(target: Mapping[str, Any], history: list[Mapping[str, Any]]) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]]]:
    target_icao = str(target.get("icao") or "").strip().upper()
    target_strategy = str(target.get("strategy") or "").strip()
    target_side = str(target.get("side") or "").strip()
    target_bucket = bucket_int(target.get("strategy_bucket"))
    exact: list[Mapping[str, Any]] = []
    family: list[Mapping[str, Any]] = []
    for row in history:
        if str(row.get("paper_outcome") or "") not in CLOSED_OUTCOMES:
            continue
        strategy = str(row.get("strategy") or "").strip()
        side = str(row.get("side") or "").strip()
        bucket = bucket_int(row.get("strategy_bucket"))
        if strategy != target_strategy or side != target_side:
            continue
        bucket_close = target_bucket is not None and bucket is not None and abs(bucket - target_bucket) <= 1
        if not bucket_close:
            continue
        family.append(row)
        if str(row.get("icao") or "").strip().upper() == target_icao:
            exact.append(row)
    return exact, family


def prior_verdict(stats: Mapping[str, Any], *, min_rows: int) -> str:
    closed = int(stats.get("closed_rows") or 0)
    win_rate = safe_float(stats.get("win_rate"), 0.0) or 0.0
    pnl = safe_float(stats.get("pnl_usd"), 0.0) or 0.0
    if closed <= 0:
        return "no_similar_closed_prior"
    if closed < min_rows:
        return "thin_prior_watch_only"
    if pnl > 0 and win_rate >= 0.55:
        return "historical_prior_supports_review"
    return "historical_prior_warns_or_neutral"


def build_replay_rows(
    diagnostic_rows: list[Mapping[str, Any]],
    paper_rows: list[Mapping[str, Any]],
    historical_prior_by_icao: Mapping[str, Mapping[str, Any]],
    historical_coverage_by_icao: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    current = [row for row in diagnostic_rows if row.get("lane") in {STRICT_LANE, SOFT_LANE}]
    out: list[dict[str, Any]] = []
    for row in current:
        icao = str(row.get("icao") or "").strip().upper()
        prior = historical_prior_by_icao.get(icao, {})
        coverage = historical_coverage_by_icao.get(icao, {})
        exact, family = similar_rows(row, paper_rows)
        exact_stats = closed_stats(exact)
        family_stats = closed_stats(family)
        verdict = prior_verdict(exact_stats, min_rows=3)
        if verdict in {"no_similar_closed_prior", "thin_prior_watch_only"}:
            verdict = prior_verdict(family_stats, min_rows=8)
        station_prior_verdict = str(prior.get("prior_verdict") or "missing_station_prior")
        station_coverage_status = str(coverage.get("coverage_status") or prior.get("source_scope") or "unknown")
        station_prior_context = (
            "station_prior_available"
            if station_prior_verdict != "missing_station_prior" and station_coverage_status != "unknown"
            else "station_prior_missing_or_unknown"
        )
        out.append(
            {
                "workstream": "historical_replay_prior",
                "icao": row.get("icao"),
                "lane": row.get("lane"),
                "local_date": row.get("local_date"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "strategy_bucket": row.get("strategy_bucket"),
                "pending_reason": row.get("pending_reason"),
                "exact_icao_strategy_bucket": exact_stats,
                "family_strategy_bucket": family_stats,
                "prior_verdict": verdict,
                "station_prior_context": station_prior_context,
                "station_prior_verdict": station_prior_verdict,
                "station_source_scope": prior.get("source_scope"),
                "station_sample_n": prior.get("sample_n"),
                "station_primary_bucket_rate": prior.get("primary_bucket_rate"),
                "station_neighbor_bucket_rate": prior.get("neighbor_bucket_rate"),
                "station_directional_bias": prior.get("directional_bias"),
                "station_coverage_status": station_coverage_status,
                "decision": "use_as_context_only",
                "next_action": "wait for current closeout; use prior only to prepare post-closeout review",
                "read_only": True,
            }
        )
    return out


def soft_rule(row: Mapping[str, Any], money_strategies: set[str], replay_by_key: Mapping[tuple[str, str, str, str], Mapping[str, Any]]) -> dict[str, Any]:
    strategy = str(row.get("strategy") or "").strip()
    reason = str(row.get("pending_reason") or "")
    hard = hard_reason(row)
    key = (
        str(row.get("icao") or ""),
        str(row.get("strategy") or ""),
        str(row.get("side") or ""),
        str(row.get("strategy_bucket") or ""),
    )
    replay = replay_by_key.get(key, {})
    prior = str(replay.get("prior_verdict") or "no_similar_closed_prior")
    outcome = str(row.get("paper_outcome") or "")
    pnl = safe_float(row.get("paper_pnl_usd"), 0.0)

    if hard:
        decision = "keep_soft_or_blocked_shadow"
        next_action = f"do not promote until hard reason is gone: {hard}"
    elif strategy not in money_strategies:
        decision = "keep_soft_research_only"
        next_action = "strategy is not in strict money-lane policy"
    elif reason != "closed_scored":
        decision = "wait_for_closeout_before_promotion_review"
        next_action = "keep policy steady; evaluate only after settled truth"
    elif outcome == "paper_win" and (pnl or 0.0) > 0 and prior == "historical_prior_supports_review":
        decision = "strict_review_candidate_after_closeout"
        next_action = "review this soft class for strict-review, not direct strict promotion"
    elif outcome == "paper_win" and (pnl or 0.0) > 0:
        decision = "soft_positive_needs_more_prior"
        next_action = "collect more similar closes before strict-review"
    else:
        decision = "do_not_promote_after_closeout"
        next_action = "settled truth or historical prior is not strong enough"

    return {
        "workstream": "soft_to_strict_review_rule",
        "icao": row.get("icao"),
        "lane": row.get("lane"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "strategy_bucket": row.get("strategy_bucket"),
        "pending_reason": reason,
        "paper_outcome": row.get("paper_outcome"),
        "historical_prior": prior,
        "decision": decision,
        "next_action": next_action,
        "promotion_target": "strict_review_only",
        "read_only": True,
    }


def replay_key(row: Mapping[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(row.get("icao") or ""),
        str(row.get("strategy") or ""),
        str(row.get("side") or ""),
        str(row.get("strategy_bucket") or ""),
    )


def p2_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        out.append(
            {
                "workstream": "p2_money_repair",
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "lead_gap": row.get("lead_gap"),
                "gaps": row.get("gaps"),
                "operator_repair_track": row.get("operator_repair_track"),
                "gap_board_next_action": row.get("gap_board_next_action"),
                "decision": "repair_before_promotion",
                "next_action": row.get("next_action"),
                "closure_criterion": row.get("closure_criterion"),
                "what_it_means_for_head": row.get("what_it_means_for_head"),
                "candidate_selection_repair_class": row.get("candidate_selection_repair_class"),
                "candidate_selection_repair_action": row.get("candidate_selection_repair_action"),
                "candidate_selection_closure_criterion": row.get("candidate_selection_closure_criterion"),
                "candidate_selection_decision_basis": row.get("candidate_selection_decision_basis"),
                "station_prior_verdict": row.get("station_prior_verdict"),
                "station_source_scope": row.get("station_source_scope"),
                "station_sample_n": row.get("station_sample_n"),
                "station_primary_bucket_rate": row.get("station_primary_bucket_rate"),
                "station_neighbor_bucket_rate": row.get("station_neighbor_bucket_rate"),
                "read_only": True,
            }
        )
    return out


def tg_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        if str(row.get("row_state") or "") == "telegram_ready":
            decision = "tg_ready_by_current_gate"
            next_action = "do not override; let strict Telegram watcher handle freshness"
        else:
            decision = "keep_review_or_blocked"
            next_action = row.get("primary_next_action")
        out.append(
            {
                "workstream": "telegram_review_blocker",
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "row_state": row.get("row_state"),
                "strategy": row.get("strategy"),
                "strategy_core_gate": row.get("strategy_core_gate"),
                "decision": decision,
                "next_action": next_action,
                "unblock_criterion": row.get("telegram_unblock_criterion"),
                "read_only": True,
            }
        )
    return out


def freshness_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    s = summary(payload)
    status = str(s.get("status") or "unknown")
    severity = str(s.get("severity") or "unknown")
    if status == "fresh" and severity == "OK":
        decision = "freshness_ok"
        next_action = "keep watchdog active"
    else:
        decision = "repair_freshness_before_closeout_judgment"
        next_action = str(s.get("next_action") or "rerun freshness/queue before trusting closeout boards")
    return [
        {
            "workstream": "evidence_freshness",
            "component": "weather_core_watch_evidence_queue",
            "status": status,
            "severity": severity,
            "queue_age_sec": s.get("queue_age_sec"),
            "decision": decision,
            "next_action": next_action,
            "read_only": True,
        }
    ]


def quality_focus_rows(payload: Mapping[str, Any], *, limit: int = 5) -> list[dict[str, Any]]:
    concrete_rows: list[dict[str, Any]] = []
    global_rows: list[dict[str, Any]] = []
    priority_rank = {"P0": 0, "P1": 1}
    domain_rank = {
        "go_no_go_watch": 0,
        "brain_gap_repair": 1,
        "current_probability_context": 2,
        "source_quality_execution": 3,
        "forecast_calibration": 4,
        "calibration_hardening": 5,
    }
    for row in rows(payload):
        priority = str(row.get("priority") or "").strip().upper()
        if priority not in {"P0", "P1"}:
            continue
        next_action = str(row.get("next_action") or "")
        operator_basis = str(row.get("operator_decision_basis") or "")
        quality_wait = bool(row.get("truth_wait")) or next_action.startswith("wait ") or "truth_wait=" in operator_basis
        domain = str(row.get("domain") or "")
        issue = str(row.get("issue") or "")
        candidate_selection_class = str(row.get("candidate_selection_repair_class") or "").strip()
        quality_shadow = domain in {"forecast_calibration", "calibration_hardening"} or "shadow" in next_action.lower()
        quality_review = (
            domain == "current_probability_context"
            and (
                "core_market_not_confirming_strategy" in issue
                or "keep TG strict" in next_action
                or "keep TG/live strict" in operator_basis
            )
        )
        current_go_no_go = domain == "go_no_go_watch" and (
            issue.startswith("current:") or str(row.get("go_no_go_blocker_scope") or "") == "current"
        )
        actionability_rank = 0 if candidate_selection_class or current_go_no_go else domain_rank.get(domain, 9)
        candidate_selection_action = (
            row.get("candidate_selection_repair_action") or next_action
            if candidate_selection_class
            else None
        )
        focus_row = {
            "workstream": "quality_operator_focus",
            "icao": row.get("icao"),
            "priority": priority,
            "domain": row.get("domain"),
            "issue": row.get("issue"),
            "decision": (
                "wait_for_quality_evidence_before_repair"
                if quality_wait
                else "review_quality_focus_before_promotion"
                if quality_review
                else "repair_quality_focus_before_promotion"
            ),
            "next_action": next_action,
            "closure_criterion": row.get("closure_criterion"),
            "operator_decision_basis": operator_basis or None,
            "candidate_selection_repair_class": candidate_selection_class or None,
            "candidate_selection_repair_action": candidate_selection_action,
            "actionability_rank": actionability_rank,
            "quality_wait": quality_wait,
            "quality_review": quality_review,
            "quality_shadow": quality_shadow,
            "read_only": True,
        }
        icao = str(row.get("icao") or "").strip().upper()
        if icao == "ALL":
            global_rows.append(focus_row)
        else:
            concrete_rows.append(focus_row)

    def focus_sort_key(row: Mapping[str, Any]) -> tuple[bool, int, int, str]:
        actionability = row.get("actionability_rank")
        return (
            bool(row.get("quality_wait")),
            int(actionability) if actionability is not None else 9,
            priority_rank.get(str(row.get("priority") or ""), 9),
            str(row.get("icao") or ""),
        )

    concrete_rows.sort(key=focus_sort_key)
    global_rows.sort(key=focus_sort_key)
    return (concrete_rows + global_rows)[:limit]


def source_runtime_sampling_rows(payload: Mapping[str, Any], *, limit: int = 5) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        action = str(row.get("action") or "")
        repair_status = str(row.get("repair_status") or "")
        row_scope = str(row.get("row_scope") or "")
        if row_scope != "runtime_repair_execution":
            continue
        if action not in {"monitor_clean_samples", "source_c_evidence_upgrade", "clear_to_watch_review"} and repair_status not in {
            "collecting_clean_samples",
            "repair_ready_to_clear_to_watch",
        }:
            continue
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        consecutive = row.get("consecutive_pass")
        required = row.get("required_clean_samples")
        if action == "clear_to_watch_review" or repair_status == "repair_ready_to_clear_to_watch":
            decision = "ready_for_operator_clear_to_watch"
            next_action = str(row.get("next_action") or row.get("action_detail") or "move from repair queue to watch review")
        else:
            decision = "collect_source_clean_samples"
            next_action = str(row.get("next_action") or row.get("action_detail") or "collect required clean samples before money review")
        out.append(
            {
                "workstream": "source_runtime_sampling",
                "icao": icao,
                "priority": row.get("priority"),
                "repair_status": repair_status,
                "repair_lane": row.get("repair_lane"),
                "action": action,
                "decision": decision,
                "next_action": next_action,
                "closure_criterion": row.get("closure_criterion"),
                "operator_decision_basis": row.get("operator_decision_basis"),
                "source_quality_consecutive_pass": consecutive,
                "source_quality_required_clean_samples": required,
                "source_quality_clean_samples_remaining": row.get("clean_samples_remaining"),
                "source_quality_sample_counted": row.get("sample_counted"),
                "source_quality_duplicate_sample_suppressed": row.get("duplicate_sample_suppressed"),
                "source_quality_sample_window_state": row.get("sample_window_state"),
                "source_quality_sample_blockers": row.get("sample_blockers"),
                "source_quality_last_counted_at_utc": row.get("last_counted_at_utc"),
                "source_quality_next_sample_eligible_at_utc": row.get("next_sample_eligible_at_utc"),
                "read_only": True,
            }
        )
        if len(out) >= limit:
            break
    return out


def source_watch_followup_rows(payload: Mapping[str, Any], *, limit: int = 5) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        row_scope = str(row.get("row_scope") or "")
        if row_scope != "source_drilldown_watch_followup":
            continue
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        immediate_state = str(row.get("immediate_operator_state") or "")
        action = str(row.get("action") or "")
        if immediate_state == "repair_review_ready":
            decision = "review_source_replay_tail_before_paper_quality"
        else:
            decision = "wait_source_tail_truth_or_timing"
        out.append(
            {
                "workstream": "source_watch_followup_tail",
                "icao": icao,
                "priority": row.get("priority"),
                "repair_status": row.get("repair_status"),
                "repair_lane": row.get("repair_lane"),
                "action": action,
                "decision": decision,
                "next_action": row.get("next_action") or row.get("action_detail"),
                "closure_criterion": row.get("closure_criterion"),
                "operator_decision_basis": row.get("operator_decision_basis"),
                "source_quality_immediate_operator_state": immediate_state,
                "source_quality_replay_current_status": row.get("replay_current_status"),
                "source_quality_replay_operator_state": row.get("replay_operator_state"),
                "source_quality_replay_evidence_state": row.get("replay_evidence_state"),
                "source_quality_sample_blockers": row.get("sample_blockers"),
                "source_quality_source_flags": row.get("source_flags"),
                "read_only": True,
            }
        )
        if len(out) >= limit:
            break
    return out


def strict_flow_frontier_rows(payload: Mapping[str, Any], *, limit: int = 5) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in summary(payload).get("strict_flow_repair_worklist") or []:
        if not isinstance(item, Mapping):
            continue
        repair_class = str(item.get("repair_class") or "").strip()
        if not repair_class:
            continue
        affected = [str(icao) for icao in (item.get("affected_icaos") or []) if str(icao)]
        timing_masked = repair_class.startswith("timing_masked_watch:")
        gap = str(item.get("gap") or "")
        closeout_wait = gap == "soft_money_lane_wait_closeout" or repair_class.endswith(
            ":soft_money_lane_wait_closeout"
        )
        if closeout_wait:
            decision = "wait_for_soft_money_lane_closeout"
        elif timing_masked:
            decision = "wait_for_entry_window_before_strict_repair"
        else:
            decision = "repair_strict_effective_flow_before_promotion"
        bucket_contexts = [
            context
            for context in (item.get("bucket_contexts") or [])
            if isinstance(context, Mapping)
        ]
        if not bucket_contexts:
            bucket_contexts = bucket_contexts_from_strict_rows(
                payload,
                repair_class=repair_class,
                affected_icaos=affected,
            )
        first_bucket = bucket_contexts[0] if bucket_contexts else {}
        bucket_summary = None
        bucket_delta = first_bucket.get("bucket_delta")
        show_bucket_summary = bool(first_bucket.get("bucket_path")) and not (
            closeout_wait and bucket_delta in (0, 0.0, "0", "0.0")
        )
        if show_bucket_summary:
            bucket_summary = (
                f"bucket {first_bucket.get('bucket_path')}, delta {bucket_delta}"
                if bucket_delta not in (None, "")
                else f"bucket {first_bucket.get('bucket_path')}"
            )
        out.append(
            {
                "workstream": "strict_effective_flow_frontier",
                "icao": affected[0] if affected else None,
                "affected_icaos": affected,
                "priority": item.get("priority"),
                "repair_class": repair_class,
                "gap": item.get("gap"),
                "decision": decision,
                "next_action": item.get("next_action"),
                "what_it_means_for_head": item.get("meaning"),
                "rows_count": item.get("rows"),
                "bucket_contexts": bucket_contexts,
                "bucket_summary": bucket_summary,
                "timing_masked": timing_masked,
                "read_only": True,
            }
        )
        if len(out) >= limit:
            break
    return out


def bucket_contexts_from_strict_rows(
    payload: Mapping[str, Any],
    *,
    repair_class: str,
    affected_icaos: list[str],
) -> list[Mapping[str, Any]]:
    affected = {icao.strip().upper() for icao in affected_icaos if icao.strip()}
    contexts: list[Mapping[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for row in rows(payload):
        row_repair_class = str(row.get("timing_masked_repair_class") or "").strip()
        if row_repair_class != repair_class:
            continue
        icao = str(row.get("icao") or "").strip().upper()
        if affected and icao not in affected:
            continue
        strategy_bucket = bucket_int(row.get("strategy_bucket"))
        candidate_bucket = bucket_int(row.get("price_context_candidate_bucket"))
        primary_bucket = bucket_int(row.get("price_context_primary_bucket"))
        if strategy_bucket is None and candidate_bucket is None and primary_bucket is None:
            continue
        key = (
            icao,
            row.get("strategy"),
            row.get("side"),
            strategy_bucket,
            candidate_bucket,
            primary_bucket,
        )
        if key in seen:
            continue
        seen.add(key)
        bucket_path = (
            f"{strategy_bucket}->{candidate_bucket}"
            if strategy_bucket is not None and candidate_bucket is not None
            else None
        )
        contexts.append(
            {
                "icao": icao,
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "strategy_bucket": strategy_bucket,
                "candidate_bucket": candidate_bucket,
                "primary_bucket": primary_bucket,
                "bucket_path": bucket_path,
                "bucket_delta": (
                    candidate_bucket - strategy_bucket
                    if strategy_bucket is not None and candidate_bucket is not None
                    else None
                ),
                "primary_bucket_delta": (
                    primary_bucket - strategy_bucket
                    if strategy_bucket is not None and primary_bucket is not None
                    else None
                ),
                "candidate_bucket_link_status": row.get("price_context_candidate_bucket_link_status"),
                "candidate_bucket_source": row.get("price_context_candidate_bucket_source"),
                "market_status": row.get("price_context_market_status"),
                "missing_quote_bucket": row.get("price_context_missing_quote_bucket"),
                "quoted_candidate_bucket": row.get("price_context_quoted_candidate_bucket"),
                "quote_gap_type": row.get("price_context_quote_gap_type"),
                "timing_masked_repair_class": row_repair_class,
            }
        )
    return contexts


def build_payload(
    *,
    closeout_diagnostic_json: Path = CLOSEOUT_DIAGNOSTIC_JSON,
    paper_json: Path = PAPER_JSON,
    p2_json: Path = P2_JSON,
    tg_blocker_json: Path = TG_BLOCKER_JSON,
    strict_signal_json: Path = STRICT_SIGNAL_JSON,
    freshness_json: Path = FRESHNESS_JSON,
    soft_control_json: Path = SOFT_CONTROL_JSON,
    money_lane_json: Path = MONEY_LANE_JSON,
    quality_json: Path = QUALITY_JSON,
    source_quality_execution_json: Path = SOURCE_QUALITY_EXECUTION_JSON,
    historical_prior_json: Path = HISTORICAL_PRIOR_JSON,
    historical_coverage_json: Path = HISTORICAL_COVERAGE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    diagnostic_payload = read_json(closeout_diagnostic_json)
    diagnostic_rows = rows(diagnostic_payload)
    paper_rows = rows(read_json(paper_json))
    historical_prior_by_icao = by_icao(read_json(historical_prior_json))
    historical_coverage_by_icao = by_icao(read_json(historical_coverage_json))
    replay = build_replay_rows(diagnostic_rows, paper_rows, historical_prior_by_icao, historical_coverage_by_icao)
    replay_by_key = {replay_key(row): row for row in replay}
    money_strategies = money_lane_strategies(read_json(money_lane_json))

    soft_rules = [
        soft_rule(row, money_strategies, replay_by_key)
        for row in diagnostic_rows
        if row.get("lane") == SOFT_LANE
    ]
    p2 = p2_rows(load_p2_money_repair_payload(p2_json=p2_json, generated_at_utc=generated_at_utc))
    tg = tg_rows(read_json(tg_blocker_json))
    strict_frontier = strict_flow_frontier_rows(read_json(strict_signal_json))
    freshness = freshness_rows(read_json(freshness_json))
    source_quality_execution_payload = load_source_quality_execution_payload(
        source_quality_execution_json=source_quality_execution_json,
        generated_at_utc=generated_at_utc,
    )
    source_runtime_sampling = source_runtime_sampling_rows(source_quality_execution_payload)
    source_watch_followups = source_watch_followup_rows(source_quality_execution_payload)
    quality_focus = quality_focus_rows(read_json(quality_json))

    all_rows = (
        freshness
        + source_runtime_sampling
        + source_watch_followups
        + strict_frontier
        + quality_focus
        + p2
        + tg
        + soft_rules
        + replay
    )
    by_workstream = Counter(str(row.get("workstream")) for row in all_rows)
    by_decision = Counter(str(row.get("decision")) for row in all_rows)
    soft_by_decision = Counter(str(row.get("decision")) for row in soft_rules)
    replay_by_prior = Counter(str(row.get("prior_verdict")) for row in replay)
    replay_by_station_prior = Counter(str(row.get("station_prior_verdict")) for row in replay)
    replay_by_station_context = Counter(str(row.get("station_prior_context")) for row in replay)
    p2_by_gap = Counter(str(row.get("lead_gap")) for row in p2 if row.get("lead_gap"))
    p2_by_operator_repair_track = Counter(
        str(row.get("operator_repair_track") or "unknown") for row in p2
    )
    p2_candidate_selection_rows = [
        row for row in p2 if str(row.get("candidate_selection_repair_class") or "").strip()
    ]
    quality_candidate_selection_rows = [
        row for row in quality_focus if str(row.get("candidate_selection_repair_class") or "").strip()
    ]
    candidate_selection_rows = p2_candidate_selection_rows + quality_candidate_selection_rows
    candidate_selection_by_class = Counter(
        str(row.get("candidate_selection_repair_class") or "") for row in candidate_selection_rows
    )
    candidate_selection_by_action = Counter(
        str(row.get("candidate_selection_repair_action") or "") for row in candidate_selection_rows
    )
    tg_by_state = Counter(str(row.get("row_state")) for row in tg if row.get("row_state"))
    quality_focus_by_priority = Counter(str(row.get("priority") or "unknown") for row in quality_focus)
    quality_focus_by_domain = Counter(str(row.get("domain") or "unknown") for row in quality_focus)
    blocking_source_runtime = [
        row for row in source_runtime_sampling if source_runtime_row_blocks_phase(row)
    ]
    source_runtime_sampling_by_decision = Counter(str(row.get("decision") or "unknown") for row in source_runtime_sampling)
    source_watch_followup_by_decision = Counter(
        str(row.get("decision") or "unknown") for row in source_watch_followups
    )
    strict_frontier_by_class = Counter(str(row.get("repair_class") or "unknown") for row in strict_frontier)
    diag_summary = summary(diagnostic_payload)
    soft_summary = summary(read_json(soft_control_json))
    freshness_summary = summary(read_json(freshness_json))

    immediate_actions: list[str] = []
    if str(freshness_summary.get("severity") or "") != "OK":
        immediate_actions.append(str(freshness_summary.get("next_action") or "repair evidence freshness"))
    passive_source_action: str | None = None
    if source_runtime_sampling:
        top_source = source_runtime_sampling[0]
        consecutive = top_source.get("source_quality_consecutive_pass")
        required = top_source.get("source_quality_required_clean_samples")
        sample_state = f" ({consecutive}/{required} clean)" if consecutive is not None and required is not None else ""
        next_eligible = top_source.get("source_quality_next_sample_eligible_at_utc")
        top_next_action = str(top_source.get("next_action") or "")
        eligible_suffix = (
            f"; next eligible {next_eligible}"
            if next_eligible and str(next_eligible) not in top_next_action
            else ""
        )
        source_action = (
            f"continue source runtime sampling: {top_source.get('icao')}{sample_state} - "
            f"{top_next_action}{eligible_suffix}"
        )
        if blocking_source_runtime:
            immediate_actions.append(source_action)
        else:
            passive_source_action = source_action
    if source_watch_followups:
        top_followup = source_watch_followups[0]
        followup_state = str(top_followup.get("source_quality_immediate_operator_state") or "")
        followup_blocks_phase = source_watch_followup_row_blocks_phase(top_followup)
        followup_prefix = (
            "wait on source watch follow-up tail"
            if followup_state.startswith("wait_")
            else "resolve source watch follow-up tail"
        )
        followup_action = (
            f"{followup_prefix}: {top_followup.get('icao')} "
            f"({top_followup.get('action')}) - {top_followup.get('next_action')}"
        )
        if followup_blocks_phase:
            immediate_actions.append(followup_action)
        else:
            passive_source_action = followup_action
    if strict_frontier:
        top_strict = strict_frontier[0]
        strict_gap = str(top_strict.get("gap") or "")
        strict_repair_class = str(top_strict.get("repair_class") or "")
        if strict_gap == "soft_money_lane_wait_closeout" or strict_repair_class.endswith(
            ":soft_money_lane_wait_closeout"
        ):
            strict_prefix = "wait on strict/soft closeout frontier"
        elif top_strict.get("timing_masked"):
            strict_prefix = "wait on strict effective-flow frontier"
        else:
            strict_prefix = "repair strict effective-flow frontier"
        bucket_suffix = f" ({top_strict.get('bucket_summary')})" if top_strict.get("bucket_summary") else ""
        immediate_actions.append(
            f"{strict_prefix}: {top_strict.get('repair_class')} "
            f"@ {top_strict.get('icao')}{bucket_suffix} - {top_strict.get('next_action')}"
        )
    if passive_source_action:
        immediate_actions.append(passive_source_action)
    if quality_focus:
        top_quality = quality_focus[0]
        if top_quality.get("quality_wait"):
            quality_prefix = "wait on quality focus"
        elif top_quality.get("quality_review"):
            quality_prefix = "review quality focus"
        elif top_quality.get("quality_shadow"):
            quality_prefix = "review shadow quality focus"
        else:
            quality_prefix = "repair top quality focus"
        immediate_actions.append(
            f"{quality_prefix}: {top_quality.get('priority')} {top_quality.get('domain')} "
            f"{top_quality.get('icao')} - {top_quality.get('next_action')}"
        )
    if p2:
        top_p2 = p2[0]
        p2_context = " ".join(
            str(item)
            for item in (
                top_p2.get("icao"),
                top_p2.get("lead_gap") or top_p2.get("operator_repair_track"),
            )
            if item not in (None, "")
        )
        suffix = f": {p2_context}" if p2_context else ""
        immediate_actions.append(
            f"repair top P2 money gap{suffix} - {top_p2.get('next_action') or 'repair top P2 blocker'}"
        )
    if tg:
        immediate_actions.append("keep Telegram strict; repair review blockers upstream")
    if soft_rules:
        immediate_actions.append("wait for soft closeout before any strict-review promotion")
    if replay and replay_by_prior.get("no_similar_closed_prior", 0):
        immediate_actions.append("backfill or replay similar historical cases for no-prior rows")

    phase, checkpoint = operational_phase(
        freshness_summary=freshness_summary,
        source_runtime_sampling=source_runtime_sampling,
        source_watch_followups=source_watch_followups,
        strict_frontier=strict_frontier,
        quality_focus=quality_focus,
        p2=p2,
        tg=tg,
        soft_rules=soft_rules,
    )
    generated = generated_at_utc or now_utc()
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_brain_parallel_hardening_board",
        "read_only": True,
        "money_allowed_by_this_report": False,
        "telegram_sent": 0,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "generated_at_utc": generated,
            "rows": len(all_rows),
            "by_workstream": dict(by_workstream),
            "by_decision": dict(by_decision),
            "strict_supported_rows": diag_summary.get("strict_supported_rows"),
            "soft_supported_rows": diag_summary.get("soft_supported_rows"),
            "strict_closed_rows": diag_summary.get("strict_closed_rows"),
            "soft_closed_rows": diag_summary.get("soft_closed_rows"),
            "soft_control_verdict": soft_summary.get("soft_support_verdict"),
            "soft_rules_by_decision": dict(soft_by_decision),
            "quality_focus_rows": len(quality_focus),
            "quality_focus_icaos": [str(row.get("icao")) for row in quality_focus if row.get("icao")],
            "quality_focus_by_priority": dict(quality_focus_by_priority),
            "quality_focus_by_domain": dict(quality_focus_by_domain),
            "source_runtime_sampling_rows": len(source_runtime_sampling),
            "source_runtime_blocking_rows": len(blocking_source_runtime),
            "source_runtime_sampling_icaos": [str(row.get("icao")) for row in source_runtime_sampling if row.get("icao")],
            "source_runtime_sampling_by_decision": dict(source_runtime_sampling_by_decision),
            "source_watch_followup_rows": len(source_watch_followups),
            "source_watch_followup_icaos": [str(row.get("icao")) for row in source_watch_followups if row.get("icao")],
            "source_watch_followup_by_decision": dict(source_watch_followup_by_decision),
            "strict_frontier_rows": len(strict_frontier),
            "strict_frontier_icaos": [str(row.get("icao")) for row in strict_frontier if row.get("icao")],
            "strict_frontier_repair_classes": dict(strict_frontier_by_class),
            "p2_rows": len(p2),
            "p2_by_gap": dict(p2_by_gap),
            "p2_by_operator_repair_track": dict(p2_by_operator_repair_track),
            "candidate_selection_repair_rows": len(candidate_selection_rows),
            "candidate_selection_repair_icaos": [str(row.get("icao")) for row in candidate_selection_rows],
            "candidate_selection_repair_classes": dict(candidate_selection_by_class),
            "candidate_selection_repair_actions": dict(candidate_selection_by_action),
            "telegram_rows": len(tg),
            "telegram_by_state": dict(tg_by_state),
            "replay_rows": len(replay),
            "replay_by_prior": dict(replay_by_prior),
            "replay_by_station_prior": dict(replay_by_station_prior),
            "replay_by_station_context": dict(replay_by_station_context),
            "freshness_status": freshness_summary.get("status"),
            "freshness_severity": freshness_summary.get("severity"),
            "queue_age_sec": freshness_summary.get("queue_age_sec"),
            "operational_phase": phase,
            "operator_checkpoint": checkpoint,
            "immediate_next_actions": immediate_actions,
            "top_actions": immediate_actions,
        },
        "rows": all_rows,
        "source_paths": {
            "closeout_diagnostic_json": str(closeout_diagnostic_json),
            "paper_json": str(paper_json),
            "p2_json": str(p2_json),
            "tg_blocker_json": str(tg_blocker_json),
            "strict_signal_json": str(strict_signal_json),
            "freshness_json": str(freshness_json),
            "soft_control_json": str(soft_control_json),
            "money_lane_json": str(money_lane_json),
            "quality_json": str(quality_json),
            "source_quality_execution_json": str(source_quality_execution_json),
            "historical_prior_json": str(historical_prior_json),
            "historical_coverage_json": str(historical_coverage_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# Weather Brain Parallel Hardening Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only hardening**. No Telegram sends, no live flags, no risk-limit changes, no orders.",
        "",
        f"- Strict supported: **{s.get('strict_supported_rows')}**, closed **{s.get('strict_closed_rows')}**",
        f"- Soft supported: **{s.get('soft_supported_rows')}**, closed **{s.get('soft_closed_rows')}**",
        f"- Soft verdict: **{s.get('soft_control_verdict')}**",
        f"- Freshness: **{s.get('freshness_status')} / {s.get('freshness_severity')}**, queue_age_sec `{s.get('queue_age_sec')}`",
        f"- P2 rows: **{s.get('p2_rows')}** `{s.get('p2_by_gap')}`",
        f"- Candidate selection repairs: **{s.get('candidate_selection_repair_rows')}** `{s.get('candidate_selection_repair_icaos')}`",
        f"- Telegram states: `{s.get('telegram_by_state')}`",
        f"- Replay priors: `{s.get('replay_by_prior')}`",
        f"- Station priors: `{s.get('replay_by_station_prior')}`",
        f"- Immediate actions: `{s.get('immediate_next_actions')}`",
        "",
        "| Workstream | ICAO/Component | Decision | Next action | Extra |",
        "|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        name = row.get("icao") or row.get("component") or ""
        extra = row.get("lead_gap") or row.get("row_state") or row.get("prior_verdict") or row.get("status") or ""
        lines.append(
            "| {workstream} | `{name}` | `{decision}` | {next_action} | `{extra}` |".format(
                workstream=row.get("workstream"),
                name=name,
                decision=row.get("decision"),
                next_action=row.get("next_action"),
                extra=extra,
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "workstream",
    "icao",
    "component",
    "lane",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "decision",
    "next_action",
    "priority",
    "repair_class",
    "gap",
    "affected_icaos",
    "rows_count",
    "what_it_means_for_head",
    "domain",
    "issue",
    "closure_criterion",
    "operator_decision_basis",
    "repair_status",
    "repair_lane",
    "action",
    "source_quality_consecutive_pass",
    "source_quality_required_clean_samples",
    "source_quality_clean_samples_remaining",
    "source_quality_sample_counted",
    "source_quality_duplicate_sample_suppressed",
    "source_quality_sample_window_state",
    "source_quality_last_counted_at_utc",
    "source_quality_next_sample_eligible_at_utc",
    "source_quality_immediate_operator_state",
    "source_quality_replay_current_status",
    "source_quality_replay_operator_state",
    "source_quality_replay_evidence_state",
    "source_quality_sample_blockers",
    "source_quality_source_flags",
    "pending_reason",
    "lead_gap",
    "row_state",
    "status",
    "severity",
    "queue_age_sec",
    "prior_verdict",
    "station_prior_context",
    "station_prior_verdict",
    "station_source_scope",
    "station_sample_n",
    "station_coverage_status",
    "promotion_target",
]


def write_csv(path: Path, rows_out: list[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows_out:
            writer.writerow(dict(row))


def run_weather_brain_parallel_hardening_board(
    *,
    closeout_diagnostic_json: Path = CLOSEOUT_DIAGNOSTIC_JSON,
    paper_json: Path = PAPER_JSON,
    p2_json: Path = P2_JSON,
    tg_blocker_json: Path = TG_BLOCKER_JSON,
    strict_signal_json: Path = STRICT_SIGNAL_JSON,
    freshness_json: Path = FRESHNESS_JSON,
    soft_control_json: Path = SOFT_CONTROL_JSON,
    money_lane_json: Path = MONEY_LANE_JSON,
    quality_json: Path = QUALITY_JSON,
    source_quality_execution_json: Path = SOURCE_QUALITY_EXECUTION_JSON,
    historical_prior_json: Path = HISTORICAL_PRIOR_JSON,
    historical_coverage_json: Path = HISTORICAL_COVERAGE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        closeout_diagnostic_json=closeout_diagnostic_json,
        paper_json=paper_json,
        p2_json=p2_json,
        tg_blocker_json=tg_blocker_json,
        strict_signal_json=strict_signal_json,
        freshness_json=freshness_json,
        soft_control_json=soft_control_json,
        money_lane_json=money_lane_json,
        quality_json=quality_json,
        source_quality_execution_json=source_quality_execution_json,
        historical_prior_json=historical_prior_json,
        historical_coverage_json=historical_coverage_json,
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> None:
    payload = run_weather_brain_parallel_hardening_board()
    print(f"weather_brain_parallel_hardening_board {json.dumps(payload.get('summary', {}), ensure_ascii=False, sort_keys=True)}")


if __name__ == "__main__":
    main()
