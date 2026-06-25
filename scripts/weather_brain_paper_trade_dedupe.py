#!/usr/bin/env python3
"""Paper-case dedupe helpers for the weather brain paper simulator."""

from __future__ import annotations

from typing import Any, Mapping

from scripts.weather_brain_paper_trade_history import paper_case_key, paper_case_key_text
from scripts.weather_brain_paper_trade_io import safe_float


STRICT_SUPPORTED_PERMISSION = "paper_sim_weather_supported"
SOFT_SUPPORTED_PERMISSION = "paper_sim_weather_supported_soft"
TRIAL_SUPPORTED_PERMISSION = "paper_trial_weather_supported"
OBSERVATION_PERMISSION = "paper_observation_candidate"

PERMISSION_RANK = {
    "paper_blocked_missing_local_date": 0,
    "paper_review_only_city_quarantine": 1,
    "paper_blocked_by_signal_state": 2,
    "paper_blocked_waiting_near_peak": 2,
    "paper_blocked_after_fact_market_moved": 2,
    "paper_blocked_by_weather_brain": 3,
    "paper_shadow_only_strategy_policy": 4,
    "paper_watch_only_brain_uncertain": 5,
    OBSERVATION_PERMISSION: 6,
    TRIAL_SUPPORTED_PERMISSION: 7,
    SOFT_SUPPORTED_PERMISSION: 7,
    STRICT_SUPPORTED_PERMISSION: 8,
}

SOURCE_BOARD_RANK = {
    "strategy_decision_board": 5,
    "strategy_focus_execution_board": 4,
    "weather_brain_strategy_alignment_board": 3,
    "polymeteo_2_0_daily_shortlist": 2,
}


def _source_board_rank(row: Mapping[str, Any]) -> int:
    return SOURCE_BOARD_RANK.get(str(row.get("source_board") or ""), 0)


def paper_case_rank(row: Mapping[str, Any]) -> tuple[int, int, float, str]:
    permission = str(row.get("paper_permission") or "")
    outcome = str(row.get("paper_outcome") or "")
    closed = 1 if outcome in {"paper_win", "paper_loss", "paper_blocked_replay_would_win", "paper_blocked_replay_would_lose"} else 0
    pnl = safe_float(row.get("paper_pnl_usd"), -999.0)
    return (
        PERMISSION_RANK.get(permission, 3),
        closed,
        pnl if pnl is not None else -999.0,
        _source_board_rank(row),
        str(row.get("source_board") or ""),
    )


def conservative_permission_seen(items: list[Mapping[str, Any]]) -> str | None:
    permissions = [str(item.get("paper_permission") or "") for item in items if str(item.get("paper_permission") or "")]
    if not permissions:
        return None
    return min(permissions, key=lambda permission: PERMISSION_RANK.get(permission, 3))


def dedupe_paper_cases(rows_to_score: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, str, str, int | None], list[Mapping[str, Any]]] = {}
    order: list[tuple[str, str, str, str, int | None]] = []
    for row in rows_to_score:
        key = paper_case_key(row)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(row)

    deduped: list[dict[str, Any]] = []
    for key in order:
        items = groups[key]
        representative = max(items, key=paper_case_rank)
        merged = dict(representative)
        history_key = paper_case_key_text(merged)
        merged["paper_case_duplicate_count"] = len(items)
        merged["paper_case_history_key"] = history_key
        merged["paper_case_source_boards"] = sorted({str(item.get("source_board") or "") for item in items if item.get("source_board")})
        merged["paper_case_permissions_seen"] = sorted({str(item.get("paper_permission") or "") for item in items if item.get("paper_permission")})
        merged["paper_case_outcomes_seen"] = sorted({str(item.get("paper_outcome") or "") for item in items if item.get("paper_outcome")})
        merged["most_conservative_permission_seen"] = conservative_permission_seen(items)
        merged["paper_case_canonical_selection"] = "highest_evidence_permission"
        deduped.append(merged)
    return deduped
