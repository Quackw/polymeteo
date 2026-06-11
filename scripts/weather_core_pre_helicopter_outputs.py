#!/usr/bin/env python3
"""Output helpers for the weather-core pre-helicopter detector."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Mapping, Sequence


PRE_HELICOPTER_CSV_FIELDS = [
    "verdict",
    "priority",
    "icao",
    "city",
    "local_date",
    "strategy",
    "side",
    "bucket_c",
    "source_grade",
    "current_price",
    "recent_move",
    "score",
    "promotion_verdict",
    "weather_core_source",
    "source_report",
    "evidence_entry_price",
    "evidence_max_future_price",
    "evidence_move_from_entry_to_max",
    "evidence_outcome",
    "blockers",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Core Pre-Helicopter Detector",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only pre-signal detector**. No orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Candidates scanned: **{s.get('candidates_scanned')}**",
        f"- Rehearsal candidates: **{s.get('pre_helicopter_rehearsal_candidates')}**",
        f"- Watch: **{s.get('pre_helicopter_watch')}**",
        f"- Blocked: **{s.get('blocked_pre_helicopter')}**",
        f"- By strategy: `{s.get('by_strategy')}`",
        "",
        "| Verdict | Priority | City | Strategy | Bucket | Grade | Price | Move | Score | Blockers |",
        "|---|---|---|---|---:|---|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('verdict')} | {row.get('priority')} | {row.get('city') or row.get('icao')} | "
            f"{row.get('strategy')} {row.get('side')} | {row.get('bucket_c')} | {row.get('source_grade')} | "
            f"{row.get('current_price')} | {row.get('recent_move')} | {row.get('score')} | "
            f"`{row.get('blockers')}` |"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(
    payload: Mapping[str, Any],
    *,
    output_json: Path,
    output_md: Path,
    output_csv: Path,
    csv_fields: Sequence[str] = PRE_HELICOPTER_CSV_FIELDS,
) -> None:
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") if isinstance(payload.get("rows"), list) else [],
        csv_fields,
    )
