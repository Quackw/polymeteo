"""Replay evidence helpers for weather-brain source reliability drilldown.

Pure helpers extracted from the source reliability board. They summarize
already-loaded intraday replay rows for operator diagnostics only; they do not
read/write files, change source policy, alter paper permissions, or touch
Telegram/live behavior.
"""

from __future__ import annotations

import math
from typing import Any, Mapping


def _rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def _safe_float(value: Any) -> float | None:
    if value in (None, "", "n/a", "—"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _latest_local_date_key(row: Mapping[str, Any]) -> str:
    return str(row.get("local_date") or "")


def replay_evidence_detail(payload: Mapping[str, Any], icao: str) -> dict[str, Any]:
    replay_rows = [
        row
        for row in _rows(payload)
        if str(row.get("icao") or "").strip().upper() == icao
    ]
    if not replay_rows:
        return {
            "replay_evidence_state": "missing_replay_evidence",
            "replay_promotion_hint": "run_intraday_replay_before_source_promotion",
        }

    replay_rows.sort(key=_latest_local_date_key)
    pending_verdicts = {None, "", "no_truth_overlay", "pending_truth"}
    closed_rows = [
        row
        for row in replay_rows
        if (
            row.get("truth_audit_verdict") not in pending_verdicts
            and row.get("truth_bucket") not in (None, "")
        )
        or _safe_float(row.get("bucket_error")) is not None
    ]
    truth_hit_rows = [
        row
        for row in closed_rows
        if str(row.get("truth_audit_verdict") or "") in {"exact_hit", "runner_up_hit"}
        or _safe_float(row.get("bucket_error")) == 0
    ]
    exact_rows = [
        row
        for row in closed_rows
        if str(row.get("truth_audit_verdict") or "") == "exact_hit"
        or _safe_float(row.get("bucket_error")) == 0
    ]
    miss_rows = [
        row
        for row in closed_rows
        if str(row.get("truth_audit_verdict") or "") in {"neighbor_miss", "wrong_bucket"}
    ]
    current = replay_rows[-1]
    current_truth_pending = current.get("truth_audit_verdict") in pending_verdicts and current.get("truth_bucket") in (None, "")
    if current_truth_pending:
        state = "current_truth_pending"
        hint = "current_truth_pending_keep_tg_suppressed"
    elif miss_rows:
        state = "replay_has_recent_miss"
        hint = "repair_replay_miss_before_source_promotion"
    elif closed_rows and len(closed_rows) == len(exact_rows):
        state = "closed_replay_clean"
        hint = "clean_history_but_keep_current_source_gate"
    elif truth_hit_rows:
        state = "closed_replay_partly_supportive"
        hint = "use_as_supporting_evidence_only"
    else:
        state = "replay_bootstrap_only"
        hint = "collect_more_closed_replay_rows"

    return {
        "replay_evidence_state": state,
        "replay_series_rows": len(replay_rows),
        "replay_closed_rows": len(closed_rows),
        "replay_truth_hit_rows": len(truth_hit_rows),
        "replay_exact_rows": len(exact_rows),
        "replay_miss_rows": len(miss_rows),
        "replay_closed_dates": [row.get("local_date") for row in closed_rows[-8:]],
        "replay_current_local_date": current.get("local_date"),
        "replay_current_status": current.get("replay_status"),
        "replay_current_timing_class": current.get("latest_timing_class"),
        "replay_current_head_visibility": current.get("head_visibility_answer"),
        "replay_current_truth_verdict": current.get("truth_audit_verdict"),
        "replay_current_truth_bucket": current.get("truth_bucket"),
        "replay_current_bucket_error": current.get("bucket_error"),
        "replay_current_primary_path": current.get("primary_path"),
        "replay_current_heating_path": current.get("heating_path"),
        "replay_current_latest_primary_bucket": current.get("latest_primary_bucket"),
        "replay_current_next_action": current.get("next_replay_action"),
        "replay_promotion_hint": hint,
    }


def replay_operator_detail(
    *,
    replay_detail: Mapping[str, Any],
    exposure_detail: Mapping[str, Any],
    hard_source: bool,
) -> dict[str, str]:
    if hard_source and exposure_detail.get("active_lane_exposure"):
        return {
            "replay_operator_state": "active_source_blocker_fix_now",
            "replay_operator_action": "repair source conflict before any strict/TG promotion",
        }
    if hard_source:
        return {
            "replay_operator_state": "source_repair_waiting_for_timing_or_evidence",
            "replay_operator_action": "keep suppressed; collect timing/evidence before promotion review",
        }
    state = str(replay_detail.get("replay_evidence_state") or "")
    lane_state = str(exposure_detail.get("current_lane_exposure_state") or "")
    if not state:
        return {
            "replay_operator_state": "no_replay_required",
            "replay_operator_action": "no replay action required for current source row",
        }
    if state == "missing_replay_evidence":
        return {
            "replay_operator_state": "run_intraday_replay",
            "replay_operator_action": "generate intraday replay before promotion review",
        }
    if state == "current_truth_pending":
        if lane_state in {"strict_blocked_by_timing", "strict_blocked_by_gate_or_policy"}:
            return {
                "replay_operator_state": "wait_current_truth_and_timing",
                "replay_operator_action": "wait for current truth and next valid local entry window",
            }
        return {
            "replay_operator_state": "wait_current_truth",
            "replay_operator_action": "wait for current truth closeout before changing promotion status",
        }
    if state == "replay_has_recent_miss":
        return {
            "replay_operator_state": "repair_replay_miss",
            "replay_operator_action": "inspect replay miss before promotion or source trust upgrade",
        }
    closed_rows = int(replay_detail.get("replay_closed_rows") or 0)
    if state == "closed_replay_clean" and closed_rows >= 10:
        return {
            "replay_operator_state": "replay_clean_review_ready",
            "replay_operator_action": "review clean replay sample; keep TG strict until full gate is clean",
        }
    if state == "closed_replay_clean":
        return {
            "replay_operator_state": "closed_bootstrap_only",
            "replay_operator_action": "clean but small replay sample; collect more closed rows",
        }
    return {
        "replay_operator_state": "collect_more_closed_replay",
        "replay_operator_action": "collect more closed replay rows before promotion review",
    }
