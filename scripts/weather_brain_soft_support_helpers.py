from __future__ import annotations

import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

SOFT_PERMISSION = "paper_sim_weather_supported_soft"
CLOSED_OUTCOMES = {"paper_win", "paper_loss"}
SUPPORTED_PERMISSIONS = {
    "paper_sim_weather_supported",
    "paper_sim_weather_supported_soft",
    "paper_trial_weather_supported",
}
FALLBACK_MONEY_LANE_STRATEGIES = {"pre_peak_stall_upper_NO", "confirmed_bucket_lag"}
LIVE_REPAIR_TIMING_LABELS = {"entry_window"}
NON_ACTIONABLE_REPAIR_FOCUS_DECISIONS = {
    "lesson_only",
    "paper_rehearsal",
    "review_only_city_quarantine",
    "watch_only",
}
WATCH_ONLY_NON_ACTIONABLE_POST_WINDOW_CLASSES = {
    "core_probability_fragile_review_after_window",
    "fragile_weather_review_after_window",
    "core_or_strategy_repair_after_window",
    "model_quality_core_probability_fragile_after_window",
    "model_quality_probability_surface_after_window",
    "model_quality_probability_surface_fragile_after_window",
}
EXPLICIT_POST_WINDOW_CLASS_NORMALIZATIONS = {
    "candidate_bucket_mismatch_current": "candidate_bucket_mismatch_late_or_historical",
    "core_or_strategy_repair": "core_or_strategy_repair_after_window",
    "core_probability_fragile_review": "core_probability_fragile_review_after_window",
    "fragile_weather_review": "fragile_weather_review_after_window",
    "source_context_replay": "source_context_replay_after_window",
    "strategy_above_candidate_quote_missing_current": "strategy_above_candidate_quote_missing_after_window",
}

VALIDATION_MIN_CLOSED = 10
EDGE_MIN_CLOSED = 25
PROMOTION_MIN_CLOSED = 40
MIN_WIN_RATE = 0.50
MAX_VALIDATION_TOP_ICAO_SHARE = 0.70
MAX_EDGE_TOP_ICAO_SHARE = 0.60
MAX_PROMOTION_TOP_ICAO_SHARE = 0.50
MIN_EDGE_DISTINCT_ICAOS = 3
MIN_PROMOTION_DISTINCT_ICAOS = 4
CSV_FIELDS = ["check", "current", "threshold", "status", "note"]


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
        if (
            current_repair_focus_class == "source_context_replay"
            and isinstance(source_row, Mapping)
            and str(source_row.get("current_flow_block_type") or "").strip() == "source_context_replay"
            and str(source_row.get("resolution_class") or "").strip() == "observed_support_refresh_required"
        ):
            current_repair_focus_class = "observed_support_refresh_current"
        if (
            current_repair_focus_class == "source_context_replay"
            and isinstance(source_row, Mapping)
            and str(source_row.get("current_flow_block_type") or "").strip() == "source_context_replay"
            and str(source_row.get("resolution_class") or "").strip() == "observed_source_split_replay_required"
        ):
            current_repair_focus_class = "observed_source_split_replay_current"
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


def _is_non_actionable_preflip_not_selected_focus(row: Mapping[str, Any]) -> bool:
    return any(
        [
            str(row.get("price_context_repair_class") or "").strip() == "strategy_not_selected_by_preflip_alignment",
            str(row.get("effective_flow_blocker_class") or "").strip() == "non_actionable_preflip_not_selected",
            str(row.get("timing_allowed_failure_class") or "").strip() == "strategy_not_selected_by_preflip_alignment",
        ]
    )


def _is_historical_repair_snapshot_cleared(row: Mapping[str, Any]) -> bool:
    return bool(row.get("historical_repair_snapshot_cleared"))


def explicit_money_lane_focus_from_rows(
    paper_rows: list[Mapping[str, Any]],
    *,
    source_rows_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
    money_lane_strategies: set[str] | None = None,
) -> dict[str, Any]:
    def normalized_post_window_class(row: Mapping[str, Any]) -> str:
        repair_class = str(row.get("post_timing_primary_blocker_class") or "").strip()
        if not repair_class:
            return "unknown"
        return EXPLICIT_POST_WINDOW_CLASS_NORMALIZATIONS.get(repair_class, repair_class)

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
    has_explicit_focus_flags = any(
        "current_repair_allowed" in row or "post_timing_repair_candidate" in row
        for row in blocked_money_lane_rows
    )
    current_rows = [
        row
        for row in blocked_money_lane_rows
        if row.get("current_repair_allowed") is True
        and str(row.get("strategy_decision") or "").strip()
        not in NON_ACTIONABLE_REPAIR_FOCUS_DECISIONS
        and str(row.get("control_primary_blocker_class") or "").strip()
        not in {"", "telegram_gate_blockers"}
    ]
    current_live_rows = [
        row for row in current_rows if str(row.get("paper_timing_label") or "").strip() in LIVE_REPAIR_TIMING_LABELS
    ]
    post_window_rows = [
        row
        for row in blocked_money_lane_rows
        if row.get("post_timing_repair_candidate") is True
        and str(row.get("paper_timing_label") or "").strip() not in LIVE_REPAIR_TIMING_LABELS
        and str(row.get("strategy_decision") or "").strip()
        not in NON_ACTIONABLE_REPAIR_FOCUS_DECISIONS
        and not _is_non_actionable_preflip_not_selected_focus(row)
        and not _is_historical_repair_snapshot_cleared(row)
        and str(row.get("post_timing_primary_blocker_class") or "").strip()
        not in {
            "",
            "pure_timing_wait",
            "timing_after_fact_or_late_context",
            "source_policy_shadow_wait_after_window",
            "review_only_low_core_bridge_after_window",
        }
        and not (
            str(row.get("paper_timing_label") or "").strip() == "watch_only"
            and normalized_post_window_class(row) in WATCH_ONLY_NON_ACTIONABLE_POST_WINDOW_CLASSES
        )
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
                detail["post_window_repair_class"] = normalized_post_window_class(row)
            detail_input.append(detail)
        return repair_focus_details(detail_input, source_rows_by_icao=source_rows_by_icao)

    return {
        "has_explicit_focus_flags": has_explicit_focus_flags,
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
            {
                str(row.get("icao") or "").strip().upper()
                for row in post_window_rows
                if str(row.get("icao") or "").strip()
            }
        ),
        "post_window_details": [
            {
                "icao": str(row.get("icao") or "").strip().upper(),
                "local_date": row.get("local_date"),
                "diagnostic_blocker_class": str(row.get("diagnostic_blocker_class") or "unknown"),
                "diagnostic_blocker_reason_group": str(row.get("diagnostic_blocker_reason_group") or "unknown"),
                "paper_timing_label": str(row.get("paper_timing_label") or "unknown"),
                "post_window_repair_class": normalized_post_window_class(row),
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
            Counter(normalized_post_window_class(row) for row in post_window_rows)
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
    items = [row for row in rows_ if str(row.get("paper_outcome") or "") == "paper_pending_truth"]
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
