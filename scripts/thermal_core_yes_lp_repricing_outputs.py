#!/usr/bin/env python3
"""Output helpers for the thermal-core YES LP repricing simulator."""

from __future__ import annotations

from typing import Any, Mapping


CSV_FIELDS = [
    "permission",
    "strategy",
    "promotion_class",
    "entry_policy",
    "evidence_lane",
    "cross_lane_duplicate",
    "confirmed_lag_base_duplicate",
    "confirmed_lag_city_tier",
    "confirmed_lag_v2_paper_allowed",
    "station_settlement_status",
    "re_admission_requirement",
    "subtype_verdict",
    "icao",
    "city",
    "local_date",
    "bucket_c",
    "market_unit",
    "entry_price",
    "target_exit_price",
    "stop_price",
    "max_hold_minutes",
    "target_gain_pct",
    "reason",
    "corridor_decision",
    "opportunity_timing",
]


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core YES LP Repricing Simulator",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **paper-only YES LP/repricing simulator**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- YES LP rows: **{summary.get('yes_lp_rows')}**",
        f"- New paper plans: **{summary.get('new_paper_plans')}**",
        f"- Cross-lane duplicates: **{summary.get('cross_lane_duplicates')}**",
        f"- Confirmed-lag base duplicates: **{summary.get('confirmed_lag_base_duplicates')}**",
        f"- Confirmed-lag station/settlement gated: **{summary.get('confirmed_lag_station_settlement_gated_rows')}**",
        f"- Frozen subtype rows: **{summary.get('frozen_subtype_rows')}**",
        f"- By strategy: `{summary.get('by_strategy')}`",
        f"- By permission: `{summary.get('by_permission')}`",
        "",
        "| Permission | Strategy | City | Bucket | Entry | Target | Stop | Hold | Reason |",
        "|---|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('permission')} | {row.get('strategy')} | {row.get('city')} / {row.get('icao')} | "
            f"{row.get('bucket_c')} {row.get('market_unit') or ''} | {row.get('entry_price')} | "
            f"{row.get('target_exit_price')} | {row.get('stop_price')} | {row.get('max_hold_minutes')} | "
            f"{row.get('reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"
