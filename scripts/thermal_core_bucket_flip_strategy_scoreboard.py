#!/usr/bin/env python3
"""Read-only scoreboard for thermal-core bucket-flip paper strategy.

Builds the operator view that decides what remains paper-active, what is
quarantined, and how old legacy upper-NO rows would classify under the split.
No orders, no live flags, no mutation of historical plan JSONL.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.thermal_core_bucket_flip_reporting import city_key, region_for_icao  # noqa: E402
from scripts.thermal_core_bucket_flip_strategy_simulator import (  # noqa: E402
    MIN_UPPER_NO_SPLIT_ENTRY_PRICE,
    UPPER_NO_COMPRESSION_MAX_ENTRY_PRICE,
    UPPER_NO_REVERSAL_MAX_ENTRY_PRICE,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EXIT_MONITOR_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_exit_monitor.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_strategy_scoreboard.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_bucket_flip_strategy_scoreboard.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_bucket_flip_strategy_scoreboard.csv"

MIN_QUARANTINE_CLOSED = 20
MIN_QUARANTINE_WIN_RATE = 0.20
CITY_STRATEGY_QUARANTINE_PNL = -3.0


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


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


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def exit_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, Mapping)]
    return []


def plan_strategy(row: Mapping[str, Any]) -> str:
    return str(row.get("strategy") or "unknown")


def strategy_family(row: Mapping[str, Any]) -> str:
    return str(row.get("strategy_family") or row.get("strategy") or "unknown")


def city_strategy_key(row: Mapping[str, Any]) -> str:
    return f"{city_key(row)}|{plan_strategy(row)}"


def status_counts(rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    return dict(Counter(str(row.get("exit_status") or "unknown") for row in rows))


def summarize_group(name: str, rows: Sequence[Mapping[str, Any]], *, group_type: str) -> Dict[str, Any]:
    closed = [row for row in rows if row.get("is_closed")]
    wins = [row for row in closed if (safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0) > 0]
    losses = len(closed) - len(wins)
    pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4)
    entries = [safe_float(row.get("entry_price")) for row in closed]
    exits = [safe_float(row.get("exit_price")) for row in closed]
    entries = [value for value in entries if value is not None]
    exits = [value for value in exits if value is not None]
    win_rate = round(len(wins) / len(closed), 4) if closed else None
    return {
        "group_type": group_type,
        "name": name,
        "plans": len(rows),
        "closed": len(closed),
        "pending": len(rows) - len(closed),
        "wins": len(wins),
        "losses_or_flat": losses,
        "win_rate_closed": win_rate,
        "paper_pnl_usd": pnl,
        "avg_entry_price": round(sum(entries) / len(entries), 4) if entries else None,
        "avg_exit_price": round(sum(exits) / len(exits), 4) if exits else None,
        "exit_status_counts": status_counts(rows),
        "target_hits": sum(1 for row in rows if row.get("exit_status") == "target_hit"),
        "stop_hits": sum(1 for row in rows if row.get("exit_status") == "stop_hit"),
        "timeouts": sum(1 for row in rows if row.get("exit_status") == "timeout"),
    }


def grouped(rows: Sequence[Mapping[str, Any]], key_fn) -> dict[str, list[Mapping[str, Any]]]:
    output: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        output.setdefault(str(key_fn(row) or "unknown"), []).append(row)
    return output


def summarize_groups(rows: Sequence[Mapping[str, Any]], key_fn, group_type: str) -> list[Dict[str, Any]]:
    return [
        summarize_group(name, values, group_type=group_type)
        for name, values in sorted(grouped(rows, key_fn).items())
    ]


def quarantine_rows(strategy_rows: Sequence[Mapping[str, Any]], city_strategy_rows: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    output: list[Dict[str, Any]] = []
    for row in strategy_rows:
        win_rate = safe_float(row.get("win_rate_closed"))
        if (
            int(row.get("closed") or 0) >= MIN_QUARANTINE_CLOSED
            and win_rate is not None
            and win_rate < MIN_QUARANTINE_WIN_RATE
            and (safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0) < 0
        ):
            output.append(
                {
                    "scope": "strategy",
                    "key": row.get("name"),
                    "status": "paper_only_quarantine",
                    "reason": f"win_rate<{MIN_QUARANTINE_WIN_RATE:.2f} and pnl<0 over >= {MIN_QUARANTINE_CLOSED} closed plans",
                    "closed": row.get("closed"),
                    "win_rate_closed": row.get("win_rate_closed"),
                    "paper_pnl_usd": row.get("paper_pnl_usd"),
                }
            )
    for row in city_strategy_rows:
        pnl = safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0
        if pnl < CITY_STRATEGY_QUARANTINE_PNL:
            output.append(
                {
                    "scope": "city_strategy",
                    "key": row.get("name"),
                    "status": "paper_only_quarantine",
                    "reason": f"city_strategy_pnl<{CITY_STRATEGY_QUARANTINE_PNL:.1f}",
                    "closed": row.get("closed"),
                    "win_rate_closed": row.get("win_rate_closed"),
                    "paper_pnl_usd": row.get("paper_pnl_usd"),
                }
            )
    return output


def legacy_upper_no_reclass(row: Mapping[str, Any]) -> str:
    entry = safe_float(row.get("entry_price"))
    if entry is None:
        return "legacy_upper_NO_missing_entry_missed"
    if entry < MIN_UPPER_NO_SPLIT_ENTRY_PRICE:
        return "legacy_upper_NO_split_missed"
    if entry <= UPPER_NO_COMPRESSION_MAX_ENTRY_PRICE:
        return "bucket_flip_upper_NO_compression"
    if entry <= UPPER_NO_REVERSAL_MAX_ENTRY_PRICE:
        return "bucket_flip_upper_NO_reversal"
    return "legacy_upper_NO_split_missed"


def legacy_backfill_rows(rows: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    output: list[Dict[str, Any]] = []
    for row in rows:
        if plan_strategy(row) != "bucket_flip_upper_NO":
            continue
        reclass = legacy_upper_no_reclass(row)
        kept = reclass.startswith("bucket_flip_upper_NO_")
        output.append(
            {
                **dict(row),
                "legacy_strategy": "bucket_flip_upper_NO",
                "reclassified_strategy": reclass,
                "would_keep_after_split": kept,
                "paper_pnl_after_split_usd": safe_float(row.get("paper_pnl_usd"), 0.0) if kept else 0.0,
            }
        )
    return output


def legacy_backfill_summary(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    by_reclass = summarize_groups(rows, lambda row: row.get("reclassified_strategy"), "legacy_reclass")
    kept = [row for row in rows if row.get("would_keep_after_split")]
    missed = [row for row in rows if not row.get("would_keep_after_split")]
    return {
        "legacy_upper_no_rows": len(rows),
        "would_keep": len(kept),
        "would_miss": len(missed),
        "paper_pnl_after_split_usd": round(sum(safe_float(row.get("paper_pnl_after_split_usd"), 0.0) or 0.0 for row in rows), 4),
        "by_reclassified_strategy": by_reclass,
    }


def build_payload(*, exit_monitor_json: Path = EXIT_MONITOR_JSON, generated_at_utc: Optional[str] = None) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    source = read_json(exit_monitor_json, {})
    rows = exit_rows(source if isinstance(source, Mapping) else {})
    strategy_rows = summarize_groups(rows, plan_strategy, "strategy")
    family_rows = summarize_groups(rows, strategy_family, "strategy_family")
    region_rows = summarize_groups(rows, lambda row: row.get("region") or region_for_icao(row.get("icao")), "region")
    city_rows = summarize_groups(rows, city_key, "city")
    city_strategy_rows = summarize_groups(rows, city_strategy_key, "city_strategy")
    legacy_rows = legacy_backfill_rows(rows)
    quarantines = quarantine_rows(strategy_rows, city_strategy_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_bucket_flip_strategy_scoreboard",
        "read_only": True,
        "source_paths": {"thermal_core_bucket_flip_exit_monitor": str(exit_monitor_json)},
        "summary": {
            "plans": len(rows),
            "closed": sum(1 for row in rows if row.get("is_closed")),
            "paper_pnl_usd": round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in rows if row.get("is_closed")), 4),
            "quarantine_count": len(quarantines),
        },
        "strategy_rows": strategy_rows,
        "family_rows": family_rows,
        "region_rows": region_rows,
        "city_rows": city_rows,
        "city_strategy_rows": city_strategy_rows,
        "quarantine_rows": quarantines,
        "legacy_upper_no_backfill": legacy_backfill_summary(legacy_rows),
    }


def render_table(rows: Sequence[Mapping[str, Any]], *, title: str, name_col: str = "Name") -> list[str]:
    lines = [
        f"## {title}",
        "",
        f"| {name_col} | Plans | Closed | W/L | Win rate | PnL | Avg entry | Avg exit | Target | Stop | Timeout |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        win_rate = row.get("win_rate_closed")
        lines.append(
            f"| {row.get('name')} | {row.get('plans')} | {row.get('closed')} | "
            f"{row.get('wins')}/{row.get('losses_or_flat')} | "
            f"{'n/a' if win_rate is None else round(float(win_rate) * 100, 1)}% | "
            f"{row.get('paper_pnl_usd')} | {row.get('avg_entry_price')} | {row.get('avg_exit_price')} | "
            f"{row.get('target_hits')} | {row.get('stop_hits')} | {row.get('timeouts')} |"
        )
    return lines


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    legacy = payload.get("legacy_upper_no_backfill") if isinstance(payload.get("legacy_upper_no_backfill"), Mapping) else {}
    lines = [
        "# Thermal Core Bucket Flip Strategy Scoreboard",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only paper scoreboard**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Plans: **{summary.get('plans')}**",
        f"- Closed: **{summary.get('closed')}**",
        f"- Paper PnL: **{summary.get('paper_pnl_usd')}**",
        f"- Quarantine rows: **{summary.get('quarantine_count')}**",
        "",
    ]
    lines.extend(render_table(payload.get("family_rows") or [], title="Family Scoreboard", name_col="Family"))
    lines.extend([""])
    lines.extend(render_table(payload.get("strategy_rows") or [], title="Strategy Scoreboard", name_col="Strategy"))
    lines.extend([""])
    lines.extend(render_table(payload.get("region_rows") or [], title="Region Scoreboard", name_col="Region"))
    lines.extend([""])
    lines.extend(render_table(payload.get("city_strategy_rows") or [], title="City Strategy Scoreboard", name_col="City / Strategy"))
    lines.extend(
        [
            "",
            "## Quarantine",
            "",
            "| Scope | Key | Status | Reason | Closed | Win rate | PnL |",
            "|---|---|---|---|---:|---:|---:|",
        ]
    )
    for row in payload.get("quarantine_rows") or []:
        win_rate = row.get("win_rate_closed")
        lines.append(
            f"| {row.get('scope')} | {row.get('key')} | {row.get('status')} | {row.get('reason')} | "
            f"{row.get('closed')} | {'n/a' if win_rate is None else round(float(win_rate) * 100, 1)}% | {row.get('paper_pnl_usd')} |"
        )
    lines.extend(
        [
            "",
            "## Legacy Upper NO Backfill",
            "",
            f"- Legacy rows: **{legacy.get('legacy_upper_no_rows')}**",
            f"- Would keep after split: **{legacy.get('would_keep')}**",
            f"- Would move to missed: **{legacy.get('would_miss')}**",
            f"- PnL after split filter: **{legacy.get('paper_pnl_after_split_usd')}**",
            "",
        ]
    )
    lines.extend(render_table(legacy.get("by_reclassified_strategy") or [], title="Legacy Reclass Scoreboard", name_col="Reclass"))
    return "\n".join(lines).rstrip() + "\n"


def run_bucket_flip_strategy_scoreboard(
    *,
    exit_monitor_json: Path = EXIT_MONITOR_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(exit_monitor_json=exit_monitor_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("strategy_rows") if isinstance(payload.get("strategy_rows"), list) else [],
        [
            "group_type",
            "name",
            "plans",
            "closed",
            "wins",
            "losses_or_flat",
            "win_rate_closed",
            "paper_pnl_usd",
            "avg_entry_price",
            "avg_exit_price",
            "target_hits",
            "stop_hits",
            "timeouts",
        ],
    )
    return payload


def main() -> int:
    payload = run_bucket_flip_strategy_scoreboard()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_bucket_flip_strategy_scoreboard "
        f"plans={summary.get('plans')} "
        f"closed={summary.get('closed')} "
        f"quarantine={summary.get('quarantine_count')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
