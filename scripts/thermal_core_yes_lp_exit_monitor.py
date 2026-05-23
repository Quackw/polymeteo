#!/usr/bin/env python3
"""Monitor paper-only YES-LP repricing plans for target/stop/timeout exits.

Read-only: this never places orders and never changes live flags.  It turns
the YES-LP idea into auditable paper outcomes instead of unmanaged entries.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PLANS_JSONL = data_file("thermal_core_yes_lp_repricing_plans.jsonl")
CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_yes_lp_exit_monitor.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_yes_lp_exit_monitor.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_yes_lp_exit_monitor.csv"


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


def read_jsonl(path: Path) -> list[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[Dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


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
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def parse_dt(value: Any) -> Optional[datetime]:
    if not value:
        return None
    text = str(value)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def rows_from_payload(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, Mapping)]
    return []


def yes_price(row: Mapping[str, Any]) -> Optional[float]:
    return safe_float(
        row.get("thermal_core_corridor_price"),
        safe_float(row.get("fresh_yes_price"), safe_float(row.get("yes_price"), safe_float(row.get("price")))),
    )


def normalized_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    bucket = safe_float(row.get("bucket_c"))
    bucket_key = "" if bucket is None else str(int(round(bucket)))
    return (str(row.get("icao") or "").upper(), str(row.get("local_date") or ""), bucket_key)


def build_quote_index(corridor_rows: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    index: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in corridor_rows:
        if str(row.get("side") or "").strip().upper() != "YES":
            continue
        key = normalized_key(row)
        if key[0] and key[1] and key[2] and key not in index:
            index[key] = row
    return index


def classify_exit(plan: Mapping[str, Any], quote_row: Optional[Mapping[str, Any]], *, generated_dt: datetime) -> Dict[str, Any]:
    entry = safe_float(plan.get("entry_price"))
    target = safe_float(plan.get("target_exit_price"))
    stop = safe_float(plan.get("stop_price"))
    max_hold = safe_float(plan.get("max_hold_minutes"), 0.0) or 0.0
    created = parse_dt(plan.get("timestamp_utc"))
    current = yes_price(quote_row or {}) if quote_row is not None else None

    deadline = created + timedelta(minutes=max_hold) if created is not None and max_hold > 0 else None
    timed_out = deadline is not None and generated_dt >= deadline
    status = "pending"
    exit_reason = "waiting_for_target_stop_or_timeout"
    exit_price = current

    if current is None:
        status = "pending_timeout_quote_missing" if timed_out else "pending_quote_missing"
        exit_reason = "current_yes_quote_missing"
        exit_price = None
    elif target is not None and current >= target:
        status = "target_hit"
        exit_reason = f"current_yes_price {current:.3f} >= target {target:.3f}"
    elif stop is not None and current <= stop:
        status = "stop_hit"
        exit_reason = f"current_yes_price {current:.3f} <= stop {stop:.3f}"
    elif timed_out:
        status = "timeout"
        exit_reason = f"max_hold_minutes elapsed at current_yes_price {current:.3f}"

    is_closed = status in {"target_hit", "stop_hit", "timeout"}
    shares = safe_float(plan.get("simulated_shares"))
    paper_pnl = None
    paper_return_pct = None
    if is_closed and entry is not None and exit_price is not None:
        paper_pnl = round((exit_price - entry) * (shares or 0.0), 4)
        if entry > 0:
            paper_return_pct = round(((exit_price - entry) / entry) * 100.0, 2)

    return {
        "exit_status": status,
        "exit_reason": exit_reason,
        "is_closed": is_closed,
        "current_yes_price": current,
        "exit_price": exit_price if is_closed else None,
        "deadline_utc": deadline.isoformat() if deadline is not None else None,
        "paper_pnl_usd": paper_pnl,
        "paper_return_pct": paper_return_pct,
        "quote_found": quote_row is not None,
    }


def monitor_row(plan: Mapping[str, Any], quote_index: Mapping[tuple[str, str, str], Mapping[str, Any]], *, generated_dt: datetime) -> Dict[str, Any]:
    quote = quote_index.get(normalized_key(plan))
    exit_info = classify_exit(plan, quote, generated_dt=generated_dt)
    return {
        "plan_key": plan.get("plan_key"),
        "timestamp_utc": plan.get("timestamp_utc"),
        "strategy": plan.get("strategy"),
        "permission": plan.get("permission"),
        "icao": str(plan.get("icao") or "").upper(),
        "city": plan.get("city"),
        "local_date": plan.get("local_date"),
        "side": "YES",
        "bucket_c": safe_float(plan.get("bucket_c")),
        "market_unit": plan.get("market_unit"),
        "entry_price": safe_float(plan.get("entry_price")),
        "target_exit_price": safe_float(plan.get("target_exit_price")),
        "stop_price": safe_float(plan.get("stop_price")),
        "max_hold_minutes": safe_float(plan.get("max_hold_minutes")),
        "stake_usd": safe_float(plan.get("stake_usd")),
        "simulated_shares": safe_float(plan.get("simulated_shares")),
        "exit_rule": plan.get("exit_rule"),
        "polymarket_url": plan.get("polymarket_url"),
        **exit_info,
    }


def build_payload(
    *,
    plans_jsonl: Path = PLANS_JSONL,
    corridor_json: Path = CORRIDOR_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    generated_dt = parse_dt(generated) or datetime.now(timezone.utc)
    plans = read_jsonl(plans_jsonl)
    corridor = read_json(corridor_json, {})
    corridor_rows = rows_from_payload(corridor if isinstance(corridor, Mapping) else {})
    quote_index = build_quote_index(corridor_rows)
    rows = [monitor_row(plan, quote_index, generated_dt=generated_dt) for plan in plans]
    summary = summarize(rows, corridor_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_yes_lp_exit_monitor",
        "read_only": True,
        "source_paths": {
            "plans_jsonl": str(plans_jsonl),
            "thermal_core_live_corridor": str(corridor_json),
        },
        "summary": summary,
        "rows": rows,
    }


def summarize(rows: Sequence[Mapping[str, Any]], corridor_rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    by_status = Counter(str(row.get("exit_status") or "unknown") for row in rows)
    by_strategy = Counter(str(row.get("strategy") or "unknown") for row in rows)
    closed = [row for row in rows if row.get("is_closed")]
    winners = [row for row in closed if safe_float(row.get("paper_pnl_usd"), 0.0) and (safe_float(row.get("paper_pnl_usd")) or 0.0) > 0]
    losers = [row for row in closed if safe_float(row.get("paper_pnl_usd"), 0.0) is not None and (safe_float(row.get("paper_pnl_usd")) or 0.0) <= 0]
    return {
        "plans": len(rows),
        "closed": len(closed),
        "pending": len(rows) - len(closed),
        "wins": len(winners),
        "losses_or_flat": len(losers),
        "win_rate_closed": round(len(winners) / len(closed), 4) if closed else None,
        "paper_pnl_usd": round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4),
        "by_exit_status": dict(by_status),
        "by_strategy": dict(by_strategy),
        "corridor_yes_quote_rows": sum(1 for row in corridor_rows if str(row.get("side") or "").strip().upper() == "YES"),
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
        "",
        "| Status | Strategy | City | Bucket | Entry | Current | Target | Stop | PnL | Reason |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('exit_status')} | {row.get('strategy')} | {row.get('city')} / {row.get('icao')} | "
            f"{row.get('bucket_c')} {row.get('market_unit') or ''} | {row.get('entry_price')} | "
            f"{row.get('current_yes_price')} | {row.get('target_exit_price')} | {row.get('stop_price')} | "
            f"{row.get('paper_pnl_usd')} | {row.get('exit_reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(
    payload: Mapping[str, Any],
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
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
        ],
    )


def run_thermal_core_yes_lp_exit_monitor(
    *,
    plans_jsonl: Path = PLANS_JSONL,
    corridor_json: Path = CORRIDOR_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(plans_jsonl=plans_jsonl, corridor_json=corridor_json)
    persist_payload(payload, output_json=output_json, output_md=output_md, output_csv=output_csv)
    return payload


def main() -> int:
    payload = run_thermal_core_yes_lp_exit_monitor()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_yes_lp_exit_monitor "
        f"plans={summary.get('plans')} "
        f"closed={summary.get('closed')} "
        f"pending={summary.get('pending')} "
        f"wins={summary.get('wins')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
