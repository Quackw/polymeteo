#!/usr/bin/env python3
"""Board for Wellington-like strict paper signals.

This is read-only. It does not send Telegram messages, place orders, change
live flags, or change risk limits. The board identifies strict paper rows that
are clean enough to be shown as operator-watch Telegram candidates if a separate
sender is enabled later.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.weather_brain_strict_signal_context import (  # noqa: E402,F401
    LOCAL_TIMEZONE_FALLBACKS,
    current_decision_source_trust,
    local_hour,
    parse_dt,
    source_diagnostic_class,
)
from scripts.weather_brain_strict_signal_io import (  # noqa: E402,F401
    now_utc,
    ratio,
    read_json,
    rows,
    rows_by_icao,
    rows_by_icao_date,
    rows_by_icao_date_strategy,
    rows_grouped_by_icao_date,
    safe_float,
    safe_int,
    timing_summary,
    top_counter_rows,
)
from scripts.weather_brain_strict_review_backlog import (  # noqa: E402,F401
    strict_review_backlog_detail,
    strict_review_backlog_quality_decisions,
    strict_review_loss_details,
)
from scripts.weather_brain_strict_price_context import (  # noqa: E402
    preflip_candidate_market,
    preflip_strategy_alignment_market,
    price_context_diagnostic_class,
    price_diagnostic_class,
    price_relevance_class,
    price_required_for_strict_watch,
)
from scripts.weather_brain_strict_price_operator_detail import price_default_operator_detail  # noqa: E402,F401
from scripts.weather_brain_strict_repair_classes import (  # noqa: E402
    effective_flow_blocker_class,
    price_context_repair_class,
    source_repair_class,
    underlying_repair_class,
)
from scripts.weather_brain_strict_signal_outputs import (  # noqa: E402,F401
    CSV_FIELDS,
    render_markdown,
    write_outputs as write_strict_signal_outputs,
)
from scripts.weather_brain_strict_flow_repair_worklist import (  # noqa: E402,F401
    active_effective_flow_repair_detail,
    repair_worklist_item,
    sample_icaos,
    strict_flow_repair_worklist,
    timing_masked_watch_repair_detail,
)
from scripts.weather_brain_strict_signal_candidate_helpers import (  # noqa: E402,F401
    bucket_delta,
    effective_flow_blocker_subclass,
    effective_next_action,
    timing_masked_post_window_blockers,
)
from scripts.weather_brain_strict_timing_diagnostics import (  # noqa: E402
    timing_allowed_core_repair_detail as strict_timing_allowed_core_repair_detail,
    timing_allowed_failure_detail as strict_timing_allowed_failure_detail,
    timing_allowed_non_candidate_details as strict_timing_allowed_non_candidate_details,
)
from scripts.weather_brain_go_no_go_helpers import current_money_lane_watchlist  # noqa: E402
from scripts.weather_brain_strict_signal_payload import (  # noqa: E402
    candidate_row,
    signal_blockers,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
SOURCE_CONFLICT_JSON = ANALYSIS_DIR / "source_conflict_resolution_board.json"
PRE_FLIP_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
DECISION_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
CITY_TIMING_JSON = ANALYSIS_DIR / "weather_brain_city_entry_timing_board.json"
TELEGRAM_BLOCKER_JSON = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.json"
SOURCE_RELIABILITY_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.csv"

STRICT_PERMISSION = "paper_sim_weather_supported"
PENDING_OUTCOME = "paper_pending_truth"
CLOSED_OUTCOMES = {"paper_win", "paper_loss"}
MONEY_LANE_STRATEGIES = {"confirmed_bucket_lag", "pre_peak_stall_upper_NO"}
ALLOWED_GATES = {"weather_brain_primary_aligned", "profile_supports_upper_no_caution"}
CURRENT_STRICT_READY_BRAIN_VERDICTS = {
    "brain_bucket_hold_market_catchup",
    "brain_weather_watch",
    "brain_pre_peak_runner_watch",
}
MAX_TG_WATCH_LOCAL_HOUR = 16.5


def merge_current_watch_focus(
    rows_: list[dict[str, Any]],
    *,
    telegram_payload: Mapping[str, Any],
    source_reliability_by_icao: Mapping[str, Mapping[str, Any]],
) -> None:
    telegram_blocker_by_icao: dict[str, list[Mapping[str, Any]]] = {}
    for blocker_row in rows(telegram_payload):
        icao = str(blocker_row.get("icao") or "").strip().upper()
        if not icao:
            continue
        telegram_blocker_by_icao.setdefault(icao, []).append(blocker_row)

    watch_focus = current_money_lane_watchlist(
        rows_,
        MONEY_LANE_STRATEGIES,
        telegram_blocker_by_icao,
        source_reliability_by_icao,
        limit=max(100, len(rows_)),
    )
    focus_by_key = {
        (
            str(item.get("icao") or "").strip().upper(),
            str(item.get("local_date") or "").strip(),
            str(item.get("strategy") or "").strip(),
        ): item
        for item in watch_focus
        if str(item.get("icao") or "").strip()
    }
    for row in rows_:
        key = (
            str(row.get("icao") or "").strip().upper(),
            str(row.get("local_date") or "").strip(),
            str(row.get("strategy") or "").strip(),
        )
        focus = focus_by_key.get(key)
        if not isinstance(focus, Mapping):
            continue
        for field in (
            "control_primary_blocker_class",
            "control_primary_next_action",
            "control_secondary_blockers",
            "post_timing_primary_blocker_class",
            "post_timing_primary_next_action",
            "post_timing_secondary_blockers",
            "post_timing_deferred_repair_class",
            "post_timing_deferred_repair_next_action",
            "source_first_strategy_without_bucket",
            "source_first_strategy_without_bucket_next_action",
            "current_repair_allowed",
            "post_timing_repair_candidate",
        ):
            if field in focus:
                row[field] = focus.get(field)


def summary_next_action(
    *,
    candidates: list[Mapping[str, Any]],
    flow_repair_worklist: list[Mapping[str, Any]],
    default_next_action: str,
) -> str:
    if candidates:
        return "operator may review these strict paper candidates; do not auto-send as live/TG trading recommendation"
    if flow_repair_worklist:
        lead = flow_repair_worklist[0]
        lead_action = str(lead.get("next_action") or "").strip()
        repair_class = str(lead.get("repair_class") or "").strip()
        affected_icaos = [
            str(icao).strip().upper()
            for icao in (lead.get("affected_icaos") or [])
            if str(icao).strip()
        ]
        if lead_action and repair_class:
            suffix = f"leading strict repair: {repair_class}"
            if affected_icaos:
                suffix = f"{suffix} @ {', '.join(affected_icaos[:3])}"
            return f"{lead_action} ({suffix})"
        if lead_action:
            return lead_action
    return default_next_action


def timing_allowed_non_candidate_details(rows_: list[Mapping[str, Any]], *, limit: int = 20) -> list[dict[str, Any]]:
    return strict_timing_allowed_non_candidate_details(rows_, limit=limit)


def timing_allowed_failure_detail(row: Mapping[str, Any]) -> dict[str, Any]:
    return strict_timing_allowed_failure_detail(
        row,
        allowed_gates=ALLOWED_GATES,
        ready_brain_verdicts=CURRENT_STRICT_READY_BRAIN_VERDICTS,
    )


def timing_allowed_core_repair_detail(row: Mapping[str, Any]) -> dict[str, Any]:
    return strict_timing_allowed_core_repair_detail(
        row,
        allowed_gates=ALLOWED_GATES,
        ready_brain_verdicts=CURRENT_STRICT_READY_BRAIN_VERDICTS,
    )


def timing_masked_repair_summary(rows_: list[Mapping[str, Any]], *, limit: int = 20) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows_:
        repair_class = str(row.get("timing_masked_repair_class") or "").strip()
        if not repair_class:
            continue
        icao = str(row.get("icao") or "").strip().upper()
        item = grouped.setdefault(
            repair_class,
            {
                "repair_class": repair_class,
                "rows": 0,
                "affected_icaos": [],
                "gap": row.get("timing_masked_repair_gap"),
                "meaning": row.get("timing_masked_repair_detail"),
                "next_action": row.get("timing_masked_repair_next_action"),
            },
        )
        item["rows"] += 1
        if icao and icao not in item["affected_icaos"]:
            item["affected_icaos"].append(icao)

    return sorted(
        grouped.values(),
        key=lambda item: (
            -int(item.get("rows") or 0),
            str(item.get("repair_class") or ""),
        ),
    )[:limit]


def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    source_conflict_json: Path = SOURCE_CONFLICT_JSON,
    pre_flip_json: Path = PRE_FLIP_JSON,
    decision_json: Path = DECISION_JSON,
    city_timing_json: Path = CITY_TIMING_JSON,
    telegram_blocker_json: Path = TELEGRAM_BLOCKER_JSON,
    source_reliability_json: Path = SOURCE_RELIABILITY_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    paper_payload = read_json(paper_json)
    source_by_icao = rows_by_icao(read_json(source_conflict_json))
    preflip_by_icao_date = rows_by_icao_date(read_json(pre_flip_json))
    decision_by_icao = rows_by_icao(read_json(decision_json))
    source_reliability_by_icao = rows_by_icao(read_json(source_reliability_json))
    city_timing_payload = read_json(city_timing_json)
    city_timing_by_icao = rows_by_icao(city_timing_payload)
    city_timing_summary = timing_summary(city_timing_payload)
    telegram_payload = read_json(telegram_blocker_json)
    telegram_blocker_by_icao_date_strategy = rows_by_icao_date_strategy(telegram_payload)
    telegram_blockers_by_icao_date = rows_grouped_by_icao_date(telegram_payload)
    out_rows = [
        candidate_row(
            row,
            signal_blockers(
                row,
                generated_at_utc=generated,
                source_by_icao=source_by_icao,
                decision_by_icao=decision_by_icao,
                source_reliability_by_icao=source_reliability_by_icao,
                strict_permission=STRICT_PERMISSION,
                pending_outcome=PENDING_OUTCOME,
                money_lane_strategies=MONEY_LANE_STRATEGIES,
                allowed_gates=ALLOWED_GATES,
                current_strict_ready_brain_verdicts=CURRENT_STRICT_READY_BRAIN_VERDICTS,
                max_tg_watch_local_hour=MAX_TG_WATCH_LOCAL_HOUR,
            ),
            generated_at_utc=generated,
            source_by_icao=source_by_icao,
            preflip_by_icao_date=preflip_by_icao_date,
            city_timing_by_icao=city_timing_by_icao,
            telegram_blocker_by_icao_date_strategy=telegram_blocker_by_icao_date_strategy,
            telegram_blockers_by_icao_date=telegram_blockers_by_icao_date,
            decision_by_icao=decision_by_icao,
            source_reliability_by_icao=source_reliability_by_icao,
            max_tg_watch_local_hour=MAX_TG_WATCH_LOCAL_HOUR,
            timing_allowed_failure_detail_fn=timing_allowed_failure_detail,
            timing_allowed_core_repair_detail_fn=timing_allowed_core_repair_detail,
        )
        for row in rows(paper_payload)
    ]
    merge_current_watch_focus(
        out_rows,
        telegram_payload=telegram_payload,
        source_reliability_by_icao=source_reliability_by_icao,
    )
    current_filter_rows = [
        row for row in out_rows if str(row.get("effective_flow_blocker_class") or "") != "historical_local_date"
    ]
    candidates = [row for row in out_rows if row.get("strict_paper_signal_candidate")]
    by_blocker = Counter(blocker for row in out_rows for blocker in row.get("blockers") or [])
    by_price_diagnostic_class = Counter(str(row.get("price_diagnostic_class") or "unknown") for row in out_rows)
    by_price_relevance_class = Counter(str(row.get("price_relevance_class") or "unknown") for row in out_rows)
    by_price_context_repair_class = Counter(
        str(row.get("price_context_repair_class") or "unknown") for row in out_rows
    )
    by_source_diagnostic_class = Counter(str(row.get("source_diagnostic_class") or "unknown") for row in out_rows)
    by_source_repair_class = Counter(str(row.get("source_repair_class") or "unknown") for row in out_rows)
    by_diagnostic_blocker_class = Counter(
        str(row.get("diagnostic_blocker_class") or "unknown") for row in out_rows
    )
    by_underlying_repair_class = Counter(
        str(row.get("underlying_repair_class") or "unknown") for row in out_rows
        if str(row.get("diagnostic_blocker_class") or "") not in {"", "passed", "timing"}
    )
    by_diagnostic_blocker_subclass = Counter(
        str(row.get("diagnostic_blocker_subclass") or "unknown") for row in out_rows
    )
    by_diagnostic_blocker_reason_group = Counter(
        str(row.get("diagnostic_blocker_reason_group") or "unknown") for row in out_rows
    )
    by_effective_flow_blocker_class = Counter(
        str(row.get("effective_flow_blocker_class") or "unknown") for row in out_rows
    )
    active_effective_flow_rows = [
        row
        for row in current_filter_rows
        if str(row.get("effective_flow_blocker_class") or "")
        not in {
            "passed",
            "historical_local_date",
            "timing",
            "non_actionable_city_quarantine",
            "non_actionable_paper_rehearsal_bucket_mismatch",
            "non_actionable_preflip_not_selected",
            "non_actionable_research_strategy",
            "non_actionable_strategy_without_bucket",
        }
    ]
    active_effective_flow_refined_details = [
        {
            "icao": row.get("icao"),
            "effective_flow_blocker_class": row.get("effective_flow_blocker_class"),
            "refined_repair_class": detail.get("repair_class"),
            "gap": detail.get("gap"),
            "next_action": detail.get("next_action"),
            "timing_allowed_failure_class": row.get("timing_allowed_failure_class"),
            "timing_allowed_core_repair_class": row.get("timing_allowed_core_repair_class"),
            "price_context_repair_class": row.get("price_context_repair_class"),
            "price_context_market_status": row.get("price_context_market_status"),
            "bucket_context": detail.get("bucket_context") or {},
        }
        for row in active_effective_flow_rows
        for detail in [active_effective_flow_repair_detail(row)]
    ]
    active_effective_flow_refined_repair_classes = Counter(
        str(row.get("refined_repair_class") or "unknown")
        for row in active_effective_flow_refined_details
    )
    active_effective_flow_refined_icaos = sorted(
        {
            str(row.get("icao") or "").strip().upper()
            for row in active_effective_flow_refined_details
            if str(row.get("icao") or "").strip()
        }
    )
    current_filter_diagnostic_class_counts = Counter(
        str(row.get("diagnostic_blocker_class") or "unknown") for row in current_filter_rows
    )
    current_filter_repair_class_counts = Counter(
        str(row.get("underlying_repair_class") or "unknown") for row in current_filter_rows
        if str(row.get("diagnostic_blocker_class") or "") not in {"", "passed", "timing"}
    )
    current_filter_effective_flow_blocker_class_counts = Counter(
        str(row.get("effective_flow_blocker_class") or "unknown") for row in current_filter_rows
    )
    by_city_timing_status = Counter(str(row.get("city_timing_status") or "missing") for row in out_rows)
    by_paper_permission = Counter(str(row.get("paper_permission") or "unknown") for row in out_rows)
    passed_rows = [row for row in out_rows if str(row.get("diagnostic_blocker_class") or "") == "passed"]
    passed_non_strict_rows = [row for row in passed_rows if not row.get("strict_paper_signal_candidate")]
    passed_non_strict_by_permission = Counter(
        str(row.get("paper_permission") or "unknown") for row in passed_non_strict_rows
    )
    passed_non_strict_by_blocker = Counter(
        blocker for row in passed_non_strict_rows for blocker in row.get("blockers") or []
    )
    strict_review_backlog_rows = [row for row in out_rows if row.get("strict_review_backlog_candidate")]
    by_strict_review_backlog_class = Counter(
        str(row.get("strict_review_backlog_class") or "unknown") for row in out_rows
    )
    strict_review_backlog_by_icao = Counter(
        str(row.get("icao") or "unknown") for row in strict_review_backlog_rows
    )
    strict_review_backlog_by_permission = Counter(
        str(row.get("paper_permission") or "unknown") for row in strict_review_backlog_rows
    )
    strict_review_backlog_closed_rows = [
        row for row in strict_review_backlog_rows if str(row.get("paper_outcome") or "") in CLOSED_OUTCOMES
    ]
    strict_review_backlog_pending_rows = [
        row for row in strict_review_backlog_rows if str(row.get("paper_outcome") or "") == PENDING_OUTCOME
    ]
    strict_review_backlog_wins = sum(
        1 for row in strict_review_backlog_closed_rows if str(row.get("paper_outcome") or "") == "paper_win"
    )
    strict_review_backlog_losses = sum(
        1 for row in strict_review_backlog_closed_rows if str(row.get("paper_outcome") or "") == "paper_loss"
    )
    strict_review_backlog_pnl = round(
        sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in strict_review_backlog_closed_rows),
        4,
    )
    strict_review_backlog_closed_by_class = Counter(
        str(row.get("strict_review_backlog_class") or "unknown") for row in strict_review_backlog_closed_rows
    )
    strict_review_backlog_pnl_by_class: dict[str, float] = {}
    for row in strict_review_backlog_closed_rows:
        klass = str(row.get("strict_review_backlog_class") or "unknown")
        strict_review_backlog_pnl_by_class[klass] = round(
            strict_review_backlog_pnl_by_class.get(klass, 0.0)
            + (safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0),
            4,
        )
    strict_review_backlog_class_decisions = strict_review_backlog_quality_decisions(
        strict_review_backlog_rows
    )
    for row in strict_review_backlog_rows:
        klass = str(row.get("strict_review_backlog_class") or "unknown")
        decision = strict_review_backlog_class_decisions.get(klass, {})
        row["strict_review_backlog_class_decision"] = decision.get("decision")
        row["strict_review_backlog_class_next_action"] = decision.get("next_action")
    strict_review_backlog_loss_details = strict_review_loss_details(strict_review_backlog_rows)
    timing_allowed_non_candidate_rows = [
        row
        for row in out_rows
        if row.get("city_timing_tg_allowed") is True and not row.get("strict_paper_signal_candidate")
    ]
    timing_allowed_non_candidate_by_blocker_class = Counter(
        str(row.get("diagnostic_blocker_class") or "unknown") for row in timing_allowed_non_candidate_rows
    )
    timing_allowed_non_candidate_by_permission = Counter(
        str(row.get("paper_permission") or "unknown") for row in timing_allowed_non_candidate_rows
    )
    timing_allowed_non_candidate_by_gate = Counter(
        str(row.get("weather_brain_gate") or "unknown") for row in timing_allowed_non_candidate_rows
    )
    timing_allowed_non_candidate_by_failure_class = Counter(
        str(row.get("timing_allowed_failure_class") or "unknown")
        for row in timing_allowed_non_candidate_rows
    )
    timing_allowed_non_candidate_by_factor = Counter(
        str(factor)
        for row in timing_allowed_non_candidate_rows
        for factor in (row.get("timing_allowed_failure_factors") or [])
    )
    timing_allowed_core_confirmation_by_repair_class = Counter(
        str(row.get("timing_allowed_core_repair_class") or "unknown")
        for row in timing_allowed_non_candidate_rows
    )
    timing_allowed_core_confirmation_by_gap = Counter(
        str(row.get("timing_allowed_core_confirmation_gap") or "unknown")
        for row in timing_allowed_non_candidate_rows
    )
    timing_allowed_non_candidate_detail_rows = timing_allowed_non_candidate_details(
        timing_allowed_non_candidate_rows
    )
    timing_masked_rows = [
        row for row in out_rows if row.get("timing_masked_post_window_blockers")
    ]
    timing_masked_post_window_by_blocker = Counter(
        str(blocker)
        for row in timing_masked_rows
        for blocker in (row.get("timing_masked_post_window_blockers") or [])
        if str(blocker)
    )
    timing_masked_post_window_by_blocker_set = Counter(
        "|".join(str(blocker) for blocker in (row.get("timing_masked_post_window_blockers") or []))
        for row in timing_masked_rows
        if row.get("timing_masked_post_window_blockers")
    )
    timing_masked_repair_class_counts = Counter(
        str(row.get("timing_masked_repair_class") or "unknown")
        for row in timing_masked_rows
        if str(row.get("timing_masked_repair_class") or "").strip()
    )
    timing_masked_repair_icaos_by_class: dict[str, list[str]] = {}
    for row in timing_masked_rows:
        repair_class = str(row.get("timing_masked_repair_class") or "").strip()
        icao = str(row.get("icao") or "").strip().upper()
        if not repair_class or not icao:
            continue
        timing_masked_repair_icaos_by_class.setdefault(repair_class, [])
        if icao not in timing_masked_repair_icaos_by_class[repair_class]:
            timing_masked_repair_icaos_by_class[repair_class].append(icao)
    timing_masked_repair_details = timing_masked_repair_summary(timing_masked_rows)
    telegram_model_quality_only_upstream_rows = [
        row for row in out_rows if row.get("telegram_model_quality_only_upstream") is True
    ]
    telegram_model_quality_only_rows = [
        row for row in out_rows if row.get("telegram_model_quality_only") is True
    ]
    telegram_model_quality_only_override_reason_counts = Counter(
        str(row.get("telegram_model_quality_only_override_reason") or "unknown")
        for row in out_rows
        if str(row.get("telegram_model_quality_only_override_reason") or "").strip()
    )
    telegram_model_quality_only_suppressed_icaos = sorted(
        {
            str(row.get("icao") or "").strip().upper()
            for row in out_rows
            if row.get("telegram_model_quality_only_upstream") is True
            and row.get("telegram_model_quality_only") is False
            and str(row.get("icao") or "").strip()
        }
    )
    telegram_model_quality_only_suppressed_details = [
        {
            "icao": str(row.get("icao") or "").strip().upper(),
            "local_date": row.get("local_date"),
            "strategy": row.get("strategy"),
            "paper_timing_label": row.get("paper_timing_label"),
            "price_context_diagnostic_class": row.get("price_context_diagnostic_class"),
            "price_context_repair_class": row.get("price_context_repair_class"),
            "telegram_model_quality_only_override_reason": row.get(
                "telegram_model_quality_only_override_reason"
            ),
        }
        for row in sorted(
            (
                row
                for row in out_rows
                if row.get("telegram_model_quality_only_upstream") is True
                and row.get("telegram_model_quality_only") is False
                and str(row.get("telegram_model_quality_only_override_reason") or "").strip()
            ),
            key=lambda row: (
                str(row.get("icao") or "").strip().upper(),
                str(row.get("local_date") or ""),
                str(row.get("strategy") or ""),
            ),
        )
    ]
    top_city_reason = Counter(
        (
            str(row.get("icao") or "unknown"),
            str(row.get("diagnostic_blocker_reason_group") or "unknown"),
        )
        for row in out_rows
    )
    top_city_permission = Counter(
        (
            str(row.get("icao") or "unknown"),
            str(row.get("paper_permission") or "unknown"),
        )
        for row in out_rows
    )
    decision_snapshot_mismatch_icaos = sorted(
        {str(row.get("icao") or "") for row in out_rows if row.get("decision_snapshot_mismatch")}
    )
    gate_relevant_decision_mismatch_rows = [
        row
        for row in out_rows
        if row.get("decision_snapshot_mismatch") and row.get("price_required_for_strict_watch")
    ]
    decision_snapshot_mismatch_gate_relevant_icaos = sorted(
        {str(row.get("icao") or "") for row in gate_relevant_decision_mismatch_rows}
    )
    if gate_relevant_decision_mismatch_rows:
        decision_snapshot_mismatch_status = "gate_relevant_mismatch"
    elif decision_snapshot_mismatch_icaos:
        decision_snapshot_mismatch_status = "non_actionable_rows_only"
    else:
        decision_snapshot_mismatch_status = "clear"
    by_required_price_diagnostic_class = Counter(
        str(row.get("price_diagnostic_class") or "unknown")
        for row in out_rows
        if row.get("price_required_for_strict_watch")
    )
    by_required_price_context_diagnostic_class = Counter(
        str(row.get("price_context_diagnostic_class") or "unknown")
        for row in out_rows
        if "price_defaulted_or_missing" in (row.get("blockers") or [])
    )
    by_required_price_context_repair_class = Counter(
        str(row.get("price_context_repair_class") or "unknown")
        for row in out_rows
        if "price_defaulted_or_missing" in (row.get("blockers") or [])
    )
    defaulted_price_rows = [row for row in out_rows if row.get("price_diagnostic_class") == "defaulted_price"]
    gate_relevant_defaulted_price_rows = [
        row
        for row in defaulted_price_rows
        if str(row.get("price_relevance_class") or "").startswith("gate_relevant:")
    ]
    by_defaulted_price_context = Counter(
        str(row.get("price_context_diagnostic_class") or "unknown")
        for row in defaulted_price_rows
    )
    by_defaulted_price_repair_context = Counter(
        str(row.get("price_context_repair_class") or "unknown")
        for row in defaulted_price_rows
    )
    by_defaulted_price_non_actionable_reason = Counter(
        "|".join(
            [
                str(row.get("price_context_diagnostic_class") or "unknown"),
                str(row.get("diagnostic_blocker_class") or "unknown"),
                str(row.get("paper_timing_label") or "unknown"),
            ]
        )
        for row in defaulted_price_rows
        if not str(row.get("price_relevance_class") or "").startswith("gate_relevant:")
    )
    price_blocker_icaos = sorted(
        {
            str(row.get("icao") or "")
            for row in out_rows
            if "price_defaulted_or_missing" in (row.get("blockers") or [])
        }
    )
    currently_tg_timing_allowed_icaos = [
        str(icao)
        for icao in city_timing_summary.get("currently_tg_timing_allowed_icaos", [])
        if str(icao)
    ]
    strict_backlog_timing_allowed_icaos = sorted(
        {
            str(row.get("icao") or "")
            for row in strict_review_backlog_rows
            if row.get("city_timing_tg_allowed") is True
        }
    )
    if price_blocker_icaos:
        price_default_bottleneck_status = "active_gate_relevant_price_blocks"
    elif defaulted_price_rows:
        price_default_bottleneck_status = "clear_non_actionable_defaults_only"
    else:
        price_default_bottleneck_status = "clear_no_defaulted_prices"
    price_default_operator = price_default_operator_detail(
        price_default_bottleneck_status=price_default_bottleneck_status,
        defaulted_price_rows=len(defaulted_price_rows),
        gate_relevant_defaulted_price_rows=len(gate_relevant_defaulted_price_rows),
        by_defaulted_price_context=by_defaulted_price_repair_context,
        by_required_price_context_diagnostic_class=by_required_price_context_repair_class,
    )
    flow_repair_worklist = strict_flow_repair_worklist(
        out_rows=out_rows,
        timing_allowed_non_candidate_rows=timing_allowed_non_candidate_rows,
        candidates=candidates,
        city_timing_summary=city_timing_summary,
        price_default_operator=price_default_operator,
        defaulted_price_rows=defaulted_price_rows,
    )
    by_flow_repair_class = Counter(str(item.get("repair_class") or "unknown") for item in flow_repair_worklist)
    strict_frontier_refined_details = [
        {
            "repair_class": item.get("repair_class"),
            "gap": item.get("gap"),
            "affected_icaos": item.get("affected_icaos") or [],
            "priority": item.get("priority"),
            "next_action": item.get("next_action"),
            "bucket_contexts": item.get("bucket_contexts") or [],
        }
        for item in flow_repair_worklist
        if str(item.get("priority") or "") == "P1"
        if str(item.get("repair_class") or "").startswith(
            ("timing_window_no_strict_candidate:", "active_effective_flow:")
        )
    ]
    strict_frontier_refined_repair_classes = Counter(
        str(item.get("gap") or item.get("repair_class") or "unknown")
        for item in strict_frontier_refined_details
    )
    strict_frontier_refined_icaos = sorted(
        {
            str(icao).strip().upper()
            for item in strict_frontier_refined_details
            for icao in (item.get("affected_icaos") or [])
            if str(icao).strip()
        }
    )
    if candidates:
        timing_operator_status = "strict_candidate_available"
        timing_operator_next_action = "operator may review strict paper candidates; TG/live still require separate strict watcher"
    elif currently_tg_timing_allowed_icaos:
        timing_operator_status = "entry_window_exists_but_no_strict_candidate"
        timing_operator_next_action = "repair brain/core/source/strategy gates for timing-allowed cities; do not weaken TG timing gate"
    elif city_timing_summary.get("preheat_wait_icaos"):
        timing_operator_status = "waiting_for_next_entry_windows"
        timing_operator_next_action = "watch preheat cities and rebuild strict board when local entry window opens"
    elif city_timing_summary:
        timing_operator_status = "mostly_post_close_or_no_entry_window"
        timing_operator_next_action = "wait for next local city windows; late rows should remain paper/review only"
    else:
        timing_operator_status = "timing_board_missing"
        timing_operator_next_action = "rebuild weather_brain_city_entry_timing_board before interpreting timing bottlenecks"
    by_strategy = Counter(str(row.get("strategy") or "") for row in candidates)
    out_rows.sort(
        key=lambda row: (
            not bool(row.get("strict_paper_signal_candidate")),
            str(row.get("icao") or ""),
            str(row.get("strategy") or ""),
        )
    )
    next_action = summary_next_action(
        candidates=candidates,
        flow_repair_worklist=flow_repair_worklist,
        default_next_action=timing_operator_next_action,
    )
    candidate_icaos = [row.get("icao") for row in candidates]
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "generated_at": generated,
        "mode": "weather_brain_strict_paper_signal_board",
        "read_only": True,
        "paper_only": True,
        "telegram_auto_send_allowed_by_this_board": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "strict_paper_signal_candidates": len(candidates),
        "candidate_icaos": candidate_icaos,
        "next_action": next_action,
        "filter_diagnostic_classes": dict(by_diagnostic_blocker_class),
        "source_repair_classes": dict(by_source_repair_class),
        "price_repair_classes": dict(by_price_context_repair_class),
        "bucket_repair_classes": dict(by_effective_flow_blocker_class),
        "timing_repair_classes": dict(timing_allowed_core_confirmation_by_repair_class),
        "brain_repair_classes": dict(by_underlying_repair_class),
        "current_filter_diagnostic_class_counts": dict(current_filter_diagnostic_class_counts),
        "current_filter_repair_class_counts": dict(current_filter_repair_class_counts),
        "current_filter_effective_flow_blocker_class_counts": dict(
            current_filter_effective_flow_blocker_class_counts
        ),
        "active_effective_flow_refined_repair_classes": dict(active_effective_flow_refined_repair_classes),
        "active_effective_flow_refined_icaos": active_effective_flow_refined_icaos,
        "active_effective_flow_refined_details": active_effective_flow_refined_details,
        "strict_frontier_refined_repair_classes": dict(strict_frontier_refined_repair_classes),
        "strict_frontier_refined_icaos": strict_frontier_refined_icaos,
        "strict_frontier_refined_details": strict_frontier_refined_details,
        "current_filter_rows": len(current_filter_rows),
        "historical_local_date_rows": int(by_effective_flow_blocker_class.get("historical_local_date") or 0),
        "summary": {
            "rows": len(out_rows),
            "strict_paper_signal_candidates": len(candidates),
            "telegram_policy": "operator_watch_only",
            "telegram_auto_send_allowed_by_this_board": False,
            "filter_diagnostic_classes": dict(by_diagnostic_blocker_class),
            "source_repair_classes": dict(by_source_repair_class),
            "price_repair_classes": dict(by_price_context_repair_class),
            "bucket_repair_classes": dict(by_effective_flow_blocker_class),
            "timing_repair_classes": dict(timing_allowed_core_confirmation_by_repair_class),
            "brain_repair_classes": dict(by_underlying_repair_class),
            "by_blocker": dict(by_blocker),
            "by_price_diagnostic_class": dict(by_price_diagnostic_class),
            "by_price_relevance_class": dict(by_price_relevance_class),
            "by_price_context_repair_class": dict(by_price_context_repair_class),
            "by_source_diagnostic_class": dict(by_source_diagnostic_class),
            "by_source_repair_class": dict(by_source_repair_class),
            "by_diagnostic_blocker_class": dict(by_diagnostic_blocker_class),
            "by_underlying_repair_class": dict(by_underlying_repair_class),
            "by_diagnostic_blocker_subclass": dict(by_diagnostic_blocker_subclass),
            "by_diagnostic_blocker_reason_group": dict(by_diagnostic_blocker_reason_group),
            "by_effective_flow_blocker_class": dict(by_effective_flow_blocker_class),
            "active_effective_flow_refined_repair_classes": dict(active_effective_flow_refined_repair_classes),
            "active_effective_flow_refined_icaos": active_effective_flow_refined_icaos,
            "active_effective_flow_refined_details": active_effective_flow_refined_details,
            "strict_frontier_refined_repair_classes": dict(strict_frontier_refined_repair_classes),
            "strict_frontier_refined_icaos": strict_frontier_refined_icaos,
            "strict_frontier_refined_details": strict_frontier_refined_details,
            "by_city_timing_status": dict(by_city_timing_status),
            "city_entry_timing_by_status": city_timing_summary.get("by_timing_status"),
            "currently_tg_timing_allowed_icaos": currently_tg_timing_allowed_icaos,
            "post_close_block_icaos": city_timing_summary.get("post_close_block_icaos"),
            "preheat_wait_icaos": city_timing_summary.get("preheat_wait_icaos"),
            "strict_review_backlog_timing_allowed_icaos": strict_backlog_timing_allowed_icaos,
            "timing_allowed_non_candidate_rows": len(timing_allowed_non_candidate_rows),
            "timing_allowed_non_candidate_by_blocker_class": dict(
                timing_allowed_non_candidate_by_blocker_class
            ),
            "timing_allowed_non_candidate_by_permission": dict(timing_allowed_non_candidate_by_permission),
            "timing_allowed_non_candidate_by_gate": dict(timing_allowed_non_candidate_by_gate),
            "timing_allowed_non_candidate_by_failure_class": dict(
                timing_allowed_non_candidate_by_failure_class
            ),
            "timing_allowed_non_candidate_by_factor": dict(timing_allowed_non_candidate_by_factor),
            "timing_allowed_core_confirmation_by_repair_class": dict(
                timing_allowed_core_confirmation_by_repair_class
            ),
            "timing_allowed_core_confirmation_by_gap": dict(timing_allowed_core_confirmation_by_gap),
            "timing_masked_rows": len(timing_masked_rows),
            "timing_masked_post_window_by_blocker": dict(timing_masked_post_window_by_blocker),
            "timing_masked_post_window_by_blocker_set": dict(
                timing_masked_post_window_by_blocker_set
            ),
            "timing_masked_repair_class_counts": dict(timing_masked_repair_class_counts),
            "timing_masked_repair_icaos_by_class": timing_masked_repair_icaos_by_class,
            "timing_masked_repair_details": timing_masked_repair_details,
            "telegram_model_quality_only_upstream_rows": len(
                telegram_model_quality_only_upstream_rows
            ),
            "telegram_model_quality_only_rows": len(telegram_model_quality_only_rows),
            "telegram_model_quality_only_override_reason_counts": dict(
                telegram_model_quality_only_override_reason_counts
            ),
            "telegram_model_quality_only_suppressed_icaos": telegram_model_quality_only_suppressed_icaos,
            "telegram_model_quality_only_suppressed_details": telegram_model_quality_only_suppressed_details,
            "timing_allowed_non_candidate_details": timing_allowed_non_candidate_detail_rows,
            "strict_flow_repair_worklist": flow_repair_worklist,
            "by_strict_flow_repair_class": dict(by_flow_repair_class),
            "timing_operator_status": timing_operator_status,
            "timing_operator_next_action": timing_operator_next_action,
            "by_paper_permission": dict(by_paper_permission),
            "passed_rows": len(passed_rows),
            "passed_non_strict_rows": len(passed_non_strict_rows),
            "passed_non_strict_by_permission": dict(passed_non_strict_by_permission),
            "passed_non_strict_by_blocker": dict(passed_non_strict_by_blocker),
            "strict_review_backlog_rows": len(strict_review_backlog_rows),
            "strict_review_backlog_closed_rows": len(strict_review_backlog_closed_rows),
            "strict_review_backlog_pending_rows": len(strict_review_backlog_pending_rows),
            "strict_review_backlog_wins": strict_review_backlog_wins,
            "strict_review_backlog_losses": strict_review_backlog_losses,
            "strict_review_backlog_win_rate": ratio(
                strict_review_backlog_wins,
                len(strict_review_backlog_closed_rows),
            ),
            "strict_review_backlog_pnl_usd": strict_review_backlog_pnl,
            "by_strict_review_backlog_class": dict(by_strict_review_backlog_class),
            "strict_review_backlog_closed_by_class": dict(strict_review_backlog_closed_by_class),
            "strict_review_backlog_pnl_by_class": strict_review_backlog_pnl_by_class,
            "strict_review_backlog_class_decisions": strict_review_backlog_class_decisions,
            "strict_review_backlog_loss_details": strict_review_backlog_loss_details,
            "strict_review_backlog_by_icao": dict(strict_review_backlog_by_icao),
            "strict_review_backlog_by_permission": dict(strict_review_backlog_by_permission),
            "strict_review_backlog_icaos": sorted({row.get("icao") for row in strict_review_backlog_rows}),
            "promotion_target": "strict_review_only",
            "top_city_reason_groups": top_counter_rows(top_city_reason),
            "top_city_permissions": top_counter_rows(top_city_permission),
            "decision_snapshot_mismatch_icaos": decision_snapshot_mismatch_icaos,
            "decision_snapshot_mismatch_status": decision_snapshot_mismatch_status,
            "decision_snapshot_mismatch_gate_relevant_icaos": decision_snapshot_mismatch_gate_relevant_icaos,
            "decision_snapshot_mismatch_gate_relevant_rows": len(gate_relevant_decision_mismatch_rows),
            "by_required_price_diagnostic_class": dict(by_required_price_diagnostic_class),
            "by_required_price_context_diagnostic_class": dict(by_required_price_context_diagnostic_class),
            "by_required_price_context_repair_class": dict(by_required_price_context_repair_class),
            "price_default_bottleneck_status": price_default_bottleneck_status,
            "price_default_operator_status": price_default_operator["price_default_operator_status"],
            "price_default_operator_interpretation": price_default_operator[
                "price_default_operator_interpretation"
            ],
            "price_default_diagnostic_actions": price_default_operator["price_default_diagnostic_actions"],
            "price_defaulted_rows": len(defaulted_price_rows),
            "price_defaulted_gate_relevant_rows": len(gate_relevant_defaulted_price_rows),
            "by_defaulted_price_context": dict(by_defaulted_price_context),
            "by_defaulted_price_repair_context": dict(by_defaulted_price_repair_context),
            "by_defaulted_price_non_actionable_reason": dict(by_defaulted_price_non_actionable_reason),
            "price_blocker_icaos": price_blocker_icaos,
            "by_candidate_strategy": dict(by_strategy),
            "candidate_icaos": candidate_icaos,
            "next_action": next_action,
        },
        "rows": out_rows,
        "source_paths": {
            "paper_json": str(paper_json),
            "source_conflict_json": str(source_conflict_json),
            "pre_flip_json": str(pre_flip_json),
            "decision_json": str(decision_json),
            "city_timing_json": str(city_timing_json),
        },
    }


def write_outputs(payload: Mapping[str, Any]) -> None:
    write_strict_signal_outputs(
        payload,
        output_json=OUTPUT_JSON,
        output_md=OUTPUT_MD,
        output_csv=OUTPUT_CSV,
        csv_fields=CSV_FIELDS,
    )


def run_weather_brain_strict_paper_signal_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_strict_paper_signal_board()
    s = payload["summary"]
    print(
        "weather_brain_strict_paper_signal_board "
        f"rows={s['rows']} candidates={s['strict_paper_signal_candidates']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
