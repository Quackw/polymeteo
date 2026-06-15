"""IO and reporting helpers for the upper-bucket NO early exit monitor.

These helpers are compatibility-preserving support code only. They do not
change monitoring logic, orders, live flags, or risk behavior.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def append_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> int:
    saved = [dict(row) for row in rows]
    if not saved:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in saved:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return len(saved)


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Upper-Bucket NO Early Exit Monitor",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **paper-only exit monitor**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Early orders: **{summary.get('early_orders')}**",
        f"- Closed / pending: **{summary.get('closed')} / {summary.get('pending')}**",
        f"- Wins / losses-or-flat: **{summary.get('wins')} / {summary.get('losses_or_flat')}**",
        f"- Closed win rate: **{summary.get('win_rate_closed')}**",
        f"- Paper PnL: **{summary.get('paper_pnl_usd')}**",
        f"- By exit status: `{summary.get('by_exit_status')}`",
        f"- By label: `{summary.get('by_label')}`",
        f"- Quote journal rows/appended: **{summary.get('quote_snapshot_rows')} / {summary.get('quote_snapshots_appended')}**",
        "",
        "| Status | Label | City | Bucket | Entry | Current | Target | Stop | PnL | Reason |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('exit_status')} | {row.get('thermal_core_label')} | {row.get('city')}/{row.get('icao')} | "
            f"{row.get('bucket_display') or row.get('bucket_c')} | {row.get('entry_price')} | "
            f"{row.get('current_no_price')} | {row.get('target_exit_price')} | {row.get('stop_price')} | "
            f"{row.get('paper_pnl_usd')} | {row.get('exit_reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(
    payload: Mapping[str, Any],
    *,
    output_json: Path,
    output_md: Path,
    output_csv: Path,
) -> None:
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") or [],
        [
            "exit_status",
            "strategy",
            "thermal_core_label",
            "icao",
            "city",
            "local_date",
            "bucket_c",
            "bucket_display",
            "market_unit",
            "entry_price",
            "current_no_price",
            "target_exit_price",
            "stop_price",
            "timeout_minutes",
            "paper_pnl_usd",
            "paper_return_pct",
            "exit_reason",
            "quote_found",
            "quote_match_source",
            "quote_snapshot_timestamp_utc",
            "quote_snapshot_age_min",
            "quote_sequence_count",
        ],
    )
