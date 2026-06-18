#!/usr/bin/env python3
"""Small helper layer for the strict paper signal board.

Read-only helpers only. This module does not send Telegram messages, place
orders, change live flags, or change risk limits.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Mapping

from scripts.weather_brain_go_no_go_helpers import current_money_lane_watchlist
from scripts.weather_brain_strict_signal_io import rows
from scripts.weather_brain_strict_timing_diagnostics import (
    timing_allowed_core_repair_detail as strict_timing_allowed_core_repair_detail,
    timing_allowed_failure_detail as strict_timing_allowed_failure_detail,
    timing_allowed_non_candidate_details as strict_timing_allowed_non_candidate_details,
)

MONEY_LANE_STRATEGIES = {"confirmed_bucket_lag", "pre_peak_stall_upper_NO"}
ALLOWED_GATES = {"weather_brain_primary_aligned", "profile_supports_upper_no_caution"}
CURRENT_STRICT_READY_BRAIN_VERDICTS = {
    "brain_bucket_hold_market_catchup",
    "brain_weather_watch",
    "brain_pre_peak_runner_watch",
}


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
