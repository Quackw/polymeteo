"""Pure helper layer for strict paper signal candidate shaping.

These helpers only classify already-built diagnostic rows. They do not fetch
data, write outputs, send Telegram, change live flags, adjust risk, or place
orders.
"""

from __future__ import annotations

from typing import Any, Mapping

from scripts.weather_brain_strict_timing_diagnostics import bucket_delta as strict_bucket_delta


TIMING_MASKING_TELEGRAM_BLOCKERS = {
    "not_active_pre_flip_shape",
    "signal_state_not_active",
    "not_in_entry_window",
}


def effective_flow_blocker_subclass(row: Mapping[str, Any]) -> str | None:
    effective = str(row.get("effective_flow_blocker_class") or "")
    raw_subclass = str(row.get("diagnostic_blocker_subclass") or "").strip()
    city_timing_status = str(row.get("city_timing_status") or "").strip()
    paper_timing = str(row.get("paper_timing_label") or "").strip()
    if effective == "passed":
        return "passed"
    if effective == "historical_local_date":
        return "historical_local_date_mismatch"
    if effective == "timing":
        if row.get("city_timing_tg_allowed") is False and city_timing_status:
            return f"city_timing:{city_timing_status}"
        if raw_subclass.startswith("timing_"):
            return raw_subclass
        if paper_timing:
            return f"paper_timing:{paper_timing}"
        return "timing_unclassified"
    if raw_subclass:
        return raw_subclass
    return None


def effective_next_action(row: Mapping[str, Any]) -> str | None:
    effective = str(row.get("effective_flow_blocker_class") or "")
    city_timing_action = str(row.get("city_timing_recommended_action") or "").strip()
    timing_repair = str(row.get("timing_allowed_next_repair") or "").strip()
    core_repair = str(row.get("timing_allowed_core_repair_next_action") or "").strip()
    promotion = str(row.get("promotion_next_action") or "").strip()
    telegram = str(row.get("telegram_primary_next_action") or "").strip()
    if row.get("strict_paper_signal_candidate"):
        return "none"
    if effective == "passed":
        return timing_repair or core_repair or promotion or telegram or None
    if effective == "timing":
        return city_timing_action or timing_repair or core_repair or telegram or None
    if effective == "historical_local_date":
        return telegram or "separate historical row from current live repair flow"
    return core_repair or timing_repair or promotion or telegram or None


def timing_masked_post_window_blockers(row: Mapping[str, Any]) -> list[str]:
    effective = str(row.get("effective_flow_blocker_class") or "")
    if effective != "timing" or row.get("city_timing_tg_allowed") is True:
        return []
    blockers = [
        str(item).strip()
        for item in (row.get("telegram_blockers") or [])
        if str(item).strip()
    ]
    return [
        blocker
        for blocker in blockers
        if blocker not in TIMING_MASKING_TELEGRAM_BLOCKERS
    ]


def bucket_delta(left: Any, right: Any) -> int | None:
    return strict_bucket_delta(left, right)
