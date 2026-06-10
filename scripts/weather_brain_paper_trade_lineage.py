"""Lineage integrity helpers for weather brain paper simulator.

Diagnostic-only helpers. They count missing join keys and stale rows, but do
not assign paper permissions, alter gates, send Telegram messages, or touch
live/risk/order state.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Any, Mapping

from scripts.weather_brain_paper_trade_io import parse_date


REQUIRED_LINEAGE_FIELDS = [
    "icao",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "paper_case_history_key",
    "preflip_bucket_used_source",
    "preflip_bucket_link_status",
    "candidate_bucket_source",
    "truth_source",
]


def lineage_value(row: Mapping[str, Any], field: str) -> Any:
    if field == "candidate_bucket_source":
        return row.get("candidate_bucket_source") or row.get("preflip_bucket_used_source")
    return row.get(field)


def strategy_bucket_missing_class(row: Mapping[str, Any]) -> str | None:
    if row.get("strategy_bucket") not in (None, "", [], {}):
        return None
    side = str(row.get("side") or "").strip().upper()
    if side in {"WAIT", "DO_NOT_TOUCH", "OBSERVE", "WATCH"}:
        return "strategy_bucket_missing_non_trade_diagnostic"
    if side in {"YES", "NO"}:
        return "strategy_bucket_missing_trade_gap"
    return "strategy_bucket_missing_unknown_side"


def lineage_summary(rows_to_score: list[Mapping[str, Any]], *, run_today: date) -> dict[str, Any]:
    missing_by_field: Counter[str] = Counter()
    missing_strategy_bucket_by_class: Counter[str] = Counter()
    unjoinable = 0
    stale_local_date = 0
    for row in rows_to_score:
        missing_fields = []
        bucket_missing_class = strategy_bucket_missing_class(row)
        if bucket_missing_class:
            missing_strategy_bucket_by_class[bucket_missing_class] += 1
        for field in REQUIRED_LINEAGE_FIELDS:
            value = lineage_value(row, field)
            if value in (None, "", [], {}):
                missing_by_field[field] += 1
                missing_fields.append(field)
        critical_missing = set(missing_fields) & {"icao", "local_date", "strategy", "side"}
        if "strategy_bucket" in missing_fields and bucket_missing_class != "strategy_bucket_missing_non_trade_diagnostic":
            critical_missing.add("strategy_bucket")
        if critical_missing:
            unjoinable += 1
        local_date = parse_date(row.get("local_date"))
        if local_date is not None and local_date < run_today:
            stale_local_date += 1
    return {
        "lineage_missing_by_field": dict(missing_by_field),
        "missing_strategy_bucket_by_class": dict(missing_strategy_bucket_by_class),
        "joinable_rows": max(0, len(rows_to_score) - unjoinable),
        "unjoinable_rows": unjoinable,
        "stale_local_date_rows": stale_local_date,
    }
