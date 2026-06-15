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
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
SOURCE_DRILLDOWN_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_soft_support_control_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_soft_support_control_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_soft_support_control_board.csv"

SOFT_PERMISSION = "paper_sim_weather_supported_soft"
CLOSED_OUTCOMES = {"paper_win", "paper_loss"}
SUPPORTED_PERMISSIONS = {
    "paper_sim_weather_supported",
    "paper_sim_weather_supported_soft",
    "paper_trial_weather_supported",
}
FALLBACK_MONEY_LANE_STRATEGIES = {"pre_peak_stall_upper_NO", "confirmed_bucket_lag"}

VALIDATION_MIN_CLOSED = 10
EDGE_MIN_CLOSED = 25
PROMOTION_MIN_CLOSED = 40
MIN_WIN_RATE = 0.50
MAX_VALIDATION_TOP_ICAO_SHARE = 0.70
MAX_EDGE_TOP_ICAO_SHARE = 0.60
MAX_PROMOTION_TOP_ICAO_SHARE = 0.50
MIN_EDGE_DISTINCT_ICAOS = 3
MIN_PROMOTION_DISTINCT_ICAOS = 4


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


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def ratio(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def source_hard_repair_icaos(payload: Mapping[str, Any]) -> set[str]:
    out = {
        str(item).strip().upper()
        for item in ((payload.get("summary") or {}).get("hard_source_repair_icaos") or [])
        if str(item).strip()
    }
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao and row.get("source_hard_repair_required"):
            out.add(icao)
    return out


def source_rows_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {
        str(row.get("icao") or "").strip().upper(): row
        for row in rows(payload)
        if str(row.get("icao") or "").strip()
    }


def counter_share(counter: Counter[str], total: int) -> tuple[str | None, int, float | None]:
    if total <= 0 or not counter:
        return None, 0, None
    name, count = counter.most_common(1)[0]
    return name, count, ratio(count, total)


def mapping_counts(value: Any) -> dict[str, int]:
    if not isinstance(value, Mapping):
        return {}
    out: dict[str, int] = {}
    for key, raw in value.items():
        name = str(key).strip()
        if not name:
            continue
        try:
            out[name] = int(raw)
        except (TypeError, ValueError):
            continue
    return out


def top_count_key(counts: Mapping[str, int]) -> str | None:
    normalized = mapping_counts(counts)
    if not normalized:
        return None
    return sorted(normalized, key=lambda key: (-normalized[key], key))[0]


def repair_focus_details(
    value: Any,
    *,
    source_rows_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    out: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, Mapping):
            continue
        icao = str(item.get("icao") or "").strip().upper()
        if not icao:
            continue
        current_repair_focus_class = str(item.get("current_repair_focus_class") or "").strip()
        source_row = (source_rows_by_icao or {}).get(icao) if source_rows_by_icao else None
        if (
            current_repair_focus_class == "source_context_replay"
            and isinstance(source_row, Mapping)
            and str(source_row.get("current_flow_block_type") or "").strip() == "source_context_replay"
            and str(source_row.get("resolution_class") or "").strip() == "source_preference_review_ready"
        ):
            current_repair_focus_class = "source_preference_review_ready_current"
        out.append(
            {
                "icao": icao,
                "local_date": item.get("local_date"),
                "diagnostic_blocker_class": str(item.get("diagnostic_blocker_class") or "unknown"),
                "diagnostic_blocker_reason_group": str(item.get("diagnostic_blocker_reason_group") or "unknown"),
                "paper_timing_label": str(item.get("paper_timing_label") or "unknown"),
                **(
                    {"current_repair_focus_class": current_repair_focus_class}
                    if current_repair_focus_class
                    else {}
                ),
                **(
                    {"post_window_repair_class": str(item.get("post_window_repair_class") or "unknown")}
                    if str(item.get("post_window_repair_class") or "").strip()
                    else {}
                ),
                **(
                    {
                        "source_shadowed_quality_repair_class": str(
                            item.get("source_shadowed_quality_repair_class") or "unknown"
                        )
                    }
                    if str(item.get("source_shadowed_quality_repair_class") or "").strip()
                    else {}
                ),
            }
        )
    return out


def explicit_money_lane_focus_from_rows(
    paper_rows: list[Mapping[str, Any]],
    *,
    source_rows_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
    money_lane_strategies: set[str] | None = None,
) -> dict[str, Any]:
    money_lane = {
        str(item).strip()
        for item in (money_lane_strategies or FALLBACK_MONEY_LANE_STRATEGIES)
        if str(item).strip()
    }
    blocked_money_lane_rows = [
        row
        for row in paper_rows
        if str(row.get("strategy") or "").strip() in money_lane
        and str(row.get("paper_permission") or "").strip() not in SUPPORTED_PERMISSIONS
    ]
    current_rows = [
        row
        for row in blocked_money_lane_rows
        if row.get("current_repair_allowed") is True
        and str(row.get("control_primary_blocker_class") or "").strip()
        not in {"", "telegram_gate_blockers"}
    ]
    current_live_rows = [
        row
        for row in current_rows
        if str(row.get("paper_timing_label") or "").strip() == "entry_window"
    ]
    post_window_rows = [
        row
        for row in blocked_money_lane_rows
        if row.get("post_timing_repair_candidate") is True
        and str(row.get("post_timing_primary_blocker_class") or "").strip()
        not in {"", "pure_timing_wait", "timing_after_fact_or_late_context"}
    ]

    def detail_rows(rows_: list[Mapping[str, Any]], class_field: str) -> list[dict[str, Any]]:
        detail_input = []
        for row in rows_:
            class_value = str(row.get(class_field) or "").strip()
            detail = {
                "icao": str(row.get("icao") or "").strip().upper(),
                "local_date": row.get("local_date"),
                "diagnostic_blocker_class": str(row.get("diagnostic_blocker_class") or "unknown"),
                "diagnostic_blocker_reason_group": str(
                    row.get("diagnostic_blocker_reason_group") or "unknown"
                ),
                "paper_timing_label": str(row.get("paper_timing_label") or "unknown"),
            }
            if class_field == "control_primary_blocker_class":
                detail["current_repair_focus_class"] = class_value
            elif class_field == "post_timing_primary_blocker_class":
                detail["post_window_repair_class"] = class_value
            detail_input.append(detail)
        return repair_focus_details(detail_input, source_rows_by_icao=source_rows_by_icao)

    return {
        "current_rows": current_rows,
        "current_icaos": sorted(
            {str(row.get("icao") or "").strip().upper() for row in current_rows if str(row.get("icao") or "").strip()}
        ),
        "current_details": detail_rows(current_rows, "control_primary_blocker_class"),
        "current_class_counts": dict(
            Counter(str(row.get("diagnostic_blocker_class") or "unknown") for row in current_rows)
        ),
        "current_reason_counts": dict(
            Counter(str(row.get("diagnostic_blocker_reason_group") or "unknown") for row in current_rows)
        ),
        "current_timing_counts": dict(
            Counter(str(row.get("paper_timing_label") or "unknown") for row in current_rows)
        ),
        "current_live_rows": current_live_rows,
        "current_live_icaos": sorted(
            {str(row.get("icao") or "").strip().upper() for row in current_live_rows if str(row.get("icao") or "").strip()}
        ),
        "current_live_details": detail_rows(current_live_rows, "control_primary_blocker_class"),
        "current_live_class_counts": dict(
            Counter(str(row.get("diagnostic_blocker_class") or "unknown") for row in current_live_rows)
        ),
        "current_live_reason_counts": dict(
            Counter(str(row.get("diagnostic_blocker_reason_group") or "unknown") for row in current_live_rows)
        ),
        "current_live_timing_counts": dict(
            Counter(str(row.get("paper_timing_label") or "unknown") for row in current_live_rows)
        ),
        "post_window_rows": post_window_rows,
        "post_window_icaos": sorted(
            {str(row.get("icao") or "").strip().upper() for row in post_window_rows if str(row.get("icao") or "").strip()}
        ),
        "post_window_details": [
            {
                "icao": str(row.get("icao") or "").strip().upper(),
                "local_date": row.get("local_date"),
                "diagnostic_blocker_class": str(row.get("diagnostic_blocker_class") or "unknown"),
                "diagnostic_blocker_reason_group": str(row.get("diagnostic_blocker_reason_group") or "unknown"),
                "paper_timing_label": str(row.get("paper_timing_label") or "unknown"),
                "post_window_repair_class": str(
                    row.get("post_timing_primary_blocker_class") or "unknown"
                ),
            }
            for row in sorted(
                post_window_rows,
                key=lambda item: (
                    str(item.get("icao") or "").strip().upper(),
                    str(item.get("local_date") or ""),
                    str(item.get("paper_timing_label") or ""),
                    str(item.get("diagnostic_blocker_reason_group") or ""),
                ),
            )
        ],
        "post_window_class_counts": dict(
            Counter(str(row.get("post_timing_primary_blocker_class") or "unknown") for row in post_window_rows)
        ),
        "post_window_reason_counts": dict(
            Counter(str(row.get("diagnostic_blocker_reason_group") or "unknown") for row in post_window_rows)
        ),
        "post_window_timing_counts": dict(
            Counter(str(row.get("paper_timing_label") or "unknown") for row in post_window_rows)
        ),
    }


def upstream_blocker_interpretation(
    *,
    top_blocker_class: str | None,
    top_reason_group: str | None,
    top_timing_label: str | None,
) -> str | None:
    if top_reason_group == "timing_watch_only:cancelled":
        return (
            "Most current money-lane rows are already in watch-only cancelled timing state; "
            "this is a real timing/policy blocker, not a soft-lane accounting bug."
        )
    if top_reason_group == "after_fact_market_already_moved":
        return (
            "A large share of money-lane rows are already after-fact; waiting for fresh entry-window rows "
            "is more useful than widening soft support."
        )
    if top_blocker_class == "timing":
        return "Timing is the dominant upstream blocker for money-lane rows right now."
    if top_blocker_class == "brain":
        return "Brain/head disagreement is the dominant upstream blocker for money-lane rows right now."
    if top_blocker_class == "bucket_alignment":
        return "Bucket alignment is the dominant upstream blocker for money-lane rows right now."
    if top_blocker_class == "source":
        return "Source trust/repair is the dominant upstream blocker for money-lane rows right now."
    if top_blocker_class == "core_market":
        return "Core-market confirmation is the dominant upstream blocker for money-lane rows right now."
    if top_timing_label:
        return f"Most upstream money-lane blockers are clustering in `{top_timing_label}` timing state."
    return None


def stage_name(closed_rows: int) -> str:
    if closed_rows < VALIDATION_MIN_CLOSED:
        return "collecting_soft_support_closes"
    if closed_rows < EDGE_MIN_CLOSED:
        return "soft_validation_window"
    if closed_rows < PROMOTION_MIN_CLOSED:
        return "soft_edge_window"
    return "soft_promotion_window"


def threshold_unlocks(closed_rows: int) -> dict[str, int]:
    return {
        "rows_to_10": max(0, VALIDATION_MIN_CLOSED - closed_rows),
        "rows_to_25": max(0, EDGE_MIN_CLOSED - closed_rows),
        "rows_to_40": max(0, PROMOTION_MIN_CLOSED - closed_rows),
    }


def check_row(*, check: str, current: Any, threshold: str, status: str, note: str) -> dict[str, Any]:
    return {
        "check": check,
        "current": current,
        "threshold": threshold,
        "status": status,
        "note": note,
        "read_only": True,
    }


def mismatch_details(rows_: list[Mapping[str, Any]], *, limit: int = 10) -> list[dict[str, Any]]:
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
                "paper_permission": row.get("paper_permission"),
                "paper_soft_reason": row.get("paper_soft_reason"),
                "brain_verdict": row.get("brain_verdict"),
                "current_brain_verdict": row.get("current_brain_verdict"),
                "current_source_trust": row.get("current_source_trust"),
                "paper_timing_label": row.get("paper_timing_label"),
                "weather_brain_gate": row.get("weather_brain_gate"),
            }
        )
    return out


def current_soft_open_details(rows_: list[Mapping[str, Any]], *, limit: int = 20) -> list[dict[str, Any]]:
    items = [
        row
        for row in rows_
        if str(row.get("paper_outcome") or "") == "paper_pending_truth"
    ]
    items.sort(
        key=lambda row: (
            str(row.get("local_date") or ""),
            str(row.get("paper_timing_label") or ""),
            str(row.get("icao") or ""),
            str(row.get("strategy") or ""),
        ),
        reverse=True,
    )
    out: list[dict[str, Any]] = []
    for row in items[:limit]:
        out.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "strategy_bucket": row.get("strategy_bucket"),
                "paper_permission": row.get("paper_permission"),
                "paper_outcome": row.get("paper_outcome"),
                "paper_soft_reason": row.get("paper_soft_reason"),
                "paper_timing_label": row.get("paper_timing_label"),
                "preflip_bucket_link_status": row.get("preflip_bucket_link_status"),
                "weather_brain_gate": row.get("weather_brain_gate"),
                "brain_verdict": row.get("brain_verdict"),
                "current_brain_verdict": row.get("current_brain_verdict"),
                "current_source_trust": row.get("current_source_trust"),
                "entry_price": row.get("entry_price"),
            }
        )
    return out


def soft_class(row: Mapping[str, Any]) -> str:
    reason = str(row.get("paper_soft_reason") or "").strip()
    if reason:
        return reason
    gate = str(row.get("weather_brain_gate") or "").strip()
    strategy = str(row.get("strategy") or "").strip()
    timing = str(row.get("paper_timing_label") or "").strip()
    return "|".join(part for part in [gate, strategy, timing] if part) or "unknown_soft_class"


def soft_class_rows(soft_rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    class_names = sorted({soft_class(row) for row in soft_rows})
    out: list[dict[str, Any]] = []
    for class_name in class_names:
        class_all = [row for row in soft_rows if soft_class(row) == class_name]
        closed = [row for row in class_all if str(row.get("paper_outcome") or "") in CLOSED_OUTCOMES]
        wins = sum(1 for row in closed if str(row.get("paper_outcome") or "") == "paper_win")
        losses = sum(1 for row in closed if str(row.get("paper_outcome") or "") == "paper_loss")
        pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4)
        win_rate = ratio(wins, len(closed))
        by_icao = Counter(str(row.get("icao") or "").upper() for row in closed if str(row.get("icao") or "").strip())
        top_icao, top_icao_count, top_icao_share = counter_share(by_icao, len(closed))
        distinct_icaos = sorted(by_icao)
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
            and len(distinct_icaos) >= MIN_EDGE_DISTINCT_ICAOS
        )
        promotion_ok = (
            len(closed) >= PROMOTION_MIN_CLOSED
            and pnl > 0
            and (win_rate or 0.0) >= MIN_WIN_RATE
            and (top_icao_share or 0.0) <= MAX_PROMOTION_TOP_ICAO_SHARE
            and len(distinct_icaos) >= MIN_PROMOTION_DISTINCT_ICAOS
        )
        if len(closed) < VALIDATION_MIN_CLOSED:
            decision = "collect_more_before_class_judgment"
            next_action = "keep class soft-only until at least 10 closed rows"
        elif len(closed) < EDGE_MIN_CLOSED:
            decision = "class_validation_pass_observe_to_25" if validation_ok else "class_validation_fail_keep_soft_only"
            next_action = "keep class soft-only; collect toward 25 before strict-review discussion"
        elif len(closed) < PROMOTION_MIN_CLOSED:
            decision = "class_edge_pass_observe_to_40" if edge_ok else "class_edge_fail_keep_soft_only"
            next_action = "keep class soft-only; collect toward 40 before promotion review"
        else:
            decision = "strict_review_candidate_only" if promotion_ok else "class_promotion_fail_keep_soft_only"
            next_action = (
                "review this class for strict-review only; do not promote to TG/live"
                if promotion_ok
                else "keep this class soft-only; it failed promotion durability gates"
            )
        out.append(
            {
                "soft_class": class_name,
                "soft_rows": len(class_all),
                "closed_rows": len(closed),
                "wins": wins,
                "losses": losses,
                "win_rate": win_rate,
                "pnl_usd": pnl,
                "distinct_icaos": distinct_icaos,
                "top_icao": top_icao,
                "top_icao_count": top_icao_count,
                "top_icao_share": top_icao_share,
                **threshold_unlocks(len(closed)),
                "decision": decision,
                "promotion_target": "strict_review_only",
                "promotion_not_tg_live": True,
                "next_action": next_action,
                "read_only": True,
            }
        )
    return out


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
    if upstream_money_lane_current_repair_focus_rows == 0 and explicit_focus["current_rows"]:
        upstream_money_lane_current_repair_focus_rows = len(explicit_focus["current_rows"])
        upstream_money_lane_current_repair_focus_icaos = explicit_focus["current_icaos"]
        upstream_money_lane_current_repair_focus_details = explicit_focus["current_details"]
    if upstream_money_lane_current_live_repair_focus_rows == 0 and explicit_focus["current_live_rows"]:
        upstream_money_lane_current_live_repair_focus_rows = len(explicit_focus["current_live_rows"])
        upstream_money_lane_current_live_repair_focus_icaos = explicit_focus["current_live_icaos"]
        upstream_money_lane_current_live_repair_focus_details = explicit_focus["current_live_details"]
    if upstream_money_lane_post_window_repair_focus_rows == 0 and explicit_focus["post_window_rows"]:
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
    if not upstream_money_lane_current_repair_focus_blocker_class_counts and explicit_focus["current_rows"]:
        upstream_money_lane_current_repair_focus_blocker_class_counts = explicit_focus["current_class_counts"]
    if not upstream_money_lane_current_repair_focus_reason_group_counts and explicit_focus["current_rows"]:
        upstream_money_lane_current_repair_focus_reason_group_counts = explicit_focus["current_reason_counts"]
    if not upstream_money_lane_current_repair_focus_timing_counts and explicit_focus["current_rows"]:
        upstream_money_lane_current_repair_focus_timing_counts = explicit_focus["current_timing_counts"]
    if (
        not upstream_money_lane_current_live_repair_focus_blocker_class_counts
        and explicit_focus["current_live_rows"]
    ):
        upstream_money_lane_current_live_repair_focus_blocker_class_counts = explicit_focus["current_live_class_counts"]
    if (
        not upstream_money_lane_current_live_repair_focus_reason_group_counts
        and explicit_focus["current_live_rows"]
    ):
        upstream_money_lane_current_live_repair_focus_reason_group_counts = explicit_focus["current_live_reason_counts"]
    if not upstream_money_lane_current_live_repair_focus_timing_counts and explicit_focus["current_live_rows"]:
        upstream_money_lane_current_live_repair_focus_timing_counts = explicit_focus["current_live_timing_counts"]
    if not upstream_money_lane_post_window_repair_focus_class_counts and explicit_focus["post_window_rows"]:
        upstream_money_lane_post_window_repair_focus_class_counts = explicit_focus["post_window_class_counts"]
    if not upstream_money_lane_post_window_repair_focus_reason_group_counts and explicit_focus["post_window_rows"]:
        upstream_money_lane_post_window_repair_focus_reason_group_counts = explicit_focus["post_window_reason_counts"]
    if not upstream_money_lane_post_window_repair_focus_timing_counts and explicit_focus["post_window_rows"]:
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
                    if icao not in set(upstream_money_lane_current_live_repair_focus_icaos)
                }
                | set(upstream_money_lane_post_window_repair_focus_icaos)
                | set(upstream_money_lane_source_shadowed_quality_focus_icaos)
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

    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_soft_support_control_board",
        "read_only": True,
        "money_allowed_by_this_report": False,
        "summary": {
            "stage": stage,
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
            "upstream_money_lane_source_shadowed_quality_focus_rows": (
                upstream_money_lane_source_shadowed_quality_focus_rows
            ),
            "upstream_money_lane_source_shadowed_quality_focus_icaos": (
                upstream_money_lane_source_shadowed_quality_focus_icaos
            ),
            "upstream_money_lane_source_shadowed_quality_focus_details": (
                upstream_money_lane_source_shadowed_quality_focus_details
            ),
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
            "upstream_money_lane_source_shadowed_quality_focus_class_counts": (
                upstream_money_lane_source_shadowed_quality_focus_class_counts
            ),
            "upstream_money_lane_source_shadowed_quality_focus_reason_group_counts": (
                upstream_money_lane_source_shadowed_quality_focus_reason_group_counts
            ),
            "upstream_money_lane_source_shadowed_quality_focus_timing_counts": (
                upstream_money_lane_source_shadowed_quality_focus_timing_counts
            ),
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
        },
        "rows": control_rows,
        "soft_classes": class_rows,
        "current_soft_open_details": current_soft_open,
        "decision_snapshot_mismatch_details": mismatch_details(decision_snapshot_mismatch_rows),
        "source_paths": {
            "paper_json": str(paper_json),
            "source_drilldown_json": str(source_drilldown_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Soft Support Control Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only exploratory control board**. This does not enable live or change strict money-lane policy.",
        "",
        f"- Stage: **{s.get('stage')}**",
        f"- Verdict: **{s.get('soft_support_verdict')}**",
        f"- Next action: **{s.get('next_action')}**",
        f"- Soft-supported rows raw/eligible: **{s.get('soft_supported_rows_raw')} / {s.get('soft_supported_rows')}**",
        f"- Source-quarantined soft rows: **{s.get('source_quarantined_soft_rows')}** `{s.get('source_quarantined_soft_icaos')}`",
        f"- Soft-supported rows: **{s.get('soft_supported_rows')}**",
        f"- Soft zero reason: **{s.get('soft_zero_reason')}**",
        f"- Soft-supported closed rows: **{s.get('soft_supported_closed_rows')}**",
        f"- Soft-supported pending truth rows: **{s.get('soft_supported_pending_truth_rows')}**",
        f"- Upstream money-lane rows / blocked / actionable blocked: **{s.get('upstream_money_lane_rows')} / {s.get('upstream_money_lane_blocked_rows')} / {s.get('upstream_money_lane_actionable_blocked_rows')}**",
        f"- Upstream current-ish actionable blocked rows: **{s.get('upstream_money_lane_current_actionable_blocked_rows')}**",
        f"- Upstream non-timing current repair-focus rows: **{s.get('upstream_money_lane_current_repair_focus_rows')}** `{s.get('upstream_money_lane_current_repair_focus_icaos')}`",
        f"- Upstream repair-focus details: `{s.get('upstream_money_lane_current_repair_focus_details')}`",
        f"- Upstream live-now repair-focus rows: **{s.get('upstream_money_lane_current_live_repair_focus_rows')}** `{s.get('upstream_money_lane_current_live_repair_focus_icaos')}`",
        f"- Upstream live-now repair-focus details: `{s.get('upstream_money_lane_current_live_repair_focus_details')}`",
        f"- Upstream post-window repair-focus rows: **{s.get('upstream_money_lane_post_window_repair_focus_rows')}** `{s.get('upstream_money_lane_post_window_repair_focus_icaos')}`",
        f"- Upstream post-window repair-focus details: `{s.get('upstream_money_lane_post_window_repair_focus_details')}`",
        f"- Upstream source-shadowed quality rows: **{s.get('upstream_money_lane_source_shadowed_quality_focus_rows')}** `{s.get('upstream_money_lane_source_shadowed_quality_focus_icaos')}`",
        f"- Upstream source-shadowed quality details: `{s.get('upstream_money_lane_source_shadowed_quality_focus_details')}`",
        f"- Upstream money-lane zero reason: `{s.get('upstream_money_lane_zero_reason')}`",
        f"- Upstream money-lane actionable blocker classes: `{s.get('upstream_money_lane_actionable_blocker_class_counts')}`",
        f"- Upstream money-lane actionable reason groups: `{s.get('upstream_money_lane_actionable_reason_group_counts')}`",
        f"- Upstream money-lane actionable timing: `{s.get('upstream_money_lane_actionable_timing_counts')}`",
        f"- Upstream current-ish actionable blocker classes: `{s.get('upstream_money_lane_current_actionable_blocker_class_counts')}`",
        f"- Upstream current-ish actionable reason groups: `{s.get('upstream_money_lane_current_actionable_reason_group_counts')}`",
        f"- Upstream current-ish actionable timing: `{s.get('upstream_money_lane_current_actionable_timing_counts')}`",
        f"- Upstream repair-focus blocker classes: `{s.get('upstream_money_lane_current_repair_focus_blocker_class_counts')}`",
        f"- Upstream repair-focus reason groups: `{s.get('upstream_money_lane_current_repair_focus_reason_group_counts')}`",
        f"- Upstream repair-focus timing: `{s.get('upstream_money_lane_current_repair_focus_timing_counts')}`",
        f"- Upstream live-now repair-focus blocker classes: `{s.get('upstream_money_lane_current_live_repair_focus_blocker_class_counts')}`",
        f"- Upstream live-now repair-focus reason groups: `{s.get('upstream_money_lane_current_live_repair_focus_reason_group_counts')}`",
        f"- Upstream live-now repair-focus timing: `{s.get('upstream_money_lane_current_live_repair_focus_timing_counts')}`",
        f"- Upstream post-window repair-focus classes: `{s.get('upstream_money_lane_post_window_repair_focus_class_counts')}`",
        f"- Upstream post-window repair-focus reason groups: `{s.get('upstream_money_lane_post_window_repair_focus_reason_group_counts')}`",
        f"- Upstream post-window repair-focus timing: `{s.get('upstream_money_lane_post_window_repair_focus_timing_counts')}`",
        f"- Upstream source-shadowed quality classes: `{s.get('upstream_money_lane_source_shadowed_quality_focus_class_counts')}`",
        f"- Upstream source-shadowed quality reason groups: `{s.get('upstream_money_lane_source_shadowed_quality_focus_reason_group_counts')}`",
        f"- Upstream source-shadowed quality timing: `{s.get('upstream_money_lane_source_shadowed_quality_focus_timing_counts')}`",
        f"- Upstream money-lane top blocker / reason / timing: **{s.get('upstream_money_lane_top_blocker_class')} / {s.get('upstream_money_lane_top_reason_group')} / {s.get('upstream_money_lane_top_timing_label')}**",
        f"- Upstream current-ish top blocker / reason / timing: **{s.get('upstream_money_lane_current_top_blocker_class')} / {s.get('upstream_money_lane_current_top_reason_group')} / {s.get('upstream_money_lane_current_top_timing_label')}**",
        f"- Upstream repair-focus top blocker / reason / timing: **{s.get('upstream_money_lane_current_repair_focus_top_blocker_class')} / {s.get('upstream_money_lane_current_repair_focus_top_reason_group')} / {s.get('upstream_money_lane_current_repair_focus_top_timing_label')}**",
        f"- Upstream live-now repair-focus top blocker / reason / timing: **{s.get('upstream_money_lane_current_live_repair_focus_top_blocker_class')} / {s.get('upstream_money_lane_current_live_repair_focus_top_reason_group')} / {s.get('upstream_money_lane_current_live_repair_focus_top_timing_label')}**",
        f"- Upstream post-window repair-focus top class / reason / timing: **{s.get('upstream_money_lane_post_window_repair_focus_top_class')} / {s.get('upstream_money_lane_post_window_repair_focus_top_reason_group')} / {s.get('upstream_money_lane_post_window_repair_focus_top_timing_label')}**",
        f"- Upstream source-shadowed quality top class / reason / timing: **{s.get('upstream_money_lane_source_shadowed_quality_focus_top_class')} / {s.get('upstream_money_lane_source_shadowed_quality_focus_top_reason_group')} / {s.get('upstream_money_lane_source_shadowed_quality_focus_top_timing_label')}**",
        f"- Upstream interpretation: **{s.get('upstream_money_lane_interpretation')}**",
        f"- Current soft open ICAOs: `{s.get('current_soft_open_icaos')}`",
        f"- Current soft open by class: `{s.get('current_soft_open_by_class')}`",
        f"- Current soft open by timing: `{s.get('current_soft_open_by_timing')}`",
        f"- Current soft open by source trust: `{s.get('current_soft_open_by_source_trust')}`",
        f"- Current soft open by brain verdict: `{s.get('current_soft_open_by_brain_verdict')}`",
        f"- Current soft open by bucket link: `{s.get('current_soft_open_by_link_status')}`",
        f"- Soft-supported PnL: **{s.get('soft_supported_pnl_usd')}**",
        f"- Soft-supported win rate: **{s.get('soft_supported_win_rate')}**",
        f"- Decision snapshot mismatch rows: **{s.get('decision_snapshot_mismatch_rows')}** `{s.get('decision_snapshot_mismatch_icaos')}`",
        f"- Rows to validation/edge/promotion: **{s.get('rows_to_10')} / {s.get('rows_to_25')} / {s.get('rows_to_40')}**",
        f"- By strategy: `{s.get('soft_supported_by_strategy')}`",
        f"- By soft class: `{s.get('soft_supported_by_class')}`",
        f"- Promotion target: **{s.get('promotion_target')}**",
        f"- Promotion not TG/live: **{s.get('promotion_not_tg_live')}**",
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
    lines.extend(
        [
            "",
            "## Soft Classes",
            "",
            "| Class | Rows | Closed | To 10 | To 25 | To 40 | Win Rate | PnL | Decision | Target |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---|---|",
        ]
    )
    for row in payload.get("soft_classes") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {klass} | {rows} | {closed} | {to10} | {to25} | {to40} | {win_rate} | {pnl} | {decision} | {target} |".format(
                klass=row.get("soft_class"),
                rows=row.get("soft_rows"),
                closed=row.get("closed_rows"),
                to10=row.get("rows_to_10"),
                to25=row.get("rows_to_25"),
                to40=row.get("rows_to_40"),
                win_rate=row.get("win_rate"),
                pnl=row.get("pnl_usd"),
                decision=row.get("decision"),
                target=row.get("promotion_target"),
            )
        )
    current_soft_rows = payload.get("current_soft_open_details") or []
    if current_soft_rows:
        lines.extend(
            [
                "",
                "## Current Soft Open Rows",
                "",
                "| ICAO | Date | Strategy | Side | Bucket | Soft Class | Timing | Link | Brain | Current Source |",
                "|---|---|---|---|---:|---|---|---|---|---|",
            ]
        )
        for row in current_soft_rows:
            if not isinstance(row, Mapping):
                continue
            lines.append(
                "| {icao} | {date} | {strategy} | {side} | {bucket} | {soft} | {timing} | {link} | {brain} | {source} |".format(
                    icao=row.get("icao"),
                    date=row.get("local_date"),
                    strategy=row.get("strategy"),
                    side=row.get("side"),
                    bucket=row.get("strategy_bucket"),
                    soft=row.get("paper_soft_reason"),
                    timing=row.get("paper_timing_label"),
                    link=row.get("preflip_bucket_link_status"),
                    brain=row.get("current_brain_verdict") or row.get("brain_verdict"),
                    source=row.get("current_source_trust"),
                )
            )
    mismatch_rows = payload.get("decision_snapshot_mismatch_details") or []
    if mismatch_rows:
        lines.extend(
            [
                "",
                "## Decision Snapshot Mismatch",
                "",
                "| ICAO | Date | Strategy | Permission | Snapshot Brain | Current Brain | Current Source | Timing |",
                "|---|---|---|---|---|---|---|---|",
            ]
        )
        for row in mismatch_rows:
            if not isinstance(row, Mapping):
                continue
            lines.append(
                "| {icao} | {date} | {strategy} | {permission} | {brain} | {current_brain} | {source} | {timing} |".format(
                    icao=row.get("icao"),
                    date=row.get("local_date"),
                    strategy=row.get("strategy"),
                    permission=row.get("paper_permission"),
                    brain=row.get("brain_verdict"),
                    current_brain=row.get("current_brain_verdict"),
                    source=row.get("current_source_trust"),
                    timing=row.get("paper_timing_label"),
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
