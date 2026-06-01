#!/usr/bin/env python3
"""Entry simulator for weather-core helicopter quality rows.

This converts the helicopter quality audit into live-like paper statistics:
which rows were realistically buyable, what a fixed stake would have returned,
and which city/strategy pairs deserve promotion work.

Read-only: no orders, no live flags, no risk-limit changes.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
QUALITY_JSON = ANALYSIS_DIR / "weather_core_helicopter_quality_audit.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_core_helicopter_entry_simulator.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_core_helicopter_entry_simulator.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_core_helicopter_entry_simulator.csv"

STAKE_USD = 1.0
MIN_ENTRY = 0.01
MAX_PRIMARY_ENTRY = 0.25
MAX_WATCH_ENTRY = 0.35
TAKE_PROFIT_PRICE = 0.90
HOLD_TO_MARK_FLOOR = 0.0


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any, default: int = 0) -> int:
    parsed = safe_float(value)
    return int(parsed) if parsed is not None else default


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def entry_tier(entry: float | None) -> str:
    if entry is None:
        return "missing"
    if entry < MIN_ENTRY:
        return "dust_under_0_01"
    if entry <= 0.08:
        return "excellent_0_01_0_08"
    if entry <= 0.18:
        return "primary_0_08_0_18"
    if entry <= MAX_PRIMARY_ENTRY:
        return "extended_0_18_0_25"
    if entry <= MAX_WATCH_ENTRY:
        return "watch_0_25_0_35"
    return "late_over_0_35"


def is_primary_buyable(row: Mapping[str, Any]) -> bool:
    entry = safe_float(row.get("entry_price"))
    return (
        entry is not None
        and MIN_ENTRY <= entry <= MAX_PRIMARY_ENTRY
        and safe_int(row.get("future_quote_points")) >= 2
        and str(row.get("quality_verdict") or "")
        in {"paper_to_micro_live_candidate", "paper_first_candidate", "watch_priority"}
    )


def is_watch_buyable(row: Mapping[str, Any]) -> bool:
    entry = safe_float(row.get("entry_price"))
    return (
        entry is not None
        and MIN_ENTRY <= entry <= MAX_WATCH_ENTRY
        and safe_int(row.get("future_quote_points")) >= 2
        and str(row.get("quality_verdict") or "") != "training_only"
    )


def exit_for(row: Mapping[str, Any]) -> tuple[float | None, str]:
    max_price = safe_float(row.get("max_future_price"))
    last_price = safe_float(row.get("last_future_price"))
    if max_price is not None and max_price >= TAKE_PROFIT_PRICE:
        return TAKE_PROFIT_PRICE, "take_profit_0_90"
    if max_price is not None:
        return max(max_price, HOLD_TO_MARK_FLOOR), "mark_to_max"
    if last_price is not None:
        return max(last_price, HOLD_TO_MARK_FLOOR), "mark_to_last"
    return None, "open_no_quote"


def simulate_row(row: Mapping[str, Any]) -> dict[str, Any]:
    entry = safe_float(row.get("entry_price"))
    exit_price, exit_policy = exit_for(row)
    shares = (STAKE_USD / entry) if entry and entry > 0 else 0.0
    pnl = (shares * ((exit_price or 0.0) - entry)) if entry is not None and exit_price is not None and shares else None
    primary = is_primary_buyable(row)
    watch = is_watch_buyable(row)
    if primary and pnl is not None and pnl > 0:
        outcome = "primary_paper_win"
    elif primary and pnl is not None:
        outcome = "primary_paper_loss_or_flat"
    elif watch and pnl is not None and pnl > 0:
        outcome = "watch_paper_win"
    elif watch and pnl is not None:
        outcome = "watch_paper_loss_or_flat"
    else:
        outcome = "not_buyable_training"
    return {
        "sim_trade_id": f"{row.get('evidence_id') or ''}|helicopter_entry_sim",
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "bucket_c": row.get("bucket_c"),
        "quality_verdict": row.get("quality_verdict"),
        "quality_score": row.get("quality_score"),
        "source_grade": row.get("source_grade"),
        "entry_price": entry,
        "entry_tier": entry_tier(entry),
        "exit_price": exit_price,
        "exit_policy": exit_policy,
        "stake_usd": STAKE_USD,
        "shares": round(shares, 6) if shares else 0.0,
        "paper_pnl_usd": round(pnl, 4) if pnl is not None else None,
        "max_future_price": safe_float(row.get("max_future_price")),
        "move_from_entry_to_max": safe_float(row.get("move_from_entry_to_max")),
        "future_quote_points": safe_int(row.get("future_quote_points")),
        "primary_buyable": primary,
        "watch_buyable": watch,
        "simulation_outcome": outcome,
        "quality_blockers": row.get("quality_blockers") or [],
    }


def aggregate_by_pair(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[(str(row.get("icao")), str(row.get("strategy")), str(row.get("side")))].append(row)
    out: list[dict[str, Any]] = []
    for (icao, strategy, side), items in grouped.items():
        primary = [row for row in items if row.get("primary_buyable")]
        watch = [row for row in items if row.get("watch_buyable")]
        primary_closed = [row for row in primary if row.get("paper_pnl_usd") is not None]
        wins = sum(1 for row in primary_closed if (safe_float(row.get("paper_pnl_usd")) or 0.0) > 0)
        pnl = round(sum(safe_float(row.get("paper_pnl_usd")) or 0.0 for row in primary_closed), 4)
        out.append(
            {
                "icao": icao,
                "city": items[0].get("city"),
                "strategy": strategy,
                "side": side,
                "rows": len(items),
                "primary_buyable": len(primary),
                "watch_buyable": len(watch),
                "primary_wins": wins,
                "primary_losses_or_flat": max(len(primary_closed) - wins, 0),
                "primary_pnl_usd": pnl,
                "best_entry": min((safe_float(row.get("entry_price")) for row in primary if safe_float(row.get("entry_price")) is not None), default=None),
                "max_pnl_usd": max((safe_float(row.get("paper_pnl_usd")) for row in primary_closed if safe_float(row.get("paper_pnl_usd")) is not None), default=None),
            }
        )
    out.sort(key=lambda row: (-(safe_float(row.get("primary_pnl_usd"), 0.0) or 0.0), -safe_int(row.get("primary_buyable"))))
    return out


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    primary = [row for row in rows if row.get("primary_buyable")]
    watch = [row for row in rows if row.get("watch_buyable")]
    primary_closed = [row for row in primary if row.get("paper_pnl_usd") is not None]
    wins = sum(1 for row in primary_closed if (safe_float(row.get("paper_pnl_usd")) or 0.0) > 0)
    losses = max(len(primary_closed) - wins, 0)
    pnl = round(sum(safe_float(row.get("paper_pnl_usd")) or 0.0 for row in primary_closed), 4)
    return {
        "rows": len(rows),
        "primary_buyable_rows": len(primary),
        "watch_buyable_rows": len(watch),
        "primary_closed_rows": len(primary_closed),
        "primary_wins": wins,
        "primary_losses_or_flat": losses,
        "primary_win_rate": round(wins / len(primary_closed), 4) if primary_closed else None,
        "primary_paper_pnl_usd": pnl,
        "by_outcome": dict(Counter(str(row.get("simulation_outcome")) for row in rows)),
        "by_strategy": dict(Counter(str(row.get("strategy")) for row in primary)),
        "by_entry_tier": dict(Counter(str(row.get("entry_tier")) for row in rows)),
        "top_pairs": aggregate_by_pair(rows)[:15],
    }


def build_payload(
    *,
    quality_json: Path = QUALITY_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    quality = read_json(quality_json)
    rows = [
        simulate_row(row)
        for row in quality.get("rows") or []
        if isinstance(row, Mapping)
    ]
    rows.sort(
        key=lambda row: (
            row.get("simulation_outcome") != "primary_paper_win",
            -(safe_float(row.get("paper_pnl_usd")) or -999.0),
            safe_float(row.get("entry_price"), 9.0) or 9.0,
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_core_helicopter_entry_simulator",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(rows),
        "rows": rows,
        "thresholds": {
            "stake_usd": STAKE_USD,
            "min_entry": MIN_ENTRY,
            "max_primary_entry": MAX_PRIMARY_ENTRY,
            "max_watch_entry": MAX_WATCH_ENTRY,
            "take_profit_price": TAKE_PROFIT_PRICE,
        },
        "source_paths": {"quality_json": str(quality_json)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Core Helicopter Entry Simulator",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only paper entry simulation**. No real orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Primary buyable rows: **{s.get('primary_buyable_rows')}**",
        f"- Watch buyable rows: **{s.get('watch_buyable_rows')}**",
        f"- Primary wins/loss-flat: **{s.get('primary_wins')} / {s.get('primary_losses_or_flat')}**",
        f"- Primary win rate: **{s.get('primary_win_rate')}**",
        f"- Primary paper PnL: **{s.get('primary_paper_pnl_usd')}**",
        "",
        "## Top Pairs",
        "",
        "| ICAO | Strategy | Side | Primary | W/L | PnL | Best entry |",
        "|---:|---|---:|---:|---:|---:|---:|",
    ]
    for row in s.get("top_pairs") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| `{icao}` | {strategy} | {side} | {primary} | {wins}/{losses} | {pnl} | {entry} |".format(
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                primary=row.get("primary_buyable"),
                wins=row.get("primary_wins"),
                losses=row.get("primary_losses_or_flat"),
                pnl=row.get("primary_pnl_usd"),
                entry=row.get("best_entry"),
            )
        )
    lines.extend(
        [
            "",
            "## Top Simulated Entries",
            "",
            "| Outcome | ICAO | Strategy | Side | Bucket | Entry | Exit | PnL | Source |",
            "|---|---:|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in (payload.get("rows") or [])[:80]:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {outcome} | `{icao}` | {strategy} | {side} | {bucket} | {entry} | {exit} | {pnl} | {source} |".format(
                outcome=row.get("simulation_outcome"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("bucket_c"),
                entry=row.get("entry_price"),
                exit=row.get("exit_price"),
                pnl=row.get("paper_pnl_usd"),
                source=row.get("source_grade"),
            )
        )
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "simulation_outcome",
        "primary_buyable",
        "watch_buyable",
        "icao",
        "city",
        "local_date",
        "strategy",
        "side",
        "bucket_c",
        "quality_verdict",
        "quality_score",
        "source_grade",
        "entry_price",
        "entry_tier",
        "exit_price",
        "exit_policy",
        "paper_pnl_usd",
        "max_future_price",
        "move_from_entry_to_max",
        "future_quote_points",
        "quality_blockers",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            flat = dict(row)
            if isinstance(flat.get("quality_blockers"), list):
                flat["quality_blockers"] = "|".join(str(item) for item in flat["quality_blockers"])
            writer.writerow(flat)


def run_weather_core_helicopter_entry_simulator(
    *,
    quality_json: Path = QUALITY_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(quality_json=quality_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_weather_core_helicopter_entry_simulator()
    s = payload["summary"]
    print(
        "weather_core_helicopter_entry_simulator "
        f"rows={s['rows']} primary={s['primary_buyable_rows']} "
        f"wins={s['primary_wins']} losses={s['primary_losses_or_flat']} "
        f"pnl={s['primary_paper_pnl_usd']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
