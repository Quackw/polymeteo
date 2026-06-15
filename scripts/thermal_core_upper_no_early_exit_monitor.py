#!/usr/bin/env python3
"""Close out upper-bucket NO early shadow entries with target/stop/timeout.

Read-only: this never places orders and never changes live flags.  It proves
whether cheap upper-bucket NO lags can be exited before any micro-live review.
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
EARLY_ORDERS_JSONL = data_file("thermal_core_upper_no_early_orders.jsonl")
QUOTE_SNAPSHOTS_JSONL = data_file("thermal_core_upper_no_early_quote_snapshots.jsonl")
CONNECTION_QUOTE_CACHE_JSON = data_file("polymarket_connection_quote_cache.json")
CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
TOPOLOGY_JSON = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_upper_no_early_exit_monitor.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_upper_no_early_exit_monitor.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_upper_no_early_exit_monitor.csv"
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


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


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
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def yes_price(row: Mapping[str, Any]) -> Optional[float]:
    return safe_float(
        row.get("thermal_core_corridor_yes_price"),
        safe_float(row.get("fresh_yes_price"), safe_float(row.get("yes_price"))),
    )


def no_price(row: Mapping[str, Any]) -> Optional[float]:
    direct = safe_float(
        row.get("thermal_core_corridor_price"),
        safe_float(row.get("fresh_no_price"), safe_float(row.get("no_price"), safe_float(row.get("price")))),
    )
    if direct is not None:
        return direct
    yes = yes_price(row)
    if yes is None:
        return None
    return round(max(0.0, min(1.0, 1.0 - yes)), 6)


def normalized_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    bucket = safe_float(row.get("bucket_c"))
    bucket_key = "" if bucket is None else str(int(round(bucket)))
    return (str(row.get("icao") or "").upper(), str(row.get("local_date") or ""), bucket_key)


def extract_bucket(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is not None:
        return parsed
    match = re.search(r"-?\d+(?:\.\d+)?", str(value or ""))
    return safe_float(match.group(0)) if match else None


def snapshot_token(row: Mapping[str, Any]) -> str:
    return str(row.get("no_token_id") or row.get("token_id") or row.get("yes_token_id") or "").strip()


def build_corridor_quote_snapshots(
    corridor_rows: Iterable[Mapping[str, Any]], *, generated_at_utc: str
) -> list[Dict[str, Any]]:
    snapshots: list[Dict[str, Any]] = []
    for row in corridor_rows:
        if str(row.get("side") or "").strip().upper() != "NO":
            continue
        key = normalized_key(row)
        price = no_price(row)
        if not all(key) or price is None:
            continue
        snapshots.append(
            {
                "timestamp_utc": generated_at_utc,
                "quote_key": "|".join(key),
                "icao": key[0],
                "city": row.get("city"),
                "local_date": key[1],
                "bucket_c": safe_float(row.get("bucket_c")),
                "side": "NO",
                "no_price": price,
                "yes_price": yes_price(row),
                "no_token_id": row.get("no_token_id"),
                "yes_token_id": row.get("yes_token_id"),
                "quote_status": row.get("quote_status"),
                "quote_source": row.get("quote_source") or row.get("source") or "thermal_core_live_corridor",
                "corridor_decision": row.get("thermal_core_corridor_decision"),
                "corridor_permission": row.get("thermal_core_corridor_permission"),
                "polymarket_url": row.get("polymarket_url"),
                "source": "thermal_core_upper_no_early_exit_corridor_snapshot",
            }
        )
    return snapshots


def build_topology_quote_snapshots(
    topology_rows: Iterable[Mapping[str, Any]], *, generated_at_utc: str
) -> list[Dict[str, Any]]:
    snapshots: list[Dict[str, Any]] = []
    for event in topology_rows:
        icao = str(event.get("icao") or "").upper()
        local_date = str(event.get("local_date") or "")
        if not icao or not local_date:
            continue
        for child in event.get("child_markets") or []:
            if not isinstance(child, Mapping):
                continue
            yes = safe_float(child.get("yes_price"))
            bucket = extract_bucket(
                child.get("bucket_c") or child.get("label") or child.get("raw_title") or child.get("question") or child.get("slug")
            )
            if yes is None or bucket is None:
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
                    "side": "NO",
                    "no_price": round(max(0.0, min(1.0, 1.0 - yes)), 6),
                    "yes_price": yes,
                    "no_token_id": child.get("no_token_id"),
                    "yes_token_id": child.get("yes_token_id"),
                    "condition_id": child.get("condition_id"),
                    "market_slug": child.get("slug"),
                    "market_unit": child.get("unit") or event.get("unit"),
                    "quote_status": "ok" if child.get("active") else "inactive",
                    "quote_source": "polymarket_weather_topology_watchdog",
                    "accepting_orders": child.get("accepting_orders"),
                    "closed": child.get("closed"),
                    "polymarket_url": event.get("event_slug") or event.get("slug"),
                    "source": "thermal_core_upper_no_early_exit_topology_snapshot",
                }
            )
    return snapshots


def build_connection_quote_snapshots(
    cache_rows: Iterable[Mapping[str, Any]], *, generated_at_utc: str
) -> list[Dict[str, Any]]:
    snapshots: list[Dict[str, Any]] = []
    for row in cache_rows:
        if str(row.get("side") or "").strip().upper() != "NO":
            continue
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        price = safe_float(row.get("price"), safe_float(row.get("no_price")))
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
                "side": "NO",
                "no_price": price,
                "yes_price": safe_float(row.get("yes_price")),
                "no_token_id": row.get("no_token_id") or row.get("token_id"),
                "yes_token_id": row.get("yes_token_id"),
                "condition_id": row.get("condition_id"),
                "market_slug": row.get("market_slug"),
                "market_unit": row.get("market_unit"),
                "quote_status": "ok",
                "quote_source": "polymarket_connection_hub",
                "accepting_orders": row.get("accepting_orders"),
                "closed": row.get("closed"),
                "polymarket_url": row.get("event_url"),
                "source": "thermal_core_upper_no_early_exit_connection_snapshot",
            }
        )
    return snapshots


def build_quote_index(corridor_rows: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    index: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in corridor_rows:
        if str(row.get("side") or "").strip().upper() != "NO":
            continue
        key = normalized_key(row)
        if key[0] and key[1] and key[2] and key not in index:
            item = dict(row)
            item.setdefault("quote_match_source", "current_corridor")
            index[key] = item
    return index


def build_snapshot_index(
    rows: Iterable[Mapping[str, Any]],
    *,
    wanted_keys: Optional[set[tuple[str, str, str]]] = None,
) -> dict[tuple[str, str, str], list[Mapping[str, Any]]]:
    index: dict[tuple[str, str, str], list[Mapping[str, Any]]] = {}
    for row in rows:
        if str(row.get("side") or "").strip().upper() != "NO":
            continue
        key = normalized_key(row)
        if not all(key):
            continue
        if wanted_keys is not None and key not in wanted_keys:
            continue
        index.setdefault(key, []).append(row)
    for snapshots in index.values():
        snapshots.sort(key=lambda item: parse_dt(item.get("timestamp_utc")) or datetime.min.replace(tzinfo=timezone.utc))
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
        if str(row.get("side") or "").strip().upper() != "NO":
            continue
        key = normalized_key(row)
        if not all(key) or key not in wanted_keys:
            continue
        index.setdefault(key, []).append(row)
    for snapshots in index.values():
        snapshots.sort(key=lambda item: parse_dt(item.get("timestamp_utc")) or datetime.min.replace(tzinfo=timezone.utc))
    return index, total_rows


def previous_rows_by_order_key(previous_output_json: Path | None) -> dict[str, Mapping[str, Any]]:
    if previous_output_json is None:
        return {}
    payload = read_json(previous_output_json, {})
    if not isinstance(payload, Mapping):
        return {}
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows_from_payload(payload):
        order_key = str(row.get("order_key") or "")
        if order_key:
            out[order_key] = row
    return out


def reusable_previous_row(row: Mapping[str, Any], *, generated_dt: datetime) -> bool:
    if bool(row.get("is_closed")):
        return True
    status = str(row.get("exit_status") or "")
    local_date = str(row.get("local_date") or "")
    if status in {"pending_quote_missing", "pending_timeout_quote_missing"} and local_date and local_date < generated_dt.date().isoformat():
        return True
    return False


def fast_monitor_order_keys(
    orders: Sequence[Mapping[str, Any]],
    previous_by_key: Mapping[str, Mapping[str, Any]],
    *,
    generated_dt: datetime,
    recheck_limit: int,
) -> set[str]:
    candidates: list[Mapping[str, Any]] = []
    for order in orders:
        order_key = str(order.get("early_signal_signature") or "")
        previous = previous_by_key.get(order_key)
        if previous is None or not reusable_previous_row(previous, generated_dt=generated_dt):
            candidates.append(order)
    candidates.sort(key=lambda row: str(row.get("timestamp_utc") or ""), reverse=True)
    return {str(row.get("early_signal_signature") or "") for row in candidates[: max(0, recheck_limit)] if row.get("early_signal_signature")}


def resolve_quote_sequence(
    order: Mapping[str, Any],
    quote_index: Mapping[tuple[str, str, str], Mapping[str, Any]],
    snapshot_index: Mapping[tuple[str, str, str], Sequence[Mapping[str, Any]]],
) -> list[Mapping[str, Any]]:
    key = normalized_key(order)
    created = parse_dt(order.get("timestamp_utc"))
    snapshots = list(snapshot_index.get(key) or [])
    if created is not None:
        snapshots = [
            row
            for row in snapshots
            if (parse_dt(row.get("timestamp_utc")) or datetime.min.replace(tzinfo=timezone.utc)) >= created
        ]
    current = quote_index.get(key)
    if current is not None:
        current_snapshot = dict(current)
        current_snapshot.setdefault("timestamp_utc", datetime.now(timezone.utc).isoformat())
        current_snapshot.setdefault("no_price", no_price(current_snapshot))
        current_snapshot.setdefault("source", "thermal_core_upper_no_early_exit_current_corridor")
        snapshots.append(current_snapshot)
    snapshots.sort(key=lambda item: parse_dt(item.get("timestamp_utc")) or datetime.min.replace(tzinfo=timezone.utc))
    return snapshots


def classify_exit(
    order: Mapping[str, Any],
    quote_sequence: Sequence[Mapping[str, Any]],
    *,
    generated_dt: datetime,
) -> Dict[str, Any]:
    entry = safe_float(order.get("price"))
    target = safe_float(order.get("target_exit_no_price"), 0.70)
    stop = safe_float(order.get("stop_exit_no_price"), 0.08)
    max_hold = safe_float(order.get("timeout_minutes"), 120.0) or 120.0
    created = parse_dt(order.get("timestamp_utc"))
    deadline = created + timedelta(minutes=max_hold) if created is not None and max_hold > 0 else None
    timed_out = deadline is not None and generated_dt >= deadline

    latest = quote_sequence[-1] if quote_sequence else None
    deadline_sequence = [
        quote
        for quote in quote_sequence
        if deadline is None or (parse_dt(quote.get("timestamp_utc")) or datetime.min.replace(tzinfo=timezone.utc)) <= deadline
    ]
    latest_before_deadline = deadline_sequence[-1] if deadline_sequence else None
    trigger: Optional[Mapping[str, Any]] = None
    status = "pending"
    reason = "waiting_for_target_stop_or_timeout"

    for quote in deadline_sequence:
        current = no_price(quote)
        if current is None:
            continue
        if target is not None and current >= target:
            trigger = quote
            status = "target_hit"
            reason = f"no_price {current:.3f} >= target {target:.3f}"
            break
        if stop is not None and current <= stop:
            trigger = quote
            status = "stop_hit"
            reason = f"no_price {current:.3f} <= stop {stop:.3f}"
            break

    if trigger is None and not quote_sequence:
        status = "pending_timeout_quote_missing" if timed_out else "pending_quote_missing"
        reason = "NO quote missing after early entry"
    elif trigger is None and timed_out:
        if latest_before_deadline is None:
            status = "pending_timeout_quote_missing"
            reason = "NO quote missing before timeout deadline"
        else:
            trigger = latest_before_deadline
            status = "timeout"
            current = no_price(trigger or {})
            reason = f"timeout_minutes elapsed at no_price {current:.3f}" if current is not None else "timeout_minutes elapsed"

    exit_quote = trigger if trigger is not None else latest
    current_no = no_price(latest or {}) if latest is not None else None
    exit_price = no_price(exit_quote or {}) if exit_quote is not None else None
    is_closed = status in {"target_hit", "stop_hit", "timeout"}
    shares = safe_float(order.get("simulated_shares"))
    paper_pnl = None
    paper_return_pct = None
    if is_closed and entry is not None and exit_price is not None:
        paper_pnl = round((exit_price - entry) * (shares or 0.0), 4)
        if entry > 0:
            paper_return_pct = round(((exit_price - entry) / entry) * 100.0, 2)

    quote_dt = parse_dt((latest or {}).get("timestamp_utc"))
    quote_age_min = round(max(0.0, (generated_dt - quote_dt).total_seconds() / 60.0), 2) if quote_dt else None
    return {
        "exit_status": status,
        "exit_reason": reason,
        "is_closed": is_closed,
        "current_no_price": current_no,
        "exit_price": exit_price if is_closed else None,
        "exit_timestamp_utc": (exit_quote or {}).get("timestamp_utc") if is_closed else None,
        "deadline_utc": deadline.isoformat() if deadline is not None else None,
        "paper_pnl_usd": paper_pnl,
        "paper_return_pct": paper_return_pct,
        "quote_found": latest is not None,
        "quote_match_source": "quote_snapshot_journal" if latest is not None else None,
        "quote_snapshot_timestamp_utc": (latest or {}).get("timestamp_utc") if latest is not None else None,
        "quote_snapshot_age_min": quote_age_min,
        "quote_sequence_count": len(quote_sequence),
        "deadline_quote_sequence_count": len(deadline_sequence),
        "exit_deadline_strict": True,
    }


def monitor_row(
    order: Mapping[str, Any],
    quote_index: Mapping[tuple[str, str, str], Mapping[str, Any]],
    snapshot_index: Mapping[tuple[str, str, str], Sequence[Mapping[str, Any]]],
    *,
    generated_dt: datetime,
) -> Dict[str, Any]:
    quotes = resolve_quote_sequence(order, quote_index, snapshot_index)
    exit_info = classify_exit(order, quotes, generated_dt=generated_dt)
    return {
        "order_key": order.get("early_signal_signature"),
        "timestamp_utc": order.get("timestamp_utc"),
        "strategy": "upper_bucket_NO_lag_early",
        "entry_policy": order.get("entry_policy"),
        "exit_policy": order.get("exit_policy"),
        "thermal_core_label": order.get("thermal_core_label"),
        "icao": str(order.get("icao") or "").upper(),
        "city": order.get("city"),
        "local_date": order.get("local_date"),
        "side": "NO",
        "bucket_c": safe_float(order.get("bucket_c")),
        "bucket_display": order.get("bucket_display"),
        "market_unit": order.get("market_unit"),
        "entry_price": safe_float(order.get("price")),
        "target_exit_price": safe_float(order.get("target_exit_no_price")),
        "stop_price": safe_float(order.get("stop_exit_no_price")),
        "timeout_minutes": safe_float(order.get("timeout_minutes")),
        "stake_usd": safe_float(order.get("stake_usd")),
        "simulated_shares": safe_float(order.get("simulated_shares")),
        "polymarket_url": order.get("polymarket_url"),
        **exit_info,
    }


def summarize(
    rows: Sequence[Mapping[str, Any]],
    *,
    snapshots_appended: int,
    snapshot_rows: int,
    corridor_rows: Sequence[Mapping[str, Any]],
    topology_rows: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    by_status = Counter(str(row.get("exit_status") or "unknown") for row in rows)
    by_label = Counter(str(row.get("thermal_core_label") or "unknown") for row in rows)
    closed = [row for row in rows if row.get("is_closed")]
    wins = [row for row in closed if (safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0) > 0]
    losses = [row for row in closed if (safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0) <= 0]
    cities = {str(row.get("icao") or "").upper() for row in rows if row.get("icao")}
    return {
        "early_orders": len(rows),
        "closed": len(closed),
        "pending": len(rows) - len(closed),
        "wins": len(wins),
        "losses_or_flat": len(losses),
        "win_rate_closed": round(len(wins) / len(closed), 4) if closed else None,
        "paper_pnl_usd": round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4),
        "city_count": len(cities),
        "by_exit_status": dict(by_status),
        "by_label": dict(by_label),
        "target_hits": by_status.get("target_hit", 0),
        "stop_hits": by_status.get("stop_hit", 0),
        "timeout_exits": by_status.get("timeout", 0),
        "missing_quote_rows": by_status.get("pending_quote_missing", 0) + by_status.get("pending_timeout_quote_missing", 0),
        "quote_snapshot_rows": snapshot_rows,
        "quote_snapshots_appended": snapshots_appended,
        "corridor_no_quote_rows": sum(1 for row in corridor_rows if str(row.get("side") or "").strip().upper() == "NO"),
        "topology_quote_rows": sum(len(row.get("child_markets") or []) for row in topology_rows),
    }


def build_payload(
    *,
    early_orders_jsonl: Path = EARLY_ORDERS_JSONL,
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
    early_orders = read_jsonl(early_orders_jsonl)
    corridor = read_json(corridor_json, {})
    use_connection_cache = connection_quote_cache_json != CONNECTION_QUOTE_CACHE_JSON or topology_json == TOPOLOGY_JSON
    connection_cache = read_json(connection_quote_cache_json, {}) if use_connection_cache else {}
    topology = read_json(topology_json, {})
    corridor_rows = rows_from_payload(corridor if isinstance(corridor, Mapping) else {})
    connection_rows = rows_from_payload(connection_cache if isinstance(connection_cache, Mapping) else {})
    topology_rows = rows_from_payload(topology if isinstance(topology, Mapping) else {})
    snapshots_appended = 0
    if append_quote_snapshots_enabled:
        snapshots = build_corridor_quote_snapshots(corridor_rows, generated_at_utc=generated)
        connection_snapshots = build_connection_quote_snapshots(connection_rows, generated_at_utc=generated)
        snapshots += connection_snapshots or build_topology_quote_snapshots(topology_rows, generated_at_utc=generated)
        snapshots_appended = append_jsonl(quote_snapshots_jsonl, snapshots)
    quote_index = build_quote_index(corridor_rows)
    previous_by_key = previous_rows_by_order_key(previous_output_json)
    monitor_keys = (
        fast_monitor_order_keys(
            early_orders,
            previous_by_key,
            generated_dt=generated_dt,
            recheck_limit=fast_recheck_limit,
        )
        if fast_mode
        else {str(row.get("early_signal_signature") or "") for row in early_orders}
    )
    reused_rows = [
        dict(previous_by_key[str(row.get("early_signal_signature") or "")])
        for row in early_orders
        if fast_mode
        and str(row.get("early_signal_signature") or "") not in monitor_keys
        and str(row.get("early_signal_signature") or "") in previous_by_key
    ]
    monitor_orders = [row for row in early_orders if str(row.get("early_signal_signature") or "") in monitor_keys]
    wanted_keys = {normalized_key(order) for order in monitor_orders}
    wanted_keys = {key for key in wanted_keys if all(key)}
    snapshot_index, snapshot_rows_count = build_snapshot_index_from_jsonl(
        quote_snapshots_jsonl,
        wanted_keys=wanted_keys,
        tail_lines=fast_snapshot_tail_lines if fast_mode else None,
    )
    rescored_rows = [monitor_row(order, quote_index, snapshot_index, generated_dt=generated_dt) for order in monitor_orders]
    rows = [*reused_rows, *rescored_rows]
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_upper_no_early_exit_monitor",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "source_paths": {
            "early_orders_jsonl": str(early_orders_jsonl),
            "quote_snapshots_jsonl": str(quote_snapshots_jsonl),
            "thermal_core_live_corridor": str(corridor_json),
            "polymarket_connection_quote_cache": str(connection_quote_cache_json),
            "polymarket_weather_topology_watchdog": str(topology_json),
        },
        "policy": {
            "strategy": "upper_bucket_NO_lag_early",
            "entry_source": "thermal_core_upper_no_early_executor",
            "live_promotion_requires_operator_review": True,
            "orders_placed": False,
            "live_flags_changed": False,
        },
        "summary": summarize(
            rows,
            snapshots_appended=snapshots_appended,
            snapshot_rows=snapshot_rows_count,
            corridor_rows=corridor_rows,
            topology_rows=topology_rows,
        ),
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


def run_thermal_core_upper_no_early_exit_monitor(
    *,
    early_orders_jsonl: Path = EARLY_ORDERS_JSONL,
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
        early_orders_jsonl=early_orders_jsonl,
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
    parser.add_argument("--full", action="store_true", help="rescore all orders against the full quote snapshot journal")
    args = parser.parse_args()
    payload = run_thermal_core_upper_no_early_exit_monitor(fast_mode=not args.full)
    summary = payload.get("summary") or {}
    runtime = payload.get("runtime") if isinstance(payload.get("runtime"), Mapping) else {}
    print(
        "thermal_core_upper_no_early_exit_monitor "
        f"orders={summary.get('early_orders')} "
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
