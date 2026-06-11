#!/usr/bin/env python3
"""Output helpers for the weather-brain pre-flip Telegram watcher."""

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
        "# Weather Brain Pre-Flip Telegram Watcher",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only Telegram watcher**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Cards seen: **{summary.get('cards_seen')}**",
        f"- Candidates: **{summary.get('alert_candidates')}**",
        f"- Selected/sent/failed: **{summary.get('alerts_selected')} / {summary.get('alerts_sent')} / {summary.get('alerts_failed')}**",
        f"- Alerts enabled: **{summary.get('alerts_enabled')}**",
        "",
        "| Notify | Status | ICAO | Primary | Next | Score |",
        "|---|---|---:|---:|---:|---:|",
    ]
    rows_out = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    if not rows_out:
        lines.append("| - | - | - | - | - | - |")
    for row in rows_out:
        note = row.get("telegram_notification") if isinstance(row.get("telegram_notification"), Mapping) else {}
        lines.append(
            f"| {note.get('status')} | {row.get('alert_status')} | `{row.get('icao')}` | "
            f"{row.get('primary_bucket')} | {row.get('candidate_next_bucket')} | {row.get('alert_score')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(payload: Mapping[str, Any], *, output_json: Path, output_md: Path) -> None:
    write_json(output_json, payload)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
