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
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.source_quality_execution_board import build_payload as build_source_quality_execution_payload  # noqa: E402
from scripts.tempxline_protective_overlay_board import build_payload as build_tempxline_protective_payload  # noqa: E402
from scripts.weather_brain_p2_money_repair_worklist import build_payload as build_p2_money_repair_payload  # noqa: E402
from scripts.weather_brain_parallel_hardening_support import (  # noqa: E402
    SOFT_LANE,
    by_icao,
    build_replay_rows,
    freshness_rows,
    money_lane_strategies,
    p2_rows,
    quality_focus_rows,
    replay_key,
    rows,
    safe_float,
    soft_rule,
    source_runtime_row_blocks_phase,
    source_runtime_sampling_rows,
    source_watch_followup_row_blocks_phase,
    source_watch_followup_rows,
    strict_flow_frontier_rows,
    summary,
    tg_rows,
)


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
TEMPXLINE_PROTECTIVE_JSON = ANALYSIS_DIR / "tempxline_protective_overlay_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_parallel_hardening_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_parallel_hardening_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_parallel_hardening_board.csv"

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


def load_tempxline_protective_payload(
    *,
    tempxline_protective_json: Path,
    strict_signal_json: Path,
    generated_at_utc: str | None,
) -> Mapping[str, Any]:
    if tempxline_protective_json != TEMPXLINE_PROTECTIVE_JSON:
        return read_json(tempxline_protective_json)
    try:
        return build_tempxline_protective_payload(
            strict_signal_json=strict_signal_json,
            generated_at_utc=generated_at_utc,
        )
    except Exception:
        return read_json(tempxline_protective_json)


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
    tempxline_protective_json: Path = TEMPXLINE_PROTECTIVE_JSON,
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
    tempxline_protective_payload = load_tempxline_protective_payload(
        tempxline_protective_json=tempxline_protective_json,
        strict_signal_json=strict_signal_json,
        generated_at_utc=generated_at_utc,
    )
    source_runtime_sampling = source_runtime_sampling_rows(source_quality_execution_payload)
    source_watch_followups = source_watch_followup_rows(source_quality_execution_payload)
    quality_focus = quality_focus_rows(read_json(quality_json))
    tempxline_protective_rows = rows(tempxline_protective_payload)
    tempxline_flagged_rows = [
        row for row in tempxline_protective_rows
        if str(row.get("decision") or "") != "no_extra_protective_flag"
    ]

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
        + tempxline_flagged_rows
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
    tempxline_by_decision = Counter(str(row.get("decision") or "unknown") for row in tempxline_flagged_rows)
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
    if tempxline_flagged_rows:
        immediate_actions.append("apply TempXline protective overlay as veto/watch context only; do not grant trade permission")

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
            "tempxline_protective_rows": len(tempxline_protective_rows),
            "tempxline_protective_flagged_rows": len(tempxline_flagged_rows),
            "tempxline_protective_by_decision": dict(tempxline_by_decision),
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
            "tempxline_protective_json": str(tempxline_protective_json),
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
        f"- TempXline protective flags: **{s.get('tempxline_protective_flagged_rows')}** `{s.get('tempxline_protective_by_decision')}`",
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
    "protective_reasons",
    "market_lag_watch_class",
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
    tempxline_protective_json: Path = TEMPXLINE_PROTECTIVE_JSON,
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
        tempxline_protective_json=tempxline_protective_json,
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
