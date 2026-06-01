#!/usr/bin/env python3
"""Promotion gate for weather-core helicopter entry simulation.

This is the decision layer after the quality audit and entry simulator. It
does not grant real-money permission. It says which city/strategy/side pairs
are clean enough for paper-live rehearsal, which stay watch-only, and which are
blocked from money because the evidence is not trade-quality.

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
ENTRY_SIM_JSON = ANALYSIS_DIR / "weather_core_helicopter_entry_simulator.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_core_helicopter_promotion_gate.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_core_helicopter_promotion_gate.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_core_helicopter_promotion_gate.csv"

ALLOWED_SOURCE_GRADES = {"A", "B"}
MIN_PRIMARY_ROWS_FOR_REHEARSAL = 1
MIN_PAIR_WIN_RATE = 1.0
MIN_PAIR_PNL_USD = 1.0
MAX_BEST_ENTRY = 0.25
MIN_BEST_ENTRY = 0.01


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


def pair_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
    )


def group_rows(rows: Sequence[Mapping[str, Any]]) -> dict[tuple[str, str, str], list[Mapping[str, Any]]]:
    grouped: dict[tuple[str, str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[pair_key(row)].append(row)
    return grouped


def pair_metrics(items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    primary = [row for row in items if row.get("primary_buyable")]
    watch = [row for row in items if row.get("watch_buyable")]
    closed = [row for row in primary if row.get("paper_pnl_usd") is not None]
    wins = sum(1 for row in closed if (safe_float(row.get("paper_pnl_usd")) or 0.0) > 0)
    losses = max(len(closed) - wins, 0)
    pnl = round(sum(safe_float(row.get("paper_pnl_usd")) or 0.0 for row in closed), 4)
    best_entry = min((safe_float(row.get("entry_price")) for row in primary if safe_float(row.get("entry_price")) is not None), default=None)
    source_grades = sorted({str(row.get("source_grade") or "").upper() for row in items if row.get("source_grade")})
    return {
        "rows": len(items),
        "primary_buyable": len(primary),
        "watch_buyable": len(watch),
        "primary_closed": len(closed),
        "wins": wins,
        "losses_or_flat": losses,
        "win_rate": round(wins / len(closed), 4) if closed else None,
        "paper_pnl_usd": pnl,
        "best_entry": best_entry,
        "source_grades": source_grades,
        "max_pnl_usd": max((safe_float(row.get("paper_pnl_usd")) for row in closed if safe_float(row.get("paper_pnl_usd")) is not None), default=None),
        "sample_bucket_c": items[0].get("bucket_c") if items else None,
        "sample_city": items[0].get("city") if items else None,
    }


def blockers_for(metrics: Mapping[str, Any]) -> list[str]:
    blockers: list[str] = []
    source_grades = {str(item).upper() for item in metrics.get("source_grades") or []}
    best_entry = safe_float(metrics.get("best_entry"))
    win_rate = safe_float(metrics.get("win_rate"))
    pnl = safe_float(metrics.get("paper_pnl_usd"), 0.0) or 0.0
    primary = safe_int(metrics.get("primary_buyable"))
    closed = safe_int(metrics.get("primary_closed"))
    losses = safe_int(metrics.get("losses_or_flat"))

    if not source_grades:
        blockers.append("missing_source_grade")
    elif not source_grades.issubset(ALLOWED_SOURCE_GRADES):
        blockers.append(f"source_not_money_ready:{','.join(sorted(source_grades))}")
    if primary < MIN_PRIMARY_ROWS_FOR_REHEARSAL:
        blockers.append(f"no_primary_buyable_rows:{primary}")
    if closed < primary:
        blockers.append(f"open_or_unclosed_primary_rows:{closed}/{primary}")
    if win_rate is None:
        blockers.append("missing_win_rate")
    elif win_rate < MIN_PAIR_WIN_RATE:
        blockers.append(f"win_rate_below_1_0:{win_rate}")
    if losses > 0:
        blockers.append(f"has_losses_or_flat:{losses}")
    if pnl < MIN_PAIR_PNL_USD:
        blockers.append(f"pnl_too_small:{pnl:.4f}<{MIN_PAIR_PNL_USD:.2f}")
    if best_entry is None:
        blockers.append("missing_best_entry")
    elif best_entry < MIN_BEST_ENTRY:
        blockers.append(f"best_entry_dust:{best_entry:.4f}<{MIN_BEST_ENTRY:.2f}")
    elif best_entry > MAX_BEST_ENTRY:
        blockers.append(f"best_entry_above_cap:{best_entry:.4f}>{MAX_BEST_ENTRY:.2f}")
    return blockers


def verdict_for(metrics: Mapping[str, Any], blockers: Sequence[str]) -> tuple[str, str]:
    hard = [
        blocker
        for blocker in blockers
        if blocker.startswith(("source_not_money_ready", "missing_source", "best_entry_dust", "best_entry_above_cap"))
    ]
    if not blockers:
        return "paper_live_rehearsal", "feed this pair into paper-live rehearsal; still no real-money permission"
    if hard:
        return "blocked_for_money", "do not use for money; repair source/price quality first"
    if safe_int(metrics.get("watch_buyable")) > 0:
        return "watch_only", "keep collecting live watch evidence; do not rehearse yet"
    return "blocked_for_money", "not enough trade-quality evidence"


def build_row(key: tuple[str, str, str], items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    icao, strategy, side = key
    metrics = pair_metrics(items)
    blockers = blockers_for(metrics)
    verdict, next_action = verdict_for(metrics, blockers)
    return {
        "verdict": verdict,
        "next_action": next_action,
        "icao": icao,
        "city": metrics.get("sample_city"),
        "strategy": strategy,
        "side": side,
        "sample_bucket_c": metrics.get("sample_bucket_c"),
        "rows": metrics.get("rows"),
        "primary_buyable": metrics.get("primary_buyable"),
        "watch_buyable": metrics.get("watch_buyable"),
        "wins": metrics.get("wins"),
        "losses_or_flat": metrics.get("losses_or_flat"),
        "win_rate": metrics.get("win_rate"),
        "paper_pnl_usd": metrics.get("paper_pnl_usd"),
        "best_entry": metrics.get("best_entry"),
        "max_pnl_usd": metrics.get("max_pnl_usd"),
        "source_grades": metrics.get("source_grades"),
        "blockers": blockers,
    }


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_verdict = Counter(str(row.get("verdict")) for row in rows)
    by_strategy = Counter(str(row.get("strategy")) for row in rows if row.get("verdict") == "paper_live_rehearsal")
    by_blocker = Counter(blocker for row in rows for blocker in row.get("blockers", []))
    ready = [row for row in rows if row.get("verdict") == "paper_live_rehearsal"]
    return {
        "pairs": len(rows),
        "paper_live_rehearsal": len(ready),
        "watch_only": by_verdict.get("watch_only", 0),
        "blocked_for_money": by_verdict.get("blocked_for_money", 0),
        "by_verdict": dict(by_verdict),
        "ready_by_strategy": dict(by_strategy),
        "top_blockers": dict(by_blocker.most_common(12)),
        "ready_pairs": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "pnl": row.get("paper_pnl_usd"),
                "best_entry": row.get("best_entry"),
            }
            for row in ready[:20]
        ],
    }


def build_payload(
    *,
    entry_sim_json: Path = ENTRY_SIM_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    entry_sim = read_json(entry_sim_json)
    grouped = group_rows([row for row in entry_sim.get("rows") or [] if isinstance(row, Mapping)])
    rows = [build_row(key, items) for key, items in grouped.items()]
    rows.sort(
        key=lambda row: (
            row.get("verdict") != "paper_live_rehearsal",
            row.get("verdict") != "watch_only",
            -(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0),
            str(row.get("icao")),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_core_helicopter_promotion_gate",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(rows),
        "rows": rows,
        "thresholds": {
            "allowed_source_grades": sorted(ALLOWED_SOURCE_GRADES),
            "min_primary_rows_for_rehearsal": MIN_PRIMARY_ROWS_FOR_REHEARSAL,
            "min_pair_win_rate": MIN_PAIR_WIN_RATE,
            "min_pair_pnl_usd": MIN_PAIR_PNL_USD,
            "min_best_entry": MIN_BEST_ENTRY,
            "max_best_entry": MAX_BEST_ENTRY,
        },
        "source_paths": {"entry_sim_json": str(entry_sim_json)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Core Helicopter Promotion Gate",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only promotion gate**. No real orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Pairs: **{s.get('pairs')}**",
        f"- Paper-live rehearsal: **{s.get('paper_live_rehearsal')}**",
        f"- Watch only: **{s.get('watch_only')}**",
        f"- Blocked for money: **{s.get('blocked_for_money')}**",
        f"- Ready by strategy: `{s.get('ready_by_strategy')}`",
        f"- Top blockers: `{s.get('top_blockers')}`",
        "",
        "| Verdict | ICAO | Strategy | Side | Primary | W/L | PnL | Best entry | Source | Blockers |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        blockers = ", ".join(str(item) for item in row.get("blockers") or []) or "—"
        source = ",".join(str(item) for item in row.get("source_grades") or []) or "—"
        lines.append(
            "| {verdict} | `{icao}` | {strategy} | {side} | {primary} | {wins}/{losses} | {pnl} | {entry} | {source} | {blockers} |".format(
                verdict=row.get("verdict"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                primary=row.get("primary_buyable"),
                wins=row.get("wins"),
                losses=row.get("losses_or_flat"),
                pnl=row.get("paper_pnl_usd"),
                entry=row.get("best_entry"),
                source=source,
                blockers=blockers,
            )
        )
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "verdict",
        "icao",
        "city",
        "strategy",
        "side",
        "sample_bucket_c",
        "rows",
        "primary_buyable",
        "watch_buyable",
        "wins",
        "losses_or_flat",
        "win_rate",
        "paper_pnl_usd",
        "best_entry",
        "max_pnl_usd",
        "source_grades",
        "blockers",
        "next_action",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            flat = dict(row)
            if isinstance(flat.get("source_grades"), list):
                flat["source_grades"] = "|".join(str(item) for item in flat["source_grades"])
            if isinstance(flat.get("blockers"), list):
                flat["blockers"] = "|".join(str(item) for item in flat["blockers"])
            writer.writerow(flat)


def run_weather_core_helicopter_promotion_gate(
    *,
    entry_sim_json: Path = ENTRY_SIM_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(entry_sim_json=entry_sim_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_weather_core_helicopter_promotion_gate()
    s = payload["summary"]
    print(
        "weather_core_helicopter_promotion_gate "
        f"pairs={s['pairs']} rehearsal={s['paper_live_rehearsal']} "
        f"watch={s['watch_only']} blocked={s['blocked_for_money']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
