#!/usr/bin/env python3
"""Monitor paper-only YES-LP repricing plans for target/stop/timeout exits.

Read-only: this never places orders and never changes live flags.  It turns
the YES-LP idea into auditable paper outcomes instead of unmanaged entries.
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


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PLANS_JSONL = data_file("thermal_core_yes_lp_repricing_plans.jsonl")
QUOTE_SNAPSHOTS_JSONL = data_file("thermal_core_yes_lp_quote_snapshots.jsonl")
CONNECTION_QUOTE_CACHE_JSON = data_file("polymarket_connection_quote_cache.json")
CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
TOPOLOGY_JSON = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_yes_lp_exit_monitor.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_yes_lp_exit_monitor.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_yes_lp_exit_monitor.csv"
FAST_SNAPSHOT_TAIL_LINES = 200_000
FAST_RECHECK_LIMIT = 500

STRATEGY_METADATA = {
    "yes_lp_confirmed_bucket_repricing": {
        "promotion_class": "confirmed_bucket_lag",
        "entry_policy": "confirmed_bucket_lag_yes_lp_repricing",
        "evidence_lane": "yes_lp_exit_monitor",
    },
    "yes_lp_printed_bucket_market_lag_repricing": {
        "promotion_class": "printed_bucket_market_lag",
        "entry_policy": "printed_bucket_market_lag_yes_lp_repricing",
        "evidence_lane": "printed_bucket_market_lag_yes_lp",
    },
    "yes_lp_touch_repricing": {
        "promotion_class": "fast_warm_breakout_touch",
        "entry_policy": "fast_warm_breakout_touch_yes_lp_repricing",
        "evidence_lane": "yes_lp_exit_monitor",
    },
    "yes_lp_ladder_hot_repricing": {
        "promotion_class": "yes_ladder_hot",
        "entry_policy": "yes_ladder_hot_yes_lp_repricing",
        "evidence_lane": "yes_lp_exit_monitor",
    },
}
LABEL_TO_STRATEGY = {
    "confirmed_bucket_lag": "yes_lp_confirmed_bucket_repricing",
    "printed_bucket_market_lag": "yes_lp_printed_bucket_market_lag_repricing",
    "fast_warm_breakout": "yes_lp_touch_repricing",
    "yes_ladder_hot": "yes_lp_ladder_hot_repricing",
}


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
    for line in b"".join(reversed(chunks)).splitlines()[-tail_lines:]:
        yield line.decode("utf-8", errors="ignore")


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def append_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> int:
    rows = [dict(row) for row in rows]
    if not rows:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return len(rows)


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


def extract_bucket(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is not None:
        return parsed
    text = str(value or "")
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    return safe_float(match.group(0)) if match else None


def snapshot_token(row: Mapping[str, Any]) -> str:
    return str(row.get("yes_token_id") or row.get("token_id") or "").strip()


def plan_token(row: Mapping[str, Any]) -> str:
    direct = snapshot_token(row)
    if direct:
        return direct
    key = str(row.get("plan_key") or "")
    parts = key.split("|")
    return parts[-1].strip() if parts else ""


def plan_metadata(plan: Mapping[str, Any]) -> Dict[str, Any]:
    strategy = str(plan.get("strategy") or "")
    if strategy not in STRATEGY_METADATA:
        strategy = LABEL_TO_STRATEGY.get(str(plan.get("thermal_core_label") or ""), strategy)
    metadata = STRATEGY_METADATA.get(strategy, {})
    known_yes_lp = bool(metadata)
    return {
        "strategy": strategy or plan.get("strategy"),
        "promotion_class": plan.get("promotion_class") or metadata.get("promotion_class"),
        "entry_policy": plan.get("entry_policy") or metadata.get("entry_policy"),
        "evidence_lane": plan.get("evidence_lane") or metadata.get("evidence_lane"),
        "requires_exit_proof": (
            plan.get("requires_exit_proof")
            if plan.get("requires_exit_proof") is not None
            else (True if known_yes_lp else None)
        ),
        "hold_to_settlement_allowed": (
            plan.get("hold_to_settlement_allowed")
            if plan.get("hold_to_settlement_allowed") is not None
            else (False if known_yes_lp else None)
        ),
        "never_hold_to_settlement": (
            plan.get("never_hold_to_settlement")
            if plan.get("never_hold_to_settlement") is not None
            else (True if known_yes_lp else None)
        ),
    }


def build_quote_snapshots(corridor_rows: Iterable[Mapping[str, Any]], *, generated_at_utc: str) -> list[Dict[str, Any]]:
    snapshots: list[Dict[str, Any]] = []
    for row in corridor_rows:
        if str(row.get("side") or "").strip().upper() != "YES":
            continue
        key = normalized_key(row)
        price = yes_price(row)
        if not all(key) or price is None:
            continue
        snapshots.append(
            {
                "timestamp_utc": generated_at_utc,
                "quote_key": "|".join(key),
                "icao": key[0],
                "local_date": key[1],
                "bucket_c": safe_float(row.get("bucket_c")),
                "side": "YES",
                "yes_price": price,
                "yes_token_id": row.get("yes_token_id"),
                "thermal_core_label": row.get("thermal_core_label"),
                "quote_status": row.get("quote_status"),
                "quote_source": row.get("quote_source") or row.get("source"),
                "corridor_decision": row.get("thermal_core_corridor_decision"),
                "corridor_permission": row.get("thermal_core_corridor_permission"),
                "polymarket_url": row.get("polymarket_url"),
                "source": "thermal_core_yes_lp_exit_monitor_quote_snapshot",
            }
        )
    return snapshots


def build_topology_quote_snapshots(topology_rows: Iterable[Mapping[str, Any]], *, generated_at_utc: str) -> list[Dict[str, Any]]:
    snapshots: list[Dict[str, Any]] = []
    for event in topology_rows:
        icao = str(event.get("icao") or "").upper()
        local_date = str(event.get("local_date") or "")
        if not icao or not local_date:
            continue
        for child in event.get("child_markets") or []:
            if not isinstance(child, Mapping):
                continue
            price = safe_float(child.get("yes_price"))
            bucket = extract_bucket(child.get("bucket_c") or child.get("label") or child.get("raw_title") or child.get("question") or child.get("slug"))
            if price is None or bucket is None:
                continue
            key = (icao, local_date, str(int(round(bucket))))
            snapshots.append(
                {
                    "timestamp_utc": generated_at_utc,
                    "quote_key": "|".join(key),
                    "icao": icao,
                    "city": event.get("city"),
                    "local_date": local_date,
                    "bucket_c": bucket,
                    "side": "YES",
                    "yes_price": price,
                    "yes_token_id": child.get("yes_token_id"),
                    "condition_id": child.get("condition_id"),
                    "market_slug": child.get("slug"),
                    "market_unit": child.get("unit") or event.get("unit"),
                    "quote_status": "ok" if child.get("active") else "inactive",
                    "quote_source": "polymarket_weather_topology_watchdog",
                    "accepting_orders": child.get("accepting_orders"),
                    "closed": child.get("closed"),
                    "polymarket_url": event.get("event_slug") or event.get("slug"),
                    "source": "thermal_core_yes_lp_exit_monitor_topology_snapshot",
                }
            )
    return snapshots


def build_connection_quote_snapshots(cache_rows: Iterable[Mapping[str, Any]], *, generated_at_utc: str) -> list[Dict[str, Any]]:
    snapshots: list[Dict[str, Any]] = []
    for row in cache_rows:
        if str(row.get("side") or "").strip().upper() != "YES":
            continue
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        price = safe_float(row.get("price"), safe_float(row.get("yes_price")))
        bucket = extract_bucket(row.get("bucket_c"))
        if price is None or bucket is None or not icao or not local_date:
            continue
        key = (icao, local_date, str(int(round(bucket))))
        snapshots.append(
            {
                "timestamp_utc": generated_at_utc,
                "quote_key": "|".join(key),
                "icao": icao,
                "city": row.get("city"),
                "local_date": local_date,
                "bucket_c": bucket,
                "side": "YES",
                "yes_price": price,
                "yes_token_id": row.get("yes_token_id") or row.get("token_id"),
                "condition_id": row.get("condition_id"),
                "market_slug": row.get("market_slug"),
                "market_unit": row.get("market_unit"),
                "quote_status": "ok",
                "quote_source": "polymarket_connection_hub",
                "accepting_orders": row.get("accepting_orders"),
                "closed": row.get("closed"),
                "polymarket_url": row.get("event_url"),
                "source": "thermal_core_yes_lp_exit_monitor_connection_snapshot",
            }
        )
    return snapshots


def build_quote_index(corridor_rows: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    index: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in corridor_rows:
        if str(row.get("side") or "").strip().upper() != "YES":
            continue
        key = normalized_key(row)
        if key[0] and key[1] and key[2] and key not in index:
            item = dict(row)
            item.setdefault("quote_match_source", "current_corridor")
            index[key] = item
    return index


def build_snapshot_index(snapshot_rows: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str, str], list[Mapping[str, Any]]]:
    index: dict[tuple[str, str, str], list[Mapping[str, Any]]] = {}
    for row in snapshot_rows:
        if str(row.get("side") or "").strip().upper() != "YES":
            continue
        key = normalized_key(row)
        if not all(key):
            continue
        index.setdefault(key, []).append(row)
    for key, rows in index.items():
        rows.sort(key=lambda item: parse_dt(item.get("timestamp_utc")) or datetime.min.replace(tzinfo=timezone.utc))
    return index


def build_snapshot_index_from_jsonl(
    path: Path,
    *,
    wanted_keys: set[tuple[str, str, str]],
    tail_lines: int | None = None,
) -> tuple[dict[tuple[str, str, str], list[Mapping[str, Any]]], int]:
    index: dict[tuple[str, str, str], list[Mapping[str, Any]]] = {}
    total_rows = 0
    if not path.exists():
        return index, total_rows
    for line in iter_jsonl_lines(path, tail_lines=tail_lines):
        if not line.strip():
            continue
        total_rows += 1
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, Mapping):
            continue
        if str(row.get("side") or "").strip().upper() != "YES":
            continue
        key = normalized_key(row)
        if not all(key) or key not in wanted_keys:
            continue
        index.setdefault(key, []).append(row)
    for rows in index.values():
        rows.sort(key=lambda item: parse_dt(item.get("timestamp_utc")) or datetime.min.replace(tzinfo=timezone.utc))
    return index, total_rows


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


def snapshot_as_quote(row: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "thermal_core_corridor_price": safe_float(row.get("yes_price")),
        "fresh_yes_price": safe_float(row.get("yes_price")),
        "yes_price": safe_float(row.get("yes_price")),
        "price": safe_float(row.get("yes_price")),
        "quote_status": row.get("quote_status"),
        "quote_match_source": "quote_snapshot_journal",
        "quote_snapshot_timestamp_utc": row.get("timestamp_utc"),
        "quote_source": row.get("quote_source") or row.get("source"),
        "yes_token_id": row.get("yes_token_id"),
        "polymarket_url": row.get("polymarket_url"),
    }


def current_as_quote(row: Mapping[str, Any], *, generated_dt: datetime) -> Dict[str, Any]:
    item = dict(row)
    item.setdefault("quote_match_source", "current_corridor")
    item.setdefault("quote_snapshot_timestamp_utc", generated_dt.isoformat())
    return item


def resolve_quote_sequence(
    plan: Mapping[str, Any],
    quote_index: Mapping[tuple[str, str, str], Mapping[str, Any]],
    snapshot_index: Mapping[tuple[str, str, str], Sequence[Mapping[str, Any]]],
    *,
    generated_dt: datetime,
) -> list[Mapping[str, Any]]:
    key = normalized_key(plan)
    current = quote_index.get(key)
    wanted_token = plan_token(plan)
    created = parse_dt(plan.get("timestamp_utc"))
    snapshots = list(snapshot_index.get(key) or [])
    if wanted_token:
        token_matches = [row for row in snapshots if snapshot_token(row) == wanted_token]
        if token_matches:
            snapshots = token_matches
    if created is not None:
        snapshots = [row for row in snapshots if (parse_dt(row.get("timestamp_utc")) or datetime.min.replace(tzinfo=timezone.utc)) >= created]
    quotes = [snapshot_as_quote(row) for row in snapshots]
    if current is not None and (not wanted_token or snapshot_token(current) in {"", wanted_token}):
        quotes.append(current_as_quote(current, generated_dt=generated_dt))
    quotes.sort(
        key=lambda item: parse_dt(item.get("quote_snapshot_timestamp_utc"))
        or parse_dt(item.get("timestamp_utc"))
        or generated_dt
    )
    return quotes


def classify_exit(plan: Mapping[str, Any], quote_rows: Sequence[Mapping[str, Any]], *, generated_dt: datetime) -> Dict[str, Any]:
    entry = safe_float(plan.get("entry_price"))
    target = safe_float(plan.get("target_exit_price"))
    stop = safe_float(plan.get("stop_price"))
    max_hold = safe_float(plan.get("max_hold_minutes"), 0.0) or 0.0
    created = parse_dt(plan.get("timestamp_utc"))

    deadline = created + timedelta(minutes=max_hold) if created is not None and max_hold > 0 else None
    timed_out = deadline is not None and generated_dt >= deadline
    status = "pending"
    exit_reason = "waiting_for_target_stop_or_timeout"
    exit_price = None
    exit_quote: Optional[Mapping[str, Any]] = None
    latest_quote = quote_rows[-1] if quote_rows else None
    current = yes_price(latest_quote or {}) if latest_quote is not None else None

    for quote_row in quote_rows:
        quote_dt = (
            parse_dt(quote_row.get("quote_snapshot_timestamp_utc"))
            or parse_dt(quote_row.get("timestamp_utc"))
            or generated_dt
        )
        quote_price = yes_price(quote_row)
        if quote_price is None:
            continue
        if deadline is not None and quote_dt >= deadline:
            status = "timeout"
            exit_reason = f"max_hold_minutes elapsed at current_yes_price {quote_price:.3f}"
            exit_price = quote_price
            exit_quote = quote_row
            break
        if target is not None and quote_price >= target:
            status = "target_hit"
            exit_reason = f"sequence_yes_price {quote_price:.3f} >= target {target:.3f}"
            exit_price = quote_price
            exit_quote = quote_row
            break
        if stop is not None and quote_price <= stop:
            status = "stop_hit"
            exit_reason = f"sequence_yes_price {quote_price:.3f} <= stop {stop:.3f}"
            exit_price = quote_price
            exit_quote = quote_row
            break

    if not quote_rows or current is None:
        status = "pending_timeout_quote_missing" if timed_out else "pending_quote_missing"
        exit_reason = "current_yes_quote_missing"
        exit_price = None
        exit_quote = None
    elif status == "pending" and timed_out:
        status = "timeout"
        exit_reason = f"max_hold_minutes elapsed at current_yes_price {current:.3f}"
        exit_price = current
        exit_quote = latest_quote

    is_closed = status in {"target_hit", "stop_hit", "timeout"}
    quote_snapshot_dt = parse_dt((exit_quote or latest_quote or {}).get("quote_snapshot_timestamp_utc"))
    quote_age_min = None
    if quote_snapshot_dt is not None:
        quote_age_min = round(max(0.0, (generated_dt - quote_snapshot_dt).total_seconds() / 60.0), 2)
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
        "quote_found": bool(quote_rows),
        "quote_match_source": (exit_quote or latest_quote or {}).get("quote_match_source"),
        "quote_snapshot_timestamp_utc": (exit_quote or latest_quote or {}).get("quote_snapshot_timestamp_utc"),
        "quote_snapshot_age_min": quote_age_min,
        "quote_sequence_points": len(quote_rows),
        "exit_evaluation_mode": "sequence_first_event",
    }


def monitor_row(
    plan: Mapping[str, Any],
    quote_index: Mapping[tuple[str, str, str], Mapping[str, Any]],
    snapshot_index: Mapping[tuple[str, str, str], Sequence[Mapping[str, Any]]],
    *,
    generated_dt: datetime,
) -> Dict[str, Any]:
    quotes = resolve_quote_sequence(plan, quote_index, snapshot_index, generated_dt=generated_dt)
    exit_info = classify_exit(plan, quotes, generated_dt=generated_dt)
    metadata = plan_metadata(plan)
    return {
        "plan_key": plan.get("plan_key"),
        "timestamp_utc": plan.get("timestamp_utc"),
        "strategy": metadata.get("strategy"),
        "promotion_class": metadata.get("promotion_class"),
        "entry_policy": metadata.get("entry_policy"),
        "evidence_lane": metadata.get("evidence_lane"),
        "requires_exit_proof": metadata.get("requires_exit_proof"),
        "hold_to_settlement_allowed": metadata.get("hold_to_settlement_allowed"),
        "never_hold_to_settlement": metadata.get("never_hold_to_settlement"),
        "permission": plan.get("permission"),
        "thermal_core_label": plan.get("thermal_core_label"),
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
        "yes_token_id": plan_token(plan),
        "polymarket_url": plan.get("polymarket_url"),
        **exit_info,
    }


def build_payload(
    *,
    plans_jsonl: Path = PLANS_JSONL,
    quote_snapshots_jsonl: Path = QUOTE_SNAPSHOTS_JSONL,
    corridor_json: Path = CORRIDOR_JSON,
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
    corridor = read_json(corridor_json, {})
    use_connection_cache = connection_quote_cache_json != CONNECTION_QUOTE_CACHE_JSON or topology_json == TOPOLOGY_JSON
    connection_cache = read_json(connection_quote_cache_json, {}) if use_connection_cache else {}
    topology = read_json(topology_json, {})
    corridor_rows = rows_from_payload(corridor if isinstance(corridor, Mapping) else {})
    connection_rows = rows_from_payload(connection_cache if isinstance(connection_cache, Mapping) else {})
    topology_rows = rows_from_payload(topology if isinstance(topology, Mapping) else {})
    snapshots_appended = 0
    if append_quote_snapshots_enabled:
        snapshots = build_quote_snapshots(corridor_rows, generated_at_utc=generated)
        topology_snapshots = build_connection_quote_snapshots(connection_rows, generated_at_utc=generated)
        if not topology_snapshots:
            topology_snapshots = build_topology_quote_snapshots(topology_rows, generated_at_utc=generated)
        snapshots_appended = append_jsonl(quote_snapshots_jsonl, snapshots + topology_snapshots)
    quote_index = build_quote_index(corridor_rows)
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
    wanted_keys = {normalized_key(plan) for plan in monitor_plans}
    wanted_keys = {key for key in wanted_keys if all(key)}
    snapshot_index, snapshot_rows_count = build_snapshot_index_from_jsonl(
        quote_snapshots_jsonl,
        wanted_keys=wanted_keys,
        tail_lines=fast_snapshot_tail_lines if fast_mode else None,
    )
    rescored_rows = [monitor_row(plan, quote_index, snapshot_index, generated_dt=generated_dt) for plan in monitor_plans]
    rows = [*reused_rows, *rescored_rows]
    summary = summarize(
        rows,
        corridor_rows,
        snapshots_appended=snapshots_appended,
        snapshot_rows=snapshot_rows_count,
        topology_quote_rows=sum(len(row.get("child_markets") or []) for row in topology_rows),
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_yes_lp_exit_monitor",
        "read_only": True,
        "source_paths": {
            "plans_jsonl": str(plans_jsonl),
            "quote_snapshots_jsonl": str(quote_snapshots_jsonl),
            "thermal_core_live_corridor": str(corridor_json),
            "polymarket_connection_quote_cache": str(connection_quote_cache_json),
            "polymarket_weather_topology_watchdog": str(topology_json),
        },
        "summary": summary,
        "runtime": {
            "fast_mode": fast_mode,
            "fast_snapshot_tail_lines": fast_snapshot_tail_lines if fast_mode else None,
            "fast_recheck_limit": fast_recheck_limit if fast_mode else None,
            "reused_previous_rows": len(reused_rows),
            "rescored_rows": len(rescored_rows),
        },
        "rows": rows,
    }


def summarize(
    rows: Sequence[Mapping[str, Any]],
    corridor_rows: Sequence[Mapping[str, Any]],
    *,
    snapshots_appended: int = 0,
    snapshot_rows: int = 0,
    topology_quote_rows: int = 0,
) -> Dict[str, Any]:
    by_status = Counter(str(row.get("exit_status") or "unknown") for row in rows)
    by_strategy = Counter(str(row.get("strategy") or "unknown") for row in rows)
    by_promotion_class = Counter(str(row.get("promotion_class") or "unknown") for row in rows)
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
        "by_promotion_class": dict(by_promotion_class),
        "corridor_yes_quote_rows": sum(1 for row in corridor_rows if str(row.get("side") or "").strip().upper() == "YES"),
        "quote_snapshot_rows": snapshot_rows,
        "quote_snapshots_appended": snapshots_appended,
        "topology_quote_rows": topology_quote_rows,
        "quote_snapshot_matches": sum(1 for row in rows if row.get("quote_match_source") == "quote_snapshot_journal"),
        "current_corridor_matches": sum(1 for row in rows if row.get("quote_match_source") == "current_corridor"),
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


def run_thermal_core_yes_lp_exit_monitor(
    *,
    plans_jsonl: Path = PLANS_JSONL,
    quote_snapshots_jsonl: Path = QUOTE_SNAPSHOTS_JSONL,
    corridor_json: Path = CORRIDOR_JSON,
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
        corridor_json=corridor_json,
        connection_quote_cache_json=connection_quote_cache_json,
        topology_json=topology_json,
        previous_output_json=output_json,
        fast_mode=fast_mode,
    )
    persist_payload(payload, output_json=output_json, output_md=output_md, output_csv=output_csv)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="rescore all plans against the full quote snapshot journal")
    args = parser.parse_args()
    payload = run_thermal_core_yes_lp_exit_monitor(fast_mode=not args.full)
    summary = payload.get("summary") or {}
    runtime = payload.get("runtime") if isinstance(payload.get("runtime"), Mapping) else {}
    print(
        "thermal_core_yes_lp_exit_monitor "
        f"plans={summary.get('plans')} "
        f"closed={summary.get('closed')} "
        f"pending={summary.get('pending')} "
        f"wins={summary.get('wins')} "
        f"fast={runtime.get('fast_mode')} "
        f"rescored={runtime.get('rescored_rows')} "
        f"reused={runtime.get('reused_previous_rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
