#!/usr/bin/env python3
"""Output helpers for thermal-core live corridor.

This module intentionally contains only JSON/Markdown output formatting. It
does not classify candidates or alter live-corridor permissions.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Live Corridor",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only corridor**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Live-corridor pass: **{summary.get('pass_live_corridor')}**",
        f"- Shadow-corridor pass: **{summary.get('pass_shadow_corridor')}**",
        f"- Touch-exit pass: **{summary.get('pass_touch_exit_corridor')}**",
        f"- Tradable now: **{summary.get('tradable_now')}**",
        f"- Missed repricing / too late: **{summary.get('missed_repricing_too_late')}**",
        f"- Near miss: **{summary.get('near_miss')}**",
        f"- Blocked: **{summary.get('blocked')}**",
        "",
        "| Decision | Permission | Score | Class | Side | City | Bucket | Price | Timing | Reason |",
        "|---|---|---:|---|---|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('thermal_core_corridor_decision')} | {row.get('thermal_core_corridor_permission')} | "
            f"{row.get('thermal_core_corridor_score')} | {row.get('thermal_core_label')} | {row.get('side')} | "
            f"{row.get('city')} / {row.get('icao')} | {row.get('bucket_c')} | "
            f"{row.get('thermal_core_corridor_price')} | {row.get('opportunity_timing')} | "
            f"{row.get('thermal_core_corridor_reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def write_outputs(payload: Mapping[str, Any], *, output_json: Path, output_md: Path) -> None:
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
