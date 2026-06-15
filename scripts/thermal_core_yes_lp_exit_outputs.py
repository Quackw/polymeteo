"""Output helpers for the thermal-core YES-LP exit monitor."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Mapping, Sequence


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


def summarize_exit_monitor(
    rows: Sequence[Mapping[str, Any]],
    corridor_rows: Sequence[Mapping[str, Any]],
    *,
    snapshots_appended: int = 0,
    snapshot_rows: int = 0,
    topology_quote_rows: int = 0,
) -> dict[str, Any]:
    by_status: dict[str, int] = {}
    by_strategy: dict[str, int] = {}
    by_promotion_class: dict[str, int] = {}
    closed: list[Mapping[str, Any]] = []
    wins = 0
    losses_or_flat = 0
    paper_pnl = 0.0
    quote_snapshot_matches = 0
    current_corridor_matches = 0

    for row in rows:
        status = str(row.get("exit_status") or "unknown")
        by_status[status] = by_status.get(status, 0) + 1
        strategy = str(row.get("strategy") or "unknown")
        by_strategy[strategy] = by_strategy.get(strategy, 0) + 1
        promotion_class = str(row.get("promotion_class") or "unknown")
        by_promotion_class[promotion_class] = by_promotion_class.get(promotion_class, 0) + 1
        match_source = str(row.get("quote_match_source") or "")
        if match_source == "quote_snapshot_journal":
            quote_snapshot_matches += 1
        elif match_source == "current_corridor":
            current_corridor_matches += 1
        if row.get("is_closed"):
            closed.append(row)
            pnl = row.get("paper_pnl_usd")
            pnl_value = float(pnl) if pnl not in (None, "") else 0.0
            paper_pnl += pnl_value
            if pnl_value > 0:
                wins += 1
            else:
                losses_or_flat += 1

    corridor_yes_quote_rows = sum(1 for row in corridor_rows if str(row.get("side") or "").strip().upper() == "YES")
    return {
        "plans": len(rows),
        "closed": len(closed),
        "pending": len(rows) - len(closed),
        "wins": wins,
        "losses_or_flat": losses_or_flat,
        "win_rate_closed": round(wins / len(closed), 4) if closed else None,
        "paper_pnl_usd": round(paper_pnl, 4),
        "by_exit_status": by_status,
        "by_strategy": by_strategy,
        "by_promotion_class": by_promotion_class,
        "corridor_yes_quote_rows": corridor_yes_quote_rows,
        "quote_snapshot_rows": snapshot_rows,
        "quote_snapshots_appended": snapshots_appended,
        "topology_quote_rows": topology_quote_rows,
        "quote_snapshot_matches": quote_snapshot_matches,
        "current_corridor_matches": current_corridor_matches,
        "missing_quote_rows": by_status.get("pending_quote_missing", 0) + by_status.get("pending_timeout_quote_missing", 0),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core YES-LP Exit Monitor",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **paper-only exit monitor**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Plans: **{summary.get('plans')}**",
        f"- Closed / pending: **{summary.get('closed')} / {summary.get('pending')}**",
        f"- Wins / losses-or-flat: **{summary.get('wins')} / {summary.get('losses_or_flat')}**",
        f"- Closed win rate: **{summary.get('win_rate_closed')}**",
        f"- Paper PnL: **{summary.get('paper_pnl_usd')}**",
        f"- By exit status: `{summary.get('by_exit_status')}`",
        f"- By promotion class: `{summary.get('by_promotion_class')}`",
        f"- Quote matches: current={summary.get('current_corridor_matches')} snapshot={summary.get('quote_snapshot_matches')} missing={summary.get('missing_quote_rows')}",
        f"- Quote journal rows/appended: **{summary.get('quote_snapshot_rows')} / {summary.get('quote_snapshots_appended')}**",
        "",
        "| Status | Strategy | City | Bucket | Entry | Current | Quote | Target | Stop | PnL | Reason |",
        "|---|---|---|---:|---:|---:|---|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('exit_status')} | {row.get('strategy')} | {row.get('city')} / {row.get('icao')} | "
            f"{row.get('bucket_c')} {row.get('market_unit') or ''} | {row.get('entry_price')} | "
            f"{row.get('current_yes_price')} | {row.get('quote_match_source') or ''} | {row.get('target_exit_price')} | {row.get('stop_price')} | "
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
            "promotion_class",
            "entry_policy",
            "evidence_lane",
            "thermal_core_label",
            "icao",
            "city",
            "local_date",
            "bucket_c",
            "market_unit",
            "entry_price",
            "current_yes_price",
            "target_exit_price",
            "stop_price",
            "max_hold_minutes",
            "paper_pnl_usd",
            "paper_return_pct",
            "exit_reason",
            "quote_found",
            "quote_match_source",
            "quote_snapshot_timestamp_utc",
            "quote_snapshot_age_min",
            "quote_sequence_points",
            "exit_evaluation_mode",
            "yes_token_id",
        ],
    )
