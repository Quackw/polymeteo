#!/usr/bin/env python3
"""Control board for exploratory soft-supported weather-brain paper rows.

This board tracks the relaxed paper-only lane separately from the strict
money-lane. Its job is to answer one question:

Are soft-supported rows showing enough settled-truth quality to deserve a
future review for promotion back toward the strict lane?
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR
from scripts.weather_brain_soft_support_helpers import CLOSED_OUTCOMES
from scripts.weather_brain_soft_support_helpers import CSV_FIELDS
from scripts.weather_brain_soft_support_helpers import EDGE_MIN_CLOSED
from scripts.weather_brain_soft_support_helpers import FALLBACK_MONEY_LANE_STRATEGIES
from scripts.weather_brain_soft_support_helpers import MAX_EDGE_TOP_ICAO_SHARE
from scripts.weather_brain_soft_support_helpers import MAX_PROMOTION_TOP_ICAO_SHARE
from scripts.weather_brain_soft_support_helpers import MAX_VALIDATION_TOP_ICAO_SHARE
from scripts.weather_brain_soft_support_helpers import MIN_EDGE_DISTINCT_ICAOS
from scripts.weather_brain_soft_support_helpers import MIN_PROMOTION_DISTINCT_ICAOS
from scripts.weather_brain_soft_support_helpers import MIN_WIN_RATE
from scripts.weather_brain_soft_support_helpers import PROMOTION_MIN_CLOSED
from scripts.weather_brain_soft_support_helpers import SOFT_PERMISSION
from scripts.weather_brain_soft_support_helpers import SUPPORTED_PERMISSIONS
from scripts.weather_brain_soft_support_helpers import VALIDATION_MIN_CLOSED
from scripts.weather_brain_soft_support_helpers import check_row
from scripts.weather_brain_soft_support_helpers import counter_share
from scripts.weather_brain_soft_support_helpers import current_soft_open_details
from scripts.weather_brain_soft_support_helpers import explicit_money_lane_focus_from_rows
from scripts.weather_brain_soft_support_helpers import mapping_counts
from scripts.weather_brain_soft_support_helpers import mismatch_details
from scripts.weather_brain_soft_support_helpers import now_utc
from scripts.weather_brain_soft_support_helpers import ratio
from scripts.weather_brain_soft_support_helpers import read_json
from scripts.weather_brain_soft_support_helpers import repair_focus_details
from scripts.weather_brain_soft_support_helpers import render_markdown
from scripts.weather_brain_soft_support_helpers import rows
from scripts.weather_brain_soft_support_helpers import safe_float
from scripts.weather_brain_soft_support_helpers import soft_class
from scripts.weather_brain_soft_support_helpers import soft_class_rows
from scripts.weather_brain_soft_support_helpers import source_hard_repair_icaos
from scripts.weather_brain_soft_support_helpers import source_rows_by_icao
from scripts.weather_brain_soft_support_helpers import stage_name
from scripts.weather_brain_soft_support_helpers import threshold_unlocks
from scripts.weather_brain_soft_support_helpers import top_count_key
from scripts.weather_brain_soft_support_helpers import upstream_blocker_interpretation


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
SOURCE_DRILLDOWN_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_soft_support_control_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_soft_support_control_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_soft_support_control_board.csv"



def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    source_drilldown_json: Path = SOURCE_DRILLDOWN_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    paper_payload = read_json(paper_json)
    return build_payload_from_inputs(
        paper_payload=paper_payload,
        source_payload=read_json(source_drilldown_json),
        paper_json=paper_json,
        source_drilldown_json=source_drilldown_json,
        generated_at_utc=generated_at_utc,
    )


def build_payload_from_inputs(
    *,
    paper_payload: Mapping[str, Any],
    source_payload: Mapping[str, Any],
    paper_json: Path,
    source_drilldown_json: Path,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    paper_summary = paper_payload.get("summary") if isinstance(paper_payload.get("summary"), Mapping) else {}
    paper_rows = rows(paper_payload)
    raw_soft_rows = [row for row in paper_rows if str(row.get("paper_permission") or "") == SOFT_PERMISSION]
    hard_source_icaos = source_hard_repair_icaos(source_payload)
    source_row_map = source_rows_by_icao(source_payload)
    quarantined_source_rows = [
        row for row in raw_soft_rows if str(row.get("icao") or "").strip().upper() in hard_source_icaos
    ]
    soft_rows = [
        row for row in raw_soft_rows if str(row.get("icao") or "").strip().upper() not in hard_source_icaos
    ]
    closed = [row for row in soft_rows if str(row.get("paper_outcome") or "") in CLOSED_OUTCOMES]
    pending = [row for row in soft_rows if str(row.get("paper_outcome") or "") == "paper_pending_truth"]
    decision_snapshot_mismatch_rows = [
        row for row in soft_rows if row.get("decision_snapshot_mismatch") is True
    ]
    decision_snapshot_mismatch_icaos = sorted(
        {
            str(row.get("icao") or "").strip().upper()
            for row in decision_snapshot_mismatch_rows
            if str(row.get("icao") or "").strip()
        }
    )
    current_soft_open = current_soft_open_details(soft_rows)
    current_soft_open_icaos = sorted(
        {
            str(row.get("icao") or "").strip().upper()
            for row in pending
            if str(row.get("icao") or "").strip()
        }
    )
    current_soft_open_by_class = Counter(
        str(row.get("paper_soft_reason") or "unknown_soft_class") for row in pending
    )
    current_soft_open_by_timing = Counter(
        str(row.get("paper_timing_label") or "unknown") for row in pending
    )
    current_soft_open_by_source_trust = Counter(
        str(row.get("current_source_trust") or "unknown") for row in pending
    )
    current_soft_open_by_brain_verdict = Counter(
        str(row.get("brain_verdict") or "unknown") for row in pending
    )
    current_soft_open_by_link_status = Counter(
        str(row.get("preflip_bucket_link_status") or "unknown") for row in pending
    )
    upstream_money_lane_rows = int(paper_summary.get("paper_money_lane_rows") or 0)
    upstream_money_lane_blocked_rows = int(paper_summary.get("paper_money_lane_blocked_rows") or 0)
    upstream_money_lane_actionable_blocked_rows = int(
        paper_summary.get("paper_money_lane_actionable_blocked_rows") or 0
    )
    upstream_money_lane_current_actionable_blocked_rows = int(
        paper_summary.get("paper_money_lane_current_actionable_blocked_rows") or 0
    )
    upstream_money_lane_current_repair_focus_rows = int(
        paper_summary.get("paper_money_lane_current_repair_focus_rows") or 0
    )
    upstream_money_lane_current_repair_focus_icaos = sorted(
        {
            str(item).strip().upper()
            for item in (paper_summary.get("paper_money_lane_current_repair_focus_icaos") or [])
            if str(item).strip()
        }
    )
    upstream_money_lane_current_repair_focus_details = repair_focus_details(
        paper_summary.get("paper_money_lane_current_repair_focus_details"),
        source_rows_by_icao=source_row_map,
    )
    upstream_money_lane_current_live_repair_focus_rows = int(
        paper_summary.get("paper_money_lane_current_live_repair_focus_rows") or 0
    )
    upstream_money_lane_current_live_repair_focus_icaos = sorted(
        {
            str(item).strip().upper()
            for item in (paper_summary.get("paper_money_lane_current_live_repair_focus_icaos") or [])
            if str(item).strip()
        }
    )
    upstream_money_lane_current_live_repair_focus_details = repair_focus_details(
        paper_summary.get("paper_money_lane_current_live_repair_focus_details"),
        source_rows_by_icao=source_row_map,
    )
    upstream_money_lane_post_window_repair_focus_rows = int(
        paper_summary.get("paper_money_lane_post_window_repair_focus_rows") or 0
    )
    upstream_money_lane_post_window_repair_focus_icaos = sorted(
        {
            str(item).strip().upper()
            for item in (paper_summary.get("paper_money_lane_post_window_repair_focus_icaos") or [])
            if str(item).strip()
        }
    )
    upstream_money_lane_post_window_repair_focus_details = repair_focus_details(
        paper_summary.get("paper_money_lane_post_window_repair_focus_details")
    )
    upstream_money_lane_source_shadowed_quality_focus_rows = int(
        paper_summary.get("paper_money_lane_source_shadowed_quality_focus_rows") or 0
    )
    upstream_money_lane_source_shadowed_quality_focus_icaos = sorted(
        {
            str(item).strip().upper()
            for item in (paper_summary.get("paper_money_lane_source_shadowed_quality_focus_icaos") or [])
            if str(item).strip()
        }
    )
    upstream_money_lane_source_shadowed_quality_focus_details = repair_focus_details(
        paper_summary.get("paper_money_lane_source_shadowed_quality_focus_details")
    )
    explicit_focus = explicit_money_lane_focus_from_rows(
        paper_rows,
        source_rows_by_icao=source_row_map,
        money_lane_strategies={
            str(item).strip()
            for item in (paper_summary.get("money_lane_strategies") or FALLBACK_MONEY_LANE_STRATEGIES)
            if str(item).strip()
        },
    )
    if explicit_focus["has_explicit_focus_flags"]:
        upstream_money_lane_current_repair_focus_rows = len(explicit_focus["current_rows"])
        upstream_money_lane_current_repair_focus_icaos = explicit_focus["current_icaos"]
        upstream_money_lane_current_repair_focus_details = explicit_focus["current_details"]
        upstream_money_lane_current_live_repair_focus_rows = len(explicit_focus["current_live_rows"])
        upstream_money_lane_current_live_repair_focus_icaos = explicit_focus["current_live_icaos"]
        upstream_money_lane_current_live_repair_focus_details = explicit_focus["current_live_details"]
    if explicit_focus["post_window_rows"]:
        upstream_money_lane_post_window_repair_focus_rows = len(explicit_focus["post_window_rows"])
        upstream_money_lane_post_window_repair_focus_icaos = explicit_focus["post_window_icaos"]
        upstream_money_lane_post_window_repair_focus_details = explicit_focus["post_window_details"]
    upstream_money_lane_zero_reason = str(paper_summary.get("paper_money_lane_zero_reason") or "").strip() or None
    upstream_money_lane_actionable_blocker_class_counts = mapping_counts(
        paper_summary.get("by_money_lane_actionable_blocker_class")
    )
    upstream_money_lane_actionable_reason_group_counts = mapping_counts(
        paper_summary.get("by_money_lane_actionable_reason_group")
    )
    upstream_money_lane_actionable_timing_counts = mapping_counts(
        paper_summary.get("by_money_lane_actionable_timing")
    )
    upstream_money_lane_current_actionable_blocker_class_counts = mapping_counts(
        paper_summary.get("by_money_lane_current_actionable_blocker_class")
    )
    upstream_money_lane_current_actionable_reason_group_counts = mapping_counts(
        paper_summary.get("by_money_lane_current_actionable_reason_group")
    )
    upstream_money_lane_current_actionable_timing_counts = mapping_counts(
        paper_summary.get("by_money_lane_current_actionable_timing")
    )
    upstream_money_lane_current_repair_focus_blocker_class_counts = mapping_counts(
        paper_summary.get("by_money_lane_current_repair_focus_blocker_class")
    )
    upstream_money_lane_current_repair_focus_reason_group_counts = mapping_counts(
        paper_summary.get("by_money_lane_current_repair_focus_reason_group")
    )
    upstream_money_lane_current_repair_focus_timing_counts = mapping_counts(
        paper_summary.get("by_money_lane_current_repair_focus_timing")
    )
    upstream_money_lane_current_live_repair_focus_blocker_class_counts = mapping_counts(
        paper_summary.get("by_money_lane_current_live_repair_focus_blocker_class")
    )
    upstream_money_lane_current_live_repair_focus_reason_group_counts = mapping_counts(
        paper_summary.get("by_money_lane_current_live_repair_focus_reason_group")
    )
    upstream_money_lane_current_live_repair_focus_timing_counts = mapping_counts(
        paper_summary.get("by_money_lane_current_live_repair_focus_timing")
    )
    upstream_money_lane_post_window_repair_focus_class_counts = mapping_counts(
        paper_summary.get("by_money_lane_post_window_repair_focus_class")
    )
    upstream_money_lane_post_window_repair_focus_reason_group_counts = mapping_counts(
        paper_summary.get("by_money_lane_post_window_repair_focus_reason_group")
    )
    upstream_money_lane_post_window_repair_focus_timing_counts = mapping_counts(
        paper_summary.get("by_money_lane_post_window_repair_focus_timing")
    )
    upstream_money_lane_source_shadowed_quality_focus_class_counts = mapping_counts(
        paper_summary.get("by_money_lane_source_shadowed_quality_focus_class")
    )
    upstream_money_lane_source_shadowed_quality_focus_reason_group_counts = mapping_counts(
        paper_summary.get("by_money_lane_source_shadowed_quality_focus_reason_group")
    )
    upstream_money_lane_source_shadowed_quality_focus_timing_counts = mapping_counts(
        paper_summary.get("by_money_lane_source_shadowed_quality_focus_timing")
    )
    if explicit_focus["has_explicit_focus_flags"]:
        upstream_money_lane_current_repair_focus_blocker_class_counts = explicit_focus["current_class_counts"]
        upstream_money_lane_current_repair_focus_reason_group_counts = explicit_focus["current_reason_counts"]
        upstream_money_lane_current_repair_focus_timing_counts = explicit_focus["current_timing_counts"]
        upstream_money_lane_current_live_repair_focus_blocker_class_counts = explicit_focus["current_live_class_counts"]
        upstream_money_lane_current_live_repair_focus_reason_group_counts = explicit_focus["current_live_reason_counts"]
        upstream_money_lane_current_live_repair_focus_timing_counts = explicit_focus["current_live_timing_counts"]
    if explicit_focus["post_window_rows"]:
        upstream_money_lane_post_window_repair_focus_class_counts = explicit_focus["post_window_class_counts"]
    if explicit_focus["post_window_rows"]:
        upstream_money_lane_post_window_repair_focus_reason_group_counts = explicit_focus["post_window_reason_counts"]
    if explicit_focus["post_window_rows"]:
        upstream_money_lane_post_window_repair_focus_timing_counts = explicit_focus["post_window_timing_counts"]
    top_upstream_blocker_class = top_count_key(upstream_money_lane_actionable_blocker_class_counts)
    top_upstream_reason_group = top_count_key(upstream_money_lane_actionable_reason_group_counts)
    top_upstream_timing_label = top_count_key(upstream_money_lane_actionable_timing_counts)
    top_upstream_current_blocker_class = top_count_key(upstream_money_lane_current_actionable_blocker_class_counts)
    top_upstream_current_reason_group = top_count_key(upstream_money_lane_current_actionable_reason_group_counts)
    top_upstream_current_timing_label = top_count_key(upstream_money_lane_current_actionable_timing_counts)
    top_upstream_current_repair_focus_blocker_class = top_count_key(
        upstream_money_lane_current_repair_focus_blocker_class_counts
    )
    top_upstream_current_repair_focus_reason_group = top_count_key(
        upstream_money_lane_current_repair_focus_reason_group_counts
    )
    top_upstream_current_repair_focus_timing_label = top_count_key(
        upstream_money_lane_current_repair_focus_timing_counts
    )
    top_upstream_current_live_repair_focus_blocker_class = top_count_key(
        upstream_money_lane_current_live_repair_focus_blocker_class_counts
    )
    top_upstream_current_live_repair_focus_reason_group = top_count_key(
        upstream_money_lane_current_live_repair_focus_reason_group_counts
    )
    top_upstream_current_live_repair_focus_timing_label = top_count_key(
        upstream_money_lane_current_live_repair_focus_timing_counts
    )
    top_upstream_post_window_repair_focus_class = top_count_key(
        upstream_money_lane_post_window_repair_focus_class_counts
    )
    top_upstream_post_window_repair_focus_reason_group = top_count_key(
        upstream_money_lane_post_window_repair_focus_reason_group_counts
    )
    top_upstream_post_window_repair_focus_timing_label = top_count_key(
        upstream_money_lane_post_window_repair_focus_timing_counts
    )
    top_upstream_source_shadowed_quality_focus_class = top_count_key(
        upstream_money_lane_source_shadowed_quality_focus_class_counts
    )
    top_upstream_source_shadowed_quality_focus_reason_group = top_count_key(
        upstream_money_lane_source_shadowed_quality_focus_reason_group_counts
    )
    top_upstream_source_shadowed_quality_focus_timing_label = top_count_key(
        upstream_money_lane_source_shadowed_quality_focus_timing_counts
    )
    upstream_interpretation = upstream_blocker_interpretation(
        top_blocker_class=top_upstream_blocker_class,
        top_reason_group=top_upstream_reason_group,
        top_timing_label=top_upstream_timing_label,
    )

    wins = sum(1 for row in closed if str(row.get("paper_outcome") or "") == "paper_win")
    losses = sum(1 for row in closed if str(row.get("paper_outcome") or "") == "paper_loss")
    pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4)
    win_rate = ratio(wins, len(closed))

    by_icao = Counter(str(row.get("icao") or "").upper() for row in closed if str(row.get("icao") or "").strip())
    by_strategy_all = Counter(str(row.get("strategy") or "").strip() for row in soft_rows if str(row.get("strategy") or "").strip())
    by_strategy_closed = Counter(str(row.get("strategy") or "").strip() for row in closed if str(row.get("strategy") or "").strip())
    by_soft_class_all = Counter(soft_class(row) for row in soft_rows)
    by_soft_class_closed = Counter(soft_class(row) for row in closed)
    top_icao, top_icao_count, top_icao_share = counter_share(by_icao, len(closed))
    distinct_closed_icaos = sorted(by_icao)

    stage = stage_name(len(closed))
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

    if len(closed) < VALIDATION_MIN_CLOSED:
        verdict = "wait_more_soft_support_closes"
        next_action = "collect first validation sample of soft-supported closed paper trades"
    elif len(closed) < EDGE_MIN_CLOSED:
        verdict = "soft_lane_promising" if validation_ok else "soft_lane_weak"
        next_action = (
            "keep observing soft lane; do not merge into strict lane yet"
            if validation_ok
            else "soft lane is not yet convincing; keep it exploratory only"
        )
    elif len(closed) < PROMOTION_MIN_CLOSED:
        verdict = "soft_lane_edge_pass_so_far" if edge_ok else "soft_lane_edge_weak"
        next_action = (
            "hold soft lane steady and accumulate toward 40-row strict-review gate"
            if edge_ok
            else "keep soft lane separate; edge window is not durable enough"
        )
    else:
        verdict = "soft_lane_candidate_for_strict_review" if promotion_ok else "soft_lane_not_ready_for_strict_review"
        next_action = (
            "review which soft class can safely be promoted toward strict-review only"
            if promotion_ok
            else "keep soft lane separate; settled truth is not durable enough"
        )

    if len(soft_rows) == 0 and upstream_money_lane_actionable_blocked_rows > 0:
        if upstream_money_lane_current_live_repair_focus_rows > 0:
            live_focus_icaos_text = ", ".join(upstream_money_lane_current_live_repair_focus_icaos[:5])
            live_focus_icaos_set = set(upstream_money_lane_current_live_repair_focus_icaos)
            live_focus_detail_text = "; ".join(
                f"{item['icao']} {item.get('current_repair_focus_class') or item['diagnostic_blocker_reason_group']}"
                for item in upstream_money_lane_current_live_repair_focus_details[:3]
            )
            live_focus_work_label = (
                "operator review/repair work"
                if any(
                    str(item.get("current_repair_focus_class") or "").startswith(
                        "source_preference_review_ready"
                    )
                    for item in upstream_money_lane_current_live_repair_focus_details
                )
                else "repairs"
            )
            queued_focus_icaos = sorted(
                {
                    icao
                    for icao in upstream_money_lane_current_repair_focus_icaos
                    if icao not in live_focus_icaos_set
                }
                | {
                    icao
                    for icao in upstream_money_lane_post_window_repair_focus_icaos
                    if icao not in live_focus_icaos_set
                }
                | {
                    icao
                    for icao in upstream_money_lane_source_shadowed_quality_focus_icaos
                    if icao not in live_focus_icaos_set
                }
            )
            queued_focus_icaos_text = ", ".join(queued_focus_icaos[:5])
            next_action = (
                "keep watch-only cancelled rows out of soft support; focus active non-timing "
                f"{live_focus_work_label} on "
                f"{upstream_money_lane_current_live_repair_focus_rows} live row(s)"
                f"{': ' + live_focus_icaos_text if live_focus_icaos_text else ''}"
            )
            if live_focus_detail_text:
                next_action += f" ({live_focus_detail_text})"
            if queued_focus_icaos:
                next_action += (
                    "; keep the remaining post-timing repair subset queued"
                    f"{': ' + queued_focus_icaos_text if queued_focus_icaos_text else ''}"
                )
        elif upstream_money_lane_post_window_repair_focus_rows > 0:
            post_window_icaos_text = ", ".join(upstream_money_lane_post_window_repair_focus_icaos[:5])
            next_action = (
                "keep watch-only cancelled rows out of soft support; queue the post-window repair subset "
                f"({upstream_money_lane_post_window_repair_focus_rows} rows"
                f"{': ' + post_window_icaos_text if post_window_icaos_text else ''}) before widening soft support"
            )
        elif upstream_money_lane_source_shadowed_quality_focus_rows > 0:
            source_shadowed_icaos_text = ", ".join(upstream_money_lane_source_shadowed_quality_focus_icaos[:5])
            next_action = (
                "keep watch-only cancelled rows out of soft support; queue the source-shadowed quality subset "
                f"({upstream_money_lane_source_shadowed_quality_focus_rows} rows"
                f"{': ' + source_shadowed_icaos_text if source_shadowed_icaos_text else ''}) until source/runtime repair stops leading"
            )
        elif upstream_money_lane_current_repair_focus_rows > 0:
            focus_icaos_text = ", ".join(upstream_money_lane_current_repair_focus_icaos[:5])
            next_action = (
                "keep watch-only cancelled rows out of soft support; isolate the smaller non-timing current repair subset "
                f"({upstream_money_lane_current_repair_focus_rows} rows"
                f"{': ' + focus_icaos_text if focus_icaos_text else ''}) before widening soft support"
            )
        elif top_upstream_reason_group == "timing_watch_only:cancelled":
            if upstream_money_lane_current_actionable_blocked_rows > 0:
                if top_upstream_current_blocker_class == "timing" or str(
                    top_upstream_current_reason_group or ""
                ).startswith("timing_"):
                    next_action = (
                        "keep watch-only cancelled rows out of soft support; wait for fresh entry-window "
                        f"money-lane rows instead of repairing timing-cancelled rows ({upstream_money_lane_current_actionable_blocked_rows} current-ish rows)"
                        f"{': top current blocker ' + top_upstream_current_blocker_class if top_upstream_current_blocker_class else ''}"
                        f"{' / ' + top_upstream_current_reason_group if top_upstream_current_reason_group else ''}"
                    )
                else:
                    next_action = (
                        "keep watch-only cancelled rows out of soft support; focus repairs on the smaller current-ish "
                        f"money-lane subset ({upstream_money_lane_current_actionable_blocked_rows} rows)"
                        f"{': top current blocker ' + top_upstream_current_blocker_class if top_upstream_current_blocker_class else ''}"
                        f"{' / ' + top_upstream_current_reason_group if top_upstream_current_reason_group else ''}"
                    )
            else:
                next_action = (
                    "wait for fresh entry-window money-lane rows; do not widen soft support just to absorb "
                    "watch-only cancelled rows"
                )
        else:
            next_action = (
                "inspect upstream money-lane blocker concentration before widening soft support"
                f"{': top blocker ' + top_upstream_blocker_class if top_upstream_blocker_class else ''}"
                f"{' / ' + top_upstream_reason_group if top_upstream_reason_group else ''}"
            )
        soft_zero_reason = "upstream_money_lane_rows_blocked_before_soft_support"
    elif len(soft_rows) == 0 and upstream_money_lane_zero_reason:
        soft_zero_reason = upstream_money_lane_zero_reason
    elif len(soft_rows) == 0:
        soft_zero_reason = "no_soft_supported_rows_present"
    else:
        soft_zero_reason = None

    control_rows = [
        check_row(
            check="soft_supported_closed_rows",
            current=len(closed),
            threshold=f"validation={VALIDATION_MIN_CLOSED}, edge={EDGE_MIN_CLOSED}, promotion={PROMOTION_MIN_CLOSED}",
            status="pass" if len(closed) >= PROMOTION_MIN_CLOSED else "track" if len(closed) >= VALIDATION_MIN_CLOSED else "wait",
            note="This lane is exploratory only; it measures whether relaxed paper candidates deserve future promotion review.",
        ),
        check_row(
            check="soft_supported_pnl_positive",
            current=pnl,
            threshold="> 0",
            status="pass" if pnl > 0 and len(closed) >= VALIDATION_MIN_CLOSED else "fail" if len(closed) >= VALIDATION_MIN_CLOSED else "wait",
            note="Positive settled-truth PnL is the first sign that relaxed support might be useful.",
        ),
        check_row(
            check="soft_supported_win_rate",
            current=win_rate,
            threshold=f">= {MIN_WIN_RATE:.2f}",
            status="pass" if (win_rate or 0.0) >= MIN_WIN_RATE and len(closed) >= VALIDATION_MIN_CLOSED else "fail" if len(closed) >= VALIDATION_MIN_CLOSED else "wait",
            note="We want soft support to clear at least the same basic hit-rate bar before taking it seriously.",
        ),
        check_row(
            check="soft_top_icao_concentration",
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
            note="If one city carries the whole result, the relaxed lane is still too fragile to trust.",
        ),
        check_row(
            check="soft_distinct_closed_icaos",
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
            note="Soft support cannot move toward strict-review if one narrow city cluster explains the result.",
        ),
        check_row(
            check="soft_decision_snapshot_mismatch",
            current={
                "rows": len(decision_snapshot_mismatch_rows),
                "icaos": decision_snapshot_mismatch_icaos,
            },
            threshold="prefer 0 current soft rows where snapshot brain differs from current decision",
            status="track" if decision_snapshot_mismatch_rows else "pass",
            note="A mismatch means the current weather-brain head moved since the row snapshot; keep soft-only and inspect before any strict-review discussion.",
        ),
    ]
    class_rows = soft_class_rows(soft_rows)
    by_soft_class_decision = Counter(str(row.get("decision") or "") for row in class_rows if row.get("decision"))

    summary = {
        "stage": stage,
        "verdict": verdict,
        "soft_support_verdict": verdict,
        "next_action": next_action,
        "soft_supported_rows_raw": len(raw_soft_rows),
        "soft_supported_rows": len(soft_rows),
        "source_quarantined_soft_rows": len(quarantined_source_rows),
        "source_quarantined_soft_icaos": sorted(
            {
                str(row.get("icao") or "").strip().upper()
                for row in quarantined_source_rows
                if str(row.get("icao") or "").strip()
            }
        ),
        "soft_supported_closed_rows": len(closed),
        "soft_supported_pending_truth_rows": len(pending),
        "current_soft_open_rows": len(pending),
        "current_soft_open_icaos": current_soft_open_icaos,
        "current_soft_open_details": current_soft_open,
        "soft_supported_pending_truth_details": current_soft_open,
        "current_soft_open_by_class": dict(current_soft_open_by_class),
        "current_soft_open_by_timing": dict(current_soft_open_by_timing),
        "current_soft_open_by_source_trust": dict(current_soft_open_by_source_trust),
        "current_soft_open_by_brain_verdict": dict(current_soft_open_by_brain_verdict),
        "current_soft_open_by_link_status": dict(current_soft_open_by_link_status),
        "soft_supported_wins": wins,
        "soft_supported_losses": losses,
        "soft_supported_win_rate": win_rate,
        "soft_supported_pnl_usd": pnl,
        "soft_closed_rows": len(closed),
        "soft_pending_truth_rows": len(pending),
        "soft_wins": wins,
        "soft_losses": losses,
        "soft_win_rate": win_rate,
        "soft_pnl_usd": pnl,
        "soft_supported_by_strategy": dict(by_strategy_all),
        "soft_closed_by_strategy": dict(by_strategy_closed),
        "soft_supported_by_class": dict(by_soft_class_all),
        "soft_closed_by_class": dict(by_soft_class_closed),
        "by_soft_class_decision": dict(by_soft_class_decision),
        "soft_zero_reason": soft_zero_reason,
        "upstream_money_lane_rows": upstream_money_lane_rows,
        "upstream_money_lane_blocked_rows": upstream_money_lane_blocked_rows,
        "upstream_money_lane_actionable_blocked_rows": upstream_money_lane_actionable_blocked_rows,
        "upstream_money_lane_current_actionable_blocked_rows": upstream_money_lane_current_actionable_blocked_rows,
        "upstream_money_lane_current_repair_focus_rows": upstream_money_lane_current_repair_focus_rows,
        "upstream_money_lane_current_repair_focus_icaos": upstream_money_lane_current_repair_focus_icaos,
        "upstream_money_lane_current_repair_focus_details": upstream_money_lane_current_repair_focus_details,
        "upstream_money_lane_current_live_repair_focus_rows": upstream_money_lane_current_live_repair_focus_rows,
        "upstream_money_lane_current_live_repair_focus_icaos": upstream_money_lane_current_live_repair_focus_icaos,
        "upstream_money_lane_current_live_repair_focus_details": upstream_money_lane_current_live_repair_focus_details,
        "upstream_money_lane_post_window_repair_focus_rows": upstream_money_lane_post_window_repair_focus_rows,
        "upstream_money_lane_post_window_repair_focus_icaos": upstream_money_lane_post_window_repair_focus_icaos,
        "upstream_money_lane_post_window_repair_focus_details": upstream_money_lane_post_window_repair_focus_details,
        "upstream_money_lane_source_shadowed_quality_focus_rows": upstream_money_lane_source_shadowed_quality_focus_rows,
        "upstream_money_lane_source_shadowed_quality_focus_icaos": upstream_money_lane_source_shadowed_quality_focus_icaos,
        "upstream_money_lane_source_shadowed_quality_focus_details": upstream_money_lane_source_shadowed_quality_focus_details,
        "current_repair_focus_rows": upstream_money_lane_current_repair_focus_rows,
        "current_repair_focus_icaos": upstream_money_lane_current_repair_focus_icaos,
        "current_repair_focus_details": upstream_money_lane_current_repair_focus_details,
        "current_live_repair_focus_rows": upstream_money_lane_current_live_repair_focus_rows,
        "current_live_repair_focus_icaos": upstream_money_lane_current_live_repair_focus_icaos,
        "current_live_repair_focus_details": upstream_money_lane_current_live_repair_focus_details,
        "post_window_repair_focus_rows": upstream_money_lane_post_window_repair_focus_rows,
        "post_window_repair_focus_icaos": upstream_money_lane_post_window_repair_focus_icaos,
        "post_window_repair_focus_details": upstream_money_lane_post_window_repair_focus_details,
        "source_shadowed_quality_focus_rows": upstream_money_lane_source_shadowed_quality_focus_rows,
        "source_shadowed_quality_focus_icaos": upstream_money_lane_source_shadowed_quality_focus_icaos,
        "source_shadowed_quality_focus_details": upstream_money_lane_source_shadowed_quality_focus_details,
        "upstream_money_lane_zero_reason": upstream_money_lane_zero_reason,
        "upstream_money_lane_actionable_blocker_class_counts": upstream_money_lane_actionable_blocker_class_counts,
        "upstream_money_lane_actionable_reason_group_counts": upstream_money_lane_actionable_reason_group_counts,
        "upstream_money_lane_actionable_timing_counts": upstream_money_lane_actionable_timing_counts,
        "upstream_money_lane_current_actionable_blocker_class_counts": upstream_money_lane_current_actionable_blocker_class_counts,
        "upstream_money_lane_current_actionable_reason_group_counts": upstream_money_lane_current_actionable_reason_group_counts,
        "upstream_money_lane_current_actionable_timing_counts": upstream_money_lane_current_actionable_timing_counts,
        "upstream_money_lane_current_repair_focus_blocker_class_counts": upstream_money_lane_current_repair_focus_blocker_class_counts,
        "upstream_money_lane_current_repair_focus_reason_group_counts": upstream_money_lane_current_repair_focus_reason_group_counts,
        "upstream_money_lane_current_repair_focus_timing_counts": upstream_money_lane_current_repair_focus_timing_counts,
        "upstream_money_lane_current_live_repair_focus_blocker_class_counts": upstream_money_lane_current_live_repair_focus_blocker_class_counts,
        "upstream_money_lane_current_live_repair_focus_reason_group_counts": upstream_money_lane_current_live_repair_focus_reason_group_counts,
        "upstream_money_lane_current_live_repair_focus_timing_counts": upstream_money_lane_current_live_repair_focus_timing_counts,
        "upstream_money_lane_post_window_repair_focus_class_counts": upstream_money_lane_post_window_repair_focus_class_counts,
        "upstream_money_lane_post_window_repair_focus_reason_group_counts": upstream_money_lane_post_window_repair_focus_reason_group_counts,
        "upstream_money_lane_post_window_repair_focus_timing_counts": upstream_money_lane_post_window_repair_focus_timing_counts,
        "upstream_money_lane_source_shadowed_quality_focus_class_counts": upstream_money_lane_source_shadowed_quality_focus_class_counts,
        "upstream_money_lane_source_shadowed_quality_focus_reason_group_counts": upstream_money_lane_source_shadowed_quality_focus_reason_group_counts,
        "upstream_money_lane_source_shadowed_quality_focus_timing_counts": upstream_money_lane_source_shadowed_quality_focus_timing_counts,
        "upstream_money_lane_top_blocker_class": top_upstream_blocker_class,
        "upstream_money_lane_top_reason_group": top_upstream_reason_group,
        "upstream_money_lane_top_timing_label": top_upstream_timing_label,
        "upstream_money_lane_current_top_blocker_class": top_upstream_current_blocker_class,
        "upstream_money_lane_current_top_reason_group": top_upstream_current_reason_group,
        "upstream_money_lane_current_top_timing_label": top_upstream_current_timing_label,
        "upstream_money_lane_current_repair_focus_top_blocker_class": top_upstream_current_repair_focus_blocker_class,
        "upstream_money_lane_current_repair_focus_top_reason_group": top_upstream_current_repair_focus_reason_group,
        "upstream_money_lane_current_repair_focus_top_timing_label": top_upstream_current_repair_focus_timing_label,
        "upstream_money_lane_current_live_repair_focus_top_blocker_class": top_upstream_current_live_repair_focus_blocker_class,
        "upstream_money_lane_current_live_repair_focus_top_reason_group": top_upstream_current_live_repair_focus_reason_group,
        "upstream_money_lane_current_live_repair_focus_top_timing_label": top_upstream_current_live_repair_focus_timing_label,
        "upstream_money_lane_post_window_repair_focus_top_class": top_upstream_post_window_repair_focus_class,
        "upstream_money_lane_post_window_repair_focus_top_reason_group": top_upstream_post_window_repair_focus_reason_group,
        "upstream_money_lane_post_window_repair_focus_top_timing_label": top_upstream_post_window_repair_focus_timing_label,
        "upstream_money_lane_source_shadowed_quality_focus_top_class": top_upstream_source_shadowed_quality_focus_class,
        "upstream_money_lane_source_shadowed_quality_focus_top_reason_group": top_upstream_source_shadowed_quality_focus_reason_group,
        "upstream_money_lane_source_shadowed_quality_focus_top_timing_label": top_upstream_source_shadowed_quality_focus_timing_label,
        "upstream_money_lane_interpretation": upstream_interpretation,
        "decision_snapshot_mismatch_rows": len(decision_snapshot_mismatch_rows),
        "decision_snapshot_mismatch_icaos": decision_snapshot_mismatch_icaos,
        "soft_closed_icaos": sorted(by_icao),
        "distinct_closed_icaos": distinct_closed_icaos,
        "top_icao": top_icao,
        "top_icao_share": top_icao_share,
        **threshold_unlocks(len(closed)),
        "promotion_target": "strict_review_only",
        "promotion_not_tg_live": True,
        "soft_class_next_unlocks": [
            {
                "soft_class": str(row.get("soft_class") or ""),
                "closed_rows": row.get("closed_rows"),
                "rows_to_10": row.get("rows_to_10"),
                "rows_to_25": row.get("rows_to_25"),
                "rows_to_40": row.get("rows_to_40"),
                "decision": row.get("decision"),
                "promotion_target": row.get("promotion_target"),
                "promotion_not_tg_live": row.get("promotion_not_tg_live"),
            }
            for row in class_rows
        ],
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_soft_support_control_board",
        "read_only": True,
        "money_allowed_by_this_report": False,
        "stage": summary.get("stage"),
        "verdict": summary.get("verdict"),
        "soft_support_verdict": summary.get("soft_support_verdict"),
        "soft_supported_rows": summary.get("soft_supported_rows"),
        "soft_supported_closed_rows": summary.get("soft_supported_closed_rows"),
        "soft_supported_pnl_usd": summary.get("soft_supported_pnl_usd"),
        "soft_supported_win_rate": summary.get("soft_supported_win_rate"),
        "current_soft_open_rows": summary.get("current_soft_open_rows"),
        "current_soft_open_details": summary.get("current_soft_open_details"),
        "upstream_money_lane_current_repair_focus_rows": summary.get(
            "upstream_money_lane_current_repair_focus_rows"
        ),
        "upstream_money_lane_current_repair_focus_icaos": summary.get(
            "upstream_money_lane_current_repair_focus_icaos"
        ),
        "upstream_money_lane_current_repair_focus_details": summary.get(
            "upstream_money_lane_current_repair_focus_details"
        ),
        "upstream_money_lane_current_live_repair_focus_rows": summary.get(
            "upstream_money_lane_current_live_repair_focus_rows"
        ),
        "upstream_money_lane_current_live_repair_focus_icaos": summary.get(
            "upstream_money_lane_current_live_repair_focus_icaos"
        ),
        "upstream_money_lane_current_live_repair_focus_details": summary.get(
            "upstream_money_lane_current_live_repair_focus_details"
        ),
        "upstream_money_lane_post_window_repair_focus_rows": summary.get(
            "upstream_money_lane_post_window_repair_focus_rows"
        ),
        "upstream_money_lane_post_window_repair_focus_icaos": summary.get(
            "upstream_money_lane_post_window_repair_focus_icaos"
        ),
        "upstream_money_lane_post_window_repair_focus_details": summary.get(
            "upstream_money_lane_post_window_repair_focus_details"
        ),
        "upstream_money_lane_source_shadowed_quality_focus_rows": summary.get(
            "upstream_money_lane_source_shadowed_quality_focus_rows"
        ),
        "upstream_money_lane_source_shadowed_quality_focus_icaos": summary.get(
            "upstream_money_lane_source_shadowed_quality_focus_icaos"
        ),
        "upstream_money_lane_source_shadowed_quality_focus_details": summary.get(
            "upstream_money_lane_source_shadowed_quality_focus_details"
        ),
        "current_repair_focus_rows": summary.get("current_repair_focus_rows"),
        "current_repair_focus_icaos": summary.get("current_repair_focus_icaos"),
        "current_repair_focus_details": summary.get("current_repair_focus_details"),
        "current_live_repair_focus_rows": summary.get("current_live_repair_focus_rows"),
        "current_live_repair_focus_icaos": summary.get("current_live_repair_focus_icaos"),
        "current_live_repair_focus_details": summary.get("current_live_repair_focus_details"),
        "post_window_repair_focus_rows": summary.get("post_window_repair_focus_rows"),
        "post_window_repair_focus_icaos": summary.get("post_window_repair_focus_icaos"),
        "post_window_repair_focus_details": summary.get("post_window_repair_focus_details"),
        "source_shadowed_quality_focus_rows": summary.get("source_shadowed_quality_focus_rows"),
        "source_shadowed_quality_focus_icaos": summary.get("source_shadowed_quality_focus_icaos"),
        "source_shadowed_quality_focus_details": summary.get("source_shadowed_quality_focus_details"),
        "upstream_money_lane_post_window_repair_focus_class_counts": summary.get("upstream_money_lane_post_window_repair_focus_class_counts"),
        "summary": summary,
        "rows": control_rows,
        "soft_classes": class_rows,
        "current_soft_open_details": current_soft_open,
        "decision_snapshot_mismatch_details": mismatch_details(decision_snapshot_mismatch_rows),
        "source_paths": {
            "paper_json": str(paper_json),
            "source_drilldown_json": str(source_drilldown_json),
        },
    }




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


def run_weather_brain_soft_support_control_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_soft_support_control_board()
    summary = payload["summary"]
    print(
        "weather_brain_soft_support_control_board "
        f"stage={summary['stage']} verdict={summary['soft_support_verdict']} "
        f"closed={summary['soft_supported_closed_rows']} pnl={summary['soft_supported_pnl_usd']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
