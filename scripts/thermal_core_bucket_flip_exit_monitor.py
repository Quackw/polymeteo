#!/usr/bin/env python3
"""Monitor bucket-flip paper plans with topology quote snapshots.

Read-only: no orders and no live flags.  This closes YES and NO bucket-flip
paper plans by target, stop, or timeout using a quote history built from the
Polymarket topology watchdog.
"""

from __future__ import annotations

import csv
import argparse
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from scripts.thermal_core_bucket_flip_reporting import (  # noqa: E402
    city_performance,
    grouped_performance,
    performance_row,
    region_for_icao,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PLANS_JSONL = data_file("thermal_core_bucket_flip_strategy_plans.jsonl")
QUOTE_SNAPSHOTS_JSONL = data_file("thermal_core_bucket_flip_quote_snapshots.jsonl")
CONNECTION_QUOTE_CACHE_JSON = data_file("polymarket_connection_quote_cache.json")
TOPOLOGY_JSON = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_exit_monitor.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_bucket_flip_exit_monitor.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_bucket_flip_exit_monitor.csv"
FAST_SNAPSHOT_TAIL_LINES = 200_000
FAST_RECHECK_LIMIT = 500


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
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def read_jsonl_matching_keys(
    path: Path,
    wanted_keys: set[tuple[str, str, str, str]],
    *,
    tail_lines: int | None = None,
) -> list[Dict[str, Any]]:
    if not path.exists() or not wanted_keys:
        return []
    rows: list[Dict[str, Any]] = []
    for line in iter_jsonl_lines(path, tail_lines=tail_lines):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict):
            continue
        row_key = key(row.get("icao"), row.get("local_date"), row.get("side"), row.get("bucket_c"))
        if all(row_key) and row_key in wanted_keys:
            rows.append(row)
    return rows


def iter_jsonl_lines(path: Path, *, tail_lines: int | None = None) -> Iterable[str]:
    if tail_lines is None:
        with path.open("r", encoding="utf-8") as handle:
            yield from handle
        return
    if tail_lines <= 0:
        return
    chunk_size = 1024 * 1024
    chunks: list[bytes] = []
    newline_count = 0
    with path.open("rb") as handle:
        handle.seek(0, 2)
        position = handle.tell()
        while position > 0 and newline_count <= tail_lines:
            read_size = min(chunk_size, position)
            position -= read_size
            handle.seek(position)
            chunk = handle.read(read_size)
            chunks.append(chunk)
            newline_count += chunk.count(b"\n")
    lines = b"".join(reversed(chunks)).splitlines()[-tail_lines:]
    for line in lines:
        yield line.decode("utf-8", errors="ignore")


def append_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> int:
    rows = [dict(row) for row in rows]
    if not rows:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return len(rows)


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
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def rows_from_payload(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, Mapping)]
    return []


def extract_bucket(value: Any) -> Optional[int]:
    text = str(value or "")
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    parsed = safe_float(match.group(0)) if match else safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def key(icao: Any, local_date: Any, side: Any, bucket: Any) -> tuple[str, str, str, str]:
    parsed_bucket = safe_float(bucket)
    bucket_key = "" if parsed_bucket is None else str(int(round(parsed_bucket)))
    return (str(icao or "").upper(), str(local_date or ""), str(side or "").upper(), bucket_key)


def side_price(row: Mapping[str, Any], side: str) -> Optional[float]:
    if side == "YES":
        return safe_float(row.get("yes_price"), safe_float(row.get("price")))
    if side == "NO":
        return safe_float(row.get("no_price"), safe_float(row.get("price")))
    return safe_float(row.get("price"))


def build_topology_snapshots(topology_rows: Sequence[Mapping[str, Any]], *, generated_at_utc: str) -> list[Dict[str, Any]]:
    snapshots: list[Dict[str, Any]] = []
    for event in topology_rows:
        icao = str(event.get("icao") or "").upper()
        local_date = str(event.get("local_date") or "")
        if not icao or not local_date:
            continue
        for child in event.get("child_markets") or []:
            if not isinstance(child, Mapping):
                continue
            bucket = extract_bucket(child.get("bucket_c") or child.get("label") or child.get("raw_title") or child.get("question"))
            yes = safe_float(child.get("yes_price"))
            no = safe_float(child.get("no_price"), 1.0 - yes if yes is not None else None)
            if bucket is None or yes is None or no is None:
                continue
            for side, price in (("YES", yes), ("NO", no)):
                snapshots.append(
                    {
                        "timestamp_utc": generated_at_utc,
                        "quote_key": "|".join(key(icao, local_date, side, bucket)),
                        "icao": icao,
                        "city": event.get("city"),
                        "local_date": local_date,
                        "side": side,
                        "bucket_c": bucket,
                        "price": round(price, 4),
                        "yes_price": yes,
                        "no_price": no,
                        "market_unit": child.get("unit") or event.get("unit"),
                        "yes_token_id": child.get("yes_token_id"),
                        "no_token_id": child.get("no_token_id"),
                        "condition_id": child.get("condition_id"),
                        "market_slug": child.get("slug"),
                        "quote_source": "polymarket_weather_topology_watchdog",
                        "source": "thermal_core_bucket_flip_exit_monitor_topology_snapshot",
                    }
                )
    return snapshots


def build_connection_cache_snapshots(cache_rows: Sequence[Mapping[str, Any]], *, generated_at_utc: str) -> list[Dict[str, Any]]:
    snapshots: list[Dict[str, Any]] = []
    for row in cache_rows:
        side = str(row.get("side") or "").upper()
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        bucket = safe_float(row.get("bucket_c"))
        price = safe_float(row.get("price"))
        if side not in {"YES", "NO"} or not icao or not local_date or bucket is None or price is None:
            continue
        snapshots.append(
            {
                "timestamp_utc": generated_at_utc,
                "quote_key": "|".join(key(icao, local_date, side, bucket)),
                "icao": icao,
                "city": row.get("city"),
                "local_date": local_date,
                "side": side,
                "bucket_c": int(round(bucket)),
                "price": round(price, 4),
                "yes_price": safe_float(row.get("yes_price")),
                "no_price": safe_float(row.get("no_price")),
                "market_unit": row.get("market_unit"),
                "yes_token_id": row.get("yes_token_id"),
                "no_token_id": row.get("no_token_id"),
                "condition_id": row.get("condition_id"),
                "market_slug": row.get("market_slug"),
                "quote_source": "polymarket_connection_hub",
                "source": "thermal_core_bucket_flip_exit_monitor_connection_cache_snapshot",
            }
        )
    return snapshots


def build_snapshot_index(rows: Sequence[Mapping[str, Any]], wanted_keys: set[tuple[str, str, str, str]]) -> dict[tuple[str, str, str, str], list[Mapping[str, Any]]]:
    index: dict[tuple[str, str, str, str], list[Mapping[str, Any]]] = {}
    for row in rows:
        row_key = key(row.get("icao"), row.get("local_date"), row.get("side"), row.get("bucket_c"))
        if not all(row_key) or row_key not in wanted_keys:
            continue
        index.setdefault(row_key, []).append(row)
    for values in index.values():
        values.sort(key=lambda item: parse_dt(item.get("timestamp_utc")) or datetime.min.replace(tzinfo=timezone.utc))
    return index


def previous_rows_by_plan_key(previous_output_json: Path | None) -> dict[str, Mapping[str, Any]]:
    if previous_output_json is None:
        return {}
    payload = read_json(previous_output_json, {})
    if not isinstance(payload, Mapping):
        return {}
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows_from_payload(payload):
        plan_key = str(row.get("plan_key") or "")
        if plan_key:
            out[plan_key] = row
    return out


def reusable_previous_row(row: Mapping[str, Any], *, generated_dt: datetime) -> bool:
    if bool(row.get("is_closed")):
        return True
    status = str(row.get("exit_status") or "")
    local_date = str(row.get("local_date") or "")
    if status in {"pending_quote_missing", "pending_timeout_quote_missing"} and local_date and local_date < generated_dt.date().isoformat():
        return True
    return False


def fast_monitor_plan_keys(
    plans: Sequence[Mapping[str, Any]],
    previous_by_key: Mapping[str, Mapping[str, Any]],
    *,
    generated_dt: datetime,
    recheck_limit: int,
) -> set[str]:
    candidates: list[Mapping[str, Any]] = []
    for plan in plans:
        plan_key = str(plan.get("plan_key") or "")
        previous = previous_by_key.get(plan_key)
        if previous is None or not reusable_previous_row(previous, generated_dt=generated_dt):
            candidates.append(plan)
    candidates.sort(key=lambda row: str(row.get("timestamp_utc") or ""), reverse=True)
    return {str(row.get("plan_key") or "") for row in candidates[: max(0, recheck_limit)] if row.get("plan_key")}


def classify_exit(plan: Mapping[str, Any], quotes: Sequence[Mapping[str, Any]], *, generated_dt: datetime) -> Dict[str, Any]:
    side = str(plan.get("side") or "").upper()
    entry = safe_float(plan.get("entry_price"))
    target = safe_float(plan.get("target_exit_price"))
    stop = safe_float(plan.get("stop_price"))
    shares = safe_float(plan.get("simulated_shares"), 0.0) or 0.0
    max_hold = safe_float(plan.get("max_hold_minutes"), 0.0) or 0.0
    created = parse_dt(plan.get("timestamp_utc"))
    deadline = created + timedelta(minutes=max_hold) if created is not None and max_hold > 0 else None
    status = "pending"
    exit_reason = "waiting_for_target_stop_or_timeout"
    exit_price = None
    latest = quotes[-1] if quotes else None
    current = side_price(latest or {}, side) if latest is not None else None
    exit_quote: Optional[Mapping[str, Any]] = None

    for quote in quotes:
        quote_dt = parse_dt(quote.get("timestamp_utc")) or generated_dt
        price = side_price(quote, side)
        if price is None:
            continue
        if deadline is not None and quote_dt >= deadline:
            status = "timeout"
            exit_reason = f"max_hold_minutes elapsed at price {price:.3f}"
            exit_price = price
            exit_quote = quote
            break
        if target is not None and price >= target:
            status = "target_hit"
            exit_reason = f"price {price:.3f} >= target {target:.3f}"
            exit_price = price
            exit_quote = quote
            break
        if stop is not None and price <= stop:
            status = "stop_hit"
            exit_reason = f"price {price:.3f} <= stop {stop:.3f}"
            exit_price = price
            exit_quote = quote
            break

    if not quotes or current is None:
        status = "pending_quote_missing"
        exit_reason = "current_side_quote_missing"
    elif status == "pending" and deadline is not None and generated_dt >= deadline:
        status = "timeout"
        exit_reason = f"max_hold_minutes elapsed at current price {current:.3f}"
        exit_price = current
        exit_quote = latest

    is_closed = status in {"target_hit", "stop_hit", "timeout"}
    paper_pnl = None
    paper_return_pct = None
    if is_closed and entry is not None and exit_price is not None:
        paper_pnl = round((exit_price - entry) * shares, 4)
        paper_return_pct = round(((exit_price - entry) / entry) * 100.0, 2) if entry > 0 else None
    return {
        "exit_status": status,
        "exit_reason": exit_reason,
        "is_closed": is_closed,
        "current_price": current,
        "exit_price": exit_price if is_closed else None,
        "deadline_utc": deadline.isoformat() if deadline is not None else None,
        "paper_pnl_usd": paper_pnl,
        "paper_return_pct": paper_return_pct,
        "quote_found": bool(quotes),
        "quote_snapshot_timestamp_utc": (exit_quote or latest or {}).get("timestamp_utc"),
        "quote_sequence_points": len(quotes),
    }


def monitor_row(plan: Mapping[str, Any], snapshot_index: Mapping[tuple[str, str, str, str], Sequence[Mapping[str, Any]]], *, generated_dt: datetime) -> Dict[str, Any]:
    plan_key = key(plan.get("icao"), plan.get("local_date"), plan.get("side"), plan.get("bucket_c"))
    created = parse_dt(plan.get("timestamp_utc"))
    quotes = list(snapshot_index.get(plan_key) or [])
    if created is not None:
        quotes = [row for row in quotes if (parse_dt(row.get("timestamp_utc")) or datetime.min.replace(tzinfo=timezone.utc)) >= created]
    exit_info = classify_exit(plan, quotes, generated_dt=generated_dt)
    return {
        "plan_key": plan.get("plan_key"),
        "timestamp_utc": plan.get("timestamp_utc"),
        "strategy": plan.get("strategy"),
        "strategy_family": plan.get("strategy_family") or plan.get("strategy"),
        "upper_no_band": plan.get("upper_no_band"),
        "region": plan.get("region") or region_for_icao(plan.get("icao")),
        "promotion_class": plan.get("promotion_class"),
        "entry_policy": plan.get("entry_policy"),
        "evidence_lane": plan.get("evidence_lane"),
        "permission": plan.get("permission"),
        "icao": str(plan.get("icao") or "").upper(),
        "city": plan.get("city"),
        "local_date": plan.get("local_date"),
        "side": str(plan.get("side") or "").upper(),
        "bucket_c": safe_float(plan.get("bucket_c")),
        "market_unit": plan.get("market_unit"),
        "entry_price": safe_float(plan.get("entry_price")),
        "target_exit_price": safe_float(plan.get("target_exit_price")),
        "stop_price": safe_float(plan.get("stop_price")),
        "max_hold_minutes": safe_float(plan.get("max_hold_minutes")),
        "stake_usd": safe_float(plan.get("stake_usd")),
        "simulated_shares": safe_float(plan.get("simulated_shares")),
        **exit_info,
    }


def summarize(rows: Sequence[Mapping[str, Any]], *, snapshots_appended: int, snapshot_rows: int) -> Dict[str, Any]:
    by_status = Counter(str(row.get("exit_status") or "unknown") for row in rows)
    by_strategy = Counter(str(row.get("strategy") or "unknown") for row in rows)
    closed = [row for row in rows if row.get("is_closed")]
    wins = [row for row in closed if (safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0) > 0]
    losses = [row for row in closed if (safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0) <= 0]
    return {
        "plans": len(rows),
        "closed": len(closed),
        "pending": len(rows) - len(closed),
        "wins": len(wins),
        "losses_or_flat": len(losses),
        "win_rate_closed": round(len(wins) / len(closed), 4) if closed else None,
        "paper_pnl_usd": round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4),
        "by_exit_status": dict(by_status),
        "by_strategy": dict(by_strategy),
        "performance_by_strategy_family": grouped_performance(rows, "strategy_family"),
        "performance_by_strategy": grouped_performance(rows, "strategy"),
        "performance_by_region": grouped_performance(rows, "region"),
        "performance_by_city": city_performance(rows),
        "asia": performance_row([row for row in rows if row.get("region") == "Asia"]),
        "quote_snapshots_appended": snapshots_appended,
        "quote_snapshot_rows": snapshot_rows,
    }


def build_payload(
    *,
    plans_jsonl: Path = PLANS_JSONL,
    quote_snapshots_jsonl: Path = QUOTE_SNAPSHOTS_JSONL,
    connection_quote_cache_json: Path = CONNECTION_QUOTE_CACHE_JSON,
    topology_json: Path = TOPOLOGY_JSON,
    previous_output_json: Path | None = None,
    generated_at_utc: Optional[str] = None,
    append_quote_snapshots_enabled: bool = True,
    fast_mode: bool = False,
    fast_snapshot_tail_lines: int = FAST_SNAPSHOT_TAIL_LINES,
    fast_recheck_limit: int = FAST_RECHECK_LIMIT,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    generated_dt = parse_dt(generated) or datetime.now(timezone.utc)
    plans = read_jsonl(plans_jsonl)
    use_connection_cache = connection_quote_cache_json != CONNECTION_QUOTE_CACHE_JSON or topology_json == TOPOLOGY_JSON
    quote_cache = read_json(connection_quote_cache_json, {}) if use_connection_cache else {}
    topology = read_json(topology_json, {})
    quote_cache_rows = rows_from_payload(quote_cache if isinstance(quote_cache, Mapping) else {})
    topology_rows = rows_from_payload(topology if isinstance(topology, Mapping) else {})
    snapshots_appended = 0
    if append_quote_snapshots_enabled:
        snapshots = build_connection_cache_snapshots(quote_cache_rows, generated_at_utc=generated)
        if not snapshots:
            snapshots = build_topology_snapshots(topology_rows, generated_at_utc=generated)
        snapshots_appended = append_jsonl(
            quote_snapshots_jsonl,
            snapshots,
        )
    previous_by_key = previous_rows_by_plan_key(previous_output_json)
    monitor_keys = (
        fast_monitor_plan_keys(
            plans,
            previous_by_key,
            generated_dt=generated_dt,
            recheck_limit=fast_recheck_limit,
        )
        if fast_mode
        else {str(row.get("plan_key") or "") for row in plans}
    )
    reused_rows = [
        dict(previous_by_key[str(row.get("plan_key") or "")])
        for row in plans
        if fast_mode
        and str(row.get("plan_key") or "") not in monitor_keys
        and str(row.get("plan_key") or "") in previous_by_key
    ]
    monitor_plans = [row for row in plans if str(row.get("plan_key") or "") in monitor_keys]
    wanted = {key(row.get("icao"), row.get("local_date"), row.get("side"), row.get("bucket_c")) for row in monitor_plans}
    wanted = {item for item in wanted if all(item)}
    snapshot_rows = read_jsonl_matching_keys(
        quote_snapshots_jsonl,
        wanted,
        tail_lines=fast_snapshot_tail_lines if fast_mode else None,
    )
    snapshot_index = build_snapshot_index(snapshot_rows, wanted)
    rescored_rows = [monitor_row(plan, snapshot_index, generated_dt=generated_dt) for plan in monitor_plans]
    rows = [*reused_rows, *rescored_rows]
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_bucket_flip_exit_monitor",
        "read_only": True,
        "source_paths": {
            "plans_jsonl": str(plans_jsonl),
            "quote_snapshots_jsonl": str(quote_snapshots_jsonl),
            "polymarket_connection_quote_cache": str(connection_quote_cache_json),
            "polymarket_weather_topology_watchdog": str(topology_json),
        },
        "summary": summarize(rows, snapshots_appended=snapshots_appended, snapshot_rows=len(snapshot_rows)),
        "runtime": {
            "fast_mode": fast_mode,
            "fast_snapshot_tail_lines": fast_snapshot_tail_lines if fast_mode else None,
            "fast_recheck_limit": fast_recheck_limit if fast_mode else None,
            "reused_previous_rows": len(reused_rows),
            "rescored_rows": len(rescored_rows),
        },
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Bucket Flip Exit Monitor",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only bucket-flip paper closeout**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Plans: **{summary.get('plans')}**",
        f"- Closed W/L: **{summary.get('wins')}/{summary.get('losses_or_flat')}**",
        f"- Pending: **{summary.get('pending')}**",
        f"- Win rate closed: **{'n/a' if summary.get('win_rate_closed') is None else round(float(summary.get('win_rate_closed')) * 100, 1)}%**",
        f"- Paper PnL: **{summary.get('paper_pnl_usd')}**",
        f"- By strategy: `{summary.get('by_strategy')}`",
        f"- Asia: `{summary.get('asia')}`",
        "",
        "## Family Performance",
        "",
        "| Family | Plans | Closed | Pending | W/L | Win rate | PnL |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, row in (summary.get("performance_by_strategy_family") or {}).items():
        win_rate = row.get("win_rate_closed")
        lines.append(
            f"| {name} | {row.get('plans')} | {row.get('closed')} | {row.get('pending')} | "
            f"{row.get('wins')}/{row.get('losses_or_flat')} | "
            f"{'n/a' if win_rate is None else round(float(win_rate) * 100, 1)}% | {row.get('paper_pnl_usd')} |"
        )
    lines.extend(
        [
        "",
        "## Strategy Performance",
        "",
        "| Strategy | Plans | Closed | Pending | W/L | Win rate | PnL |",
        "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name, row in (summary.get("performance_by_strategy") or {}).items():
        win_rate = row.get("win_rate_closed")
        lines.append(
            f"| {name} | {row.get('plans')} | {row.get('closed')} | {row.get('pending')} | "
            f"{row.get('wins')}/{row.get('losses_or_flat')} | "
            f"{'n/a' if win_rate is None else round(float(win_rate) * 100, 1)}% | {row.get('paper_pnl_usd')} |"
        )
    lines.extend(
        [
            "",
            "## Region Performance",
            "",
            "| Region | Plans | Closed | Pending | W/L | Win rate | PnL |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name, row in (summary.get("performance_by_region") or {}).items():
        win_rate = row.get("win_rate_closed")
        lines.append(
            f"| {name} | {row.get('plans')} | {row.get('closed')} | {row.get('pending')} | "
            f"{row.get('wins')}/{row.get('losses_or_flat')} | "
            f"{'n/a' if win_rate is None else round(float(win_rate) * 100, 1)}% | {row.get('paper_pnl_usd')} |"
        )
    lines.extend(
        [
            "",
            "## City Performance",
            "",
            "| City | Plans | Closed | Pending | W/L | PnL |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for name, row in (summary.get("performance_by_city") or {}).items():
        lines.append(
            f"| {name} | {row.get('plans')} | {row.get('closed')} | {row.get('pending')} | "
            f"{row.get('wins')}/{row.get('losses_or_flat')} | {row.get('paper_pnl_usd')} |"
        )
    lines.extend(
        [
            "",
            "## Plan Closeouts",
            "",
            "| Status | Strategy | City | Side | Bucket | Entry | Current | Exit | PnL | Reason |",
            "|---|---|---|---|---:|---:|---:|---:|---:|---|",
        ]
    )
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('exit_status')} | {row.get('strategy')} | {row.get('city')}/{row.get('icao')} ({row.get('region')}) | "
            f"{row.get('side')} | {row.get('bucket_c')} {row.get('market_unit') or ''} | "
            f"{row.get('entry_price')} | {row.get('current_price')} | {row.get('exit_price')} | "
            f"{row.get('paper_pnl_usd')} | {row.get('exit_reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_bucket_flip_exit_monitor(
    *,
    plans_jsonl: Path = PLANS_JSONL,
    quote_snapshots_jsonl: Path = QUOTE_SNAPSHOTS_JSONL,
    connection_quote_cache_json: Path = CONNECTION_QUOTE_CACHE_JSON,
    topology_json: Path = TOPOLOGY_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    fast_mode: bool = True,
) -> Dict[str, Any]:
    payload = build_payload(
        plans_jsonl=plans_jsonl,
        quote_snapshots_jsonl=quote_snapshots_jsonl,
        connection_quote_cache_json=connection_quote_cache_json,
        topology_json=topology_json,
        previous_output_json=output_json,
        fast_mode=fast_mode,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") if isinstance(payload.get("rows"), list) else [],
        [
            "exit_status",
            "strategy",
            "strategy_family",
            "upper_no_band",
            "region",
            "icao",
            "city",
            "local_date",
            "side",
            "bucket_c",
            "market_unit",
            "entry_price",
            "current_price",
            "target_exit_price",
            "stop_price",
            "exit_price",
            "paper_pnl_usd",
            "paper_return_pct",
            "exit_reason",
        ],
    )
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="rescore all plans against the full quote snapshot journal")
    args = parser.parse_args()
    payload = run_thermal_core_bucket_flip_exit_monitor(fast_mode=not args.full)
    summary = payload.get("summary") or {}
    runtime = payload.get("runtime") if isinstance(payload.get("runtime"), Mapping) else {}
    print(
        "thermal_core_bucket_flip_exit_monitor "
        f"plans={summary.get('plans')} "
        f"closed={summary.get('closed')} "
        f"pending={summary.get('pending')} "
        f"pnl={summary.get('paper_pnl_usd')} "
        f"fast={runtime.get('fast_mode')} "
        f"rescored={runtime.get('rescored_rows')} "
        f"reused={runtime.get('reused_previous_rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
