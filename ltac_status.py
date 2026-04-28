from typing import Dict, List, Optional, Tuple


def ltac_status_severity(status: str) -> str:
    if status == "success":
        return "info"
    if status in {"stale", "partial", "source_unavailable", "publish_blocked"}:
        return "warning"
    return "error"


def normalize_ltac_status(payload: Dict) -> Tuple[str, Optional[str], Dict[str, object]]:
    live_status = str(payload.get("live_data_status") or "")
    inference_status = str(payload.get("inference_status") or "")
    publish_status = str(payload.get("publish_status") or "")
    fetch_failure_kind = str(payload.get("fetch_failure_kind") or "")
    validation_reasons: List[str] = list(payload.get("validation_reasons") or [])
    failure_reason = payload.get("failure_reason")
    publish_block_reason = payload.get("publish_block_reason")

    context = {
        "live_data_status": live_status or None,
        "inference_status": inference_status or None,
        "publish_status": publish_status or None,
        "fetch_failure_kind": fetch_failure_kind or None,
        "validation_reasons": validation_reasons,
        "publish_block_reason": publish_block_reason,
    }

    if live_status == "dns_unavailable" or fetch_failure_kind == "dns_failure":
        return "dns_unavailable", str(failure_reason or publish_block_reason or "dns_unavailable"), context

    if publish_status == "blocked" and fetch_failure_kind == "source_failure":
        return "source_unavailable", str(publish_block_reason or "source_unavailable"), context

    if live_status == "stale_today_data":
        return "stale", str(failure_reason or publish_block_reason or "stale_today_data"), context

    validation_failure_reasons = [
        reason
        for reason in validation_reasons
        if reason.startswith("missing_required_")
        or reason.startswith("accidental_carryover")
        or reason.startswith("schema_validation")
    ]
    if validation_failure_reasons:
        return "validation_failed", "|".join(validation_failure_reasons), context

    if live_status == "partial_today_data":
        return "partial", str(failure_reason or publish_block_reason or "partial_today_data"), context

    if live_status == "no_live_data_today":
        if publish_status == "blocked":
            return "publish_blocked", str(publish_block_reason or "no_live_data_today"), context
        return "invalid/latest_missing", "no_live_data_today", context

    if inference_status == "model_unavailable":
        return "model_unavailable", str(failure_reason or publish_block_reason or "model_unavailable"), context

    if inference_status and inference_status not in {"success", ""}:
        return "inference_failed", str(failure_reason or publish_block_reason or inference_status), context

    if live_status == "fresh_today_data" and inference_status == "success":
        return "success", None, context

    if publish_status == "published" and live_status == "fresh_today_data" and inference_status in {"", "success"}:
        return "success", None, context

    if publish_status == "blocked":
        return "publish_blocked", str(publish_block_reason or failure_reason or "publish_blocked"), context

    return "invalid/latest_missing", str(failure_reason or publish_block_reason or "missing_or_inconsistent_ltac_status"), context
