"""Preview fallback policy helpers for source response integrity audit.

Pure helper extracted from the runner-facing source response audit. It maps an
already-loaded city maturity row into preview-gate fallback diagnostics only;
it does not read/write files, change source policy, or touch TG/live behavior.
"""

from __future__ import annotations

from typing import Any, Mapping


def preview_fallback_from_maturity(maturity_row: Mapping[str, Any]) -> dict[str, str] | None:
    if not maturity_row:
        return None
    decision = str(maturity_row.get("decision") or "").strip()
    stage = str(maturity_row.get("maturity_stage") or "").strip()
    readiness = str(maturity_row.get("trade_readiness") or "").strip()
    remaining = str(maturity_row.get("remaining_forward_days") or "").strip()
    base_status = str(maturity_row.get("base_status") or "").strip()
    base_reason = str(maturity_row.get("blocking_reason") or "").strip()
    base_reason_lower = base_reason.lower()

    if base_status == "BASE_CONFIG_ERROR" or readiness == "blocked":
        reason = "preview gate blocked: city base/config/data contract is not ready"
        if base_reason:
            reason = f"{reason}: {base_reason}"
        return {"blocking_gates": "base_config_error", "blocking_reason": reason}
    if readiness == "live_micro_allowed_by_current_guardrails":
        return {
            "preview_verdict": "needs_review",
            "blocking_gates": "policy_artifact_gap",
            "blocking_reason": "preview gate needs review: city is live-micro mature, but nightly policy rows are missing",
        }
    if decision == "PROMOTION_REVIEW":
        return {
            "preview_verdict": "needs_review",
            "blocking_gates": "promotion_review_required",
            "blocking_reason": "preview gate needs review: city passed forward floor, but promotion review has not been applied to policy rows",
        }
    if remaining in {"0", "0.0"} and (
        "promotion review" in base_reason_lower
        or "promotion-review" in base_reason_lower
        or "нужен promotion review" in base_reason_lower
        or "forward-пол набран" in base_reason_lower
    ):
        return {
            "preview_verdict": "needs_review",
            "blocking_gates": "promotion_review_required",
            "blocking_reason": "preview gate needs review: forward collection floor is met, but promotion review has not been applied",
        }
    if "closeout" in stage or decision == "BLOCK_CLOSEOUT_REVIEW":
        return {
            "blocking_gates": "closeout_review_required",
            "blocking_reason": "preview gate blocked: settlement/source closeout review is still required for this city",
        }
    if remaining and remaining not in {"0", "0.0"}:
        return {
            "blocking_gates": "forward_collection_required",
            "blocking_reason": f"preview gate blocked: city needs {remaining} more forward snapshot day(s)",
        }
    if decision.startswith("HOLD_WEAK_EDGE"):
        return {
            "blocking_gates": "weak_edge_review_required",
            "blocking_reason": "preview gate blocked: forward floor is met but closed NO/avoid evidence is not yet strong enough",
        }
    if decision.startswith("HOLD_SUPPORT") or "support" in stage:
        return {
            "blocking_gates": "support_only_policy",
            "blocking_reason": "preview gate blocked: city is support-only and not a trading base",
        }
    return {
        "blocking_gates": "maturity_policy_block",
        "blocking_reason": "preview gate blocked: city has maturity coverage but is not approved for preview/live action",
    }
