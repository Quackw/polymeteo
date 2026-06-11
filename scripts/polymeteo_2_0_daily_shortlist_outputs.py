"""Output helpers for ``polymeteo_2_0_daily_shortlist``.

These helpers only format and write the shortlist payload. They do not rank
rows, change operator actions, or touch live/order state.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from scripts.polymeteo_2_0_no_strategy_replay import safe_float


def pct(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "n/a"
    if abs(parsed) <= 1.0:
        parsed *= 100.0
    return f"{parsed:.0f}%"


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# Polymeteo 2.0 Daily Shortlist",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. This is a daily operator shortlist, not execution.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By side: `{summary.get('by_side')}`",
        f"- Thermal core labels: `{summary.get('thermal_core_labels')}`",
        "",
        "## Shortlist",
        "",
        "| Side | City | Bucket | Action | Conf | Rule | Thermal | YES | NO | Edge | Entry | Why |",
        "|---|---|---:|---|---|---|---|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        bucket = "" if row.get("bucket_c") is None else row.get("bucket_c")
        lines.append(
            f"| {row.get('side')} | {row.get('city')} / {row.get('icao')} | {bucket} | "
            f"{row.get('operator_action')} | {row.get('confidence')} | {row.get('rule_match')} | "
            f"{row.get('thermal_core_label') or ''} | "
            f"{pct(row.get('yes_probability'))} | {pct(row.get('no_price'))} | {row.get('edge_pct')} | "
            f"`{row.get('entry_command') or ''}` | "
            f"{row.get('reason')} |"
        )
    lines.extend(
        [
            "",
            "## Reading",
            "",
            "- `NO`: first manual inspection queue; still needs live market/weather check.",
            "- `YES`: only watch-list unless future reports prove a strong YES branch.",
            "- `WAIT`: monitor, do not force a trade.",
            "- `DO_NOT_TOUCH`: training/noise, skip unless the setup materially changes.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def write_outputs(payload: Mapping[str, Any], *, output_json: Path, output_md: Path) -> None:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
