from __future__ import annotations

from typing import Dict, Optional, Tuple

from gates.runtime_preview_gate_reports import _safe_float


def map_preview_verdict(evaluation: Dict[str, object]) -> Tuple[str, str]:
    requested_mode = str(evaluation.get("requested_mode") or "shadow")
    allowed_mode = str(evaluation.get("allowed_mode") or "shadow")
    blocked = bool(evaluation.get("blocked"))

    if not blocked and allowed_mode in {"preview", "canary", "live"}:
        return ("allow_preview", "preview_candidate")
    if blocked and allowed_mode == "preview" and requested_mode in {"preview", "canary", "live"}:
        return ("needs_review", "preview_candidate")
    return ("block_preview", "blocked")


def state_fingerprint(row: Dict[str, object]) -> str:
    parts = [
        row.get("signal_signature"),
        row.get("decision"),
        row.get("contract_label"),
        row.get("preview_verdict"),
        row.get("preview_status"),
        row.get("requested_mode"),
        row.get("allowed_mode"),
        row.get("nightly_zone"),
        row.get("action_candidate"),
        row.get("freshness_band"),
        row.get("market_window_band"),
        row.get("timing_status"),
        row.get("preview_pressure_class"),
        row.get("preview_subset_candidate"),
        row.get("blocking_gates"),
        row.get("blocking_reason"),
    ]
    return "|".join(str(part or "").strip() for part in parts)


def signal_signature(decision: str, contract_label: Optional[str]) -> str:
    normalized_decision = str(decision or "").strip() or "signal"
    normalized_contract = str(contract_label or "").strip()
    return f"{normalized_decision}:{normalized_contract}" if normalized_contract else normalized_decision


def confidence_threshold_for_mode(mode: str) -> Optional[float]:
    normalized = str(mode or "").strip().lower()
    if normalized == "live":
        return 90.0
    if normalized == "canary":
        return 80.0
    if normalized == "preview":
        return 68.0
    if normalized == "shadow":
        return 0.0
    return None


def gate_set(row: Dict[str, object]) -> set[str]:
    return {
        item.strip()
        for item in str(row.get("blocking_gates") or "").split(",")
        if item.strip()
    }


def is_startup_pressure(row: Dict[str, object]) -> bool:
    blocking_reason = str(row.get("blocking_reason") or "")
    return (
        "runtime cycle not stable" in blocking_reason
        or "METAR pipeline is not fresh" in blocking_reason
    )


def preview_pressure_class(row: Dict[str, object]) -> str:
    verdict = str(row.get("preview_verdict") or "")
    if verdict == "allow_preview":
        return "allow_ready"
    if verdict == "needs_review":
        return "manual_review"
    if verdict != "block_preview":
        return "unknown"

    if is_startup_pressure(row):
        return "startup_transitional"

    gates = gate_set(row)
    market_window_band = str(row.get("market_window_band") or "")
    timing_status = str(row.get("timing_status") or "")
    confidence_margin = _safe_float(row.get("confidence_margin"))

    if "shadow_only_policy" in gates:
        return "shadow_only_policy"
    if "promotion_ceiling" in gates or "evidence_gate" in gates:
        return "promotion_or_evidence"
    if "regime_gate" in gates and market_window_band in {"closed", "tight"}:
        return "late_day_regime_lock"
    if "market_sanity_gate" in gates or "lead_lag_gate" in gates:
        return "market_structural"
    if "peak_timing_gate" in gates or timing_status in {"blind", "unstable"}:
        return "timing_structural"
    if confidence_margin is not None and confidence_margin < 0:
        return "threshold_pressure"
    return "other_block"


def preview_subset_candidate_reason(row: Dict[str, object]) -> str:
    if str(row.get("preview_verdict") or "") == "allow_preview":
        return "already passes preview gate"
    if str(row.get("preview_verdict") or "") != "block_preview":
        return ""
    gates = gate_set(row)
    market_window_band = str(row.get("market_window_band") or "")
    timing_status = str(row.get("timing_status") or "")
    confidence_margin = _safe_float(row.get("confidence_margin"))
    freshness_band = str(row.get("freshness_band") or "")
    nightly_zone = str(row.get("nightly_zone") or "")
    decision = str(row.get("decision") or "")

    if freshness_band != "fresh":
        return ""
    if nightly_zone not in {"green", "amber"}:
        return ""
    if decision == "NO_TRADE":
        return ""
    if market_window_band not in {"open", "tight"}:
        return ""
    if timing_status in {"blind", "unstable"}:
        return ""
    if confidence_margin is not None and confidence_margin < 0:
        return ""
    if gates.intersection({"shadow_only_policy", "promotion_ceiling", "evidence_gate", "market_sanity_gate", "peak_timing_gate"}):
        return ""
    if not gates.intersection({"lead_lag_gate", "regime_gate"}):
        return ""
    if "regime_gate" in gates and market_window_band == "tight":
        return "otherwise usable signal, but current window is already tightening into regime lock"
    if "regime_gate" in gates and market_window_band == "open":
        return "otherwise usable signal, but regime gate still blocks current window"
    if "lead_lag_gate" in gates:
        return "otherwise usable signal, but latest lead-lag evidence is not yet strong enough"
    return ""


def fallback_policy_reason(maturity_row: Dict[str, str]) -> Tuple[str, str, str, str]:
    decision = str(maturity_row.get("decision") or "").strip()
    stage = str(maturity_row.get("maturity_stage") or "").strip()
    readiness = str(maturity_row.get("trade_readiness") or "").strip()
    remaining = str(maturity_row.get("remaining_forward_days") or "").strip()
    base_status = str(maturity_row.get("base_status") or "").strip()
    base_reason = str(maturity_row.get("blocking_reason") or "").strip()

    if base_status == "BASE_CONFIG_ERROR" or readiness == "blocked":
        reason = "preview gate blocked: city base/config/data contract is not ready"
        if base_reason:
            reason = f"{reason}: {base_reason}"
        return (
            "block_preview",
            "blocked",
            "base_config_error",
            reason,
        )

    if readiness == "live_micro_allowed_by_current_guardrails":
        return (
            "needs_review",
            "preview_candidate",
            "policy_artifact_gap",
            "preview gate needs review: city is live-micro mature, but nightly policy rows are missing",
        )
    if decision == "PROMOTION_REVIEW":
        return (
            "needs_review",
            "preview_candidate",
            "promotion_review_required",
            "preview gate needs review: city passed forward floor, but promotion review has not been applied to policy rows",
        )
    if "closeout" in stage or decision == "BLOCK_CLOSEOUT_REVIEW":
        return (
            "block_preview",
            "blocked",
            "closeout_review_required",
            "preview gate blocked: settlement/source closeout review is still required for this city",
        )
    if remaining and remaining not in {"0", "0.0"}:
        return (
            "block_preview",
            "blocked",
            "forward_collection_required",
            f"preview gate blocked: city needs {remaining} more forward snapshot day(s)",
        )
    if decision.startswith("HOLD_WEAK_EDGE"):
        return (
            "block_preview",
            "blocked",
            "weak_edge_review_required",
            "preview gate blocked: forward floor is met but closed NO/avoid evidence is not yet strong enough",
        )
    if decision.startswith("HOLD_SUPPORT") or "support" in stage:
        return (
            "block_preview",
            "blocked",
            "support_only_policy",
            "preview gate blocked: city is support-only and not a trading base",
        )
    return (
        "block_preview",
        "blocked",
        "maturity_policy_block",
        "preview gate blocked: city has maturity coverage but is not approved for preview/live action",
    )


def maturity_fallback_row(
    *,
    icao: str,
    city: str,
    decision: str,
    decision_reason: str,
    edge_pct: Optional[float],
    contract_label: Optional[str],
    confidence: Optional[float],
    maturity_row: Dict[str, str],
    evaluated_at_utc: str,
) -> Dict[str, object]:
    preview_verdict, preview_status, blocking_gates, blocking_reason = fallback_policy_reason(maturity_row)
    threshold_mode = "preview" if preview_verdict == "needs_review" else "shadow"
    row = {
        "icao": icao,
        "city": city,
        "signal_time_utc": "",
        "signal_signature": signal_signature(decision, contract_label),
        "decision": decision,
        "decision_reason": decision_reason,
        "contract_label": contract_label or "",
        "edge_pct": edge_pct,
        "confidence": confidence,
        "signal_confidence": confidence,
        "gate_confidence": confidence,
        "confidence_threshold": confidence_threshold_for_mode(threshold_mode),
        "confidence_margin": "",
        "threshold_mode": threshold_mode,
        "preview_verdict": preview_verdict,
        "preview_status": preview_status,
        "requested_mode": threshold_mode,
        "allowed_mode": "shadow",
        "blocked": True,
        "nightly_zone": "amber" if preview_verdict == "needs_review" else "red",
        "action_candidate": maturity_row.get("decision") or maturity_row.get("maturity_stage") or "",
        "ops_tag": "promotion-review" if preview_verdict == "needs_review" else "maturity-block",
        "evidence_state": maturity_row.get("maturity_stage") or "",
        "latest_verification_quality": "",
        "freshness_band": "",
        "market_window_band": "",
        "timing_status": "",
        "peak_timing_error_h": "",
        "blocking_gates": blocking_gates,
        "blocking_reason": blocking_reason,
        "updated_at_utc": evaluated_at_utc,
    }
    if confidence is not None and row["confidence_threshold"] not in (None, ""):
        row["confidence_margin"] = round(confidence - float(row["confidence_threshold"]), 2)
    row["preview_pressure_class"] = preview_pressure_class(row)
    row["preview_subset_candidate"] = "false"
    row["preview_subset_reason"] = ""
    row["state_fingerprint"] = state_fingerprint(row)
    return row


def missing_policy_row(
    *,
    icao: str,
    city: str,
    decision: str,
    decision_reason: str,
    edge_pct: Optional[float],
    contract_label: Optional[str],
    confidence: Optional[float],
    evaluated_at_utc: str,
) -> Dict[str, object]:
    row = {
        "icao": icao,
        "city": city,
        "signal_time_utc": "",
        "signal_signature": signal_signature(decision, contract_label),
        "decision": decision,
        "decision_reason": decision_reason,
        "contract_label": contract_label or "",
        "edge_pct": edge_pct,
        "confidence": confidence,
        "signal_confidence": confidence,
        "gate_confidence": "",
        "confidence_threshold": "",
        "confidence_margin": "",
        "threshold_mode": "shadow",
        "preview_verdict": "block_preview",
        "preview_status": "blocked",
        "requested_mode": "shadow",
        "allowed_mode": "shadow",
        "blocked": True,
        "nightly_zone": "",
        "action_candidate": "",
        "ops_tag": "",
        "evidence_state": "",
        "latest_verification_quality": "",
        "freshness_band": "",
        "market_window_band": "",
        "timing_status": "",
        "peak_timing_error_h": "",
        "blocking_gates": "policy_missing",
        "blocking_reason": "preview gate blocked: nightly policy rows are missing for this city",
        "updated_at_utc": evaluated_at_utc,
    }
    row["state_fingerprint"] = state_fingerprint(row)
    return row
