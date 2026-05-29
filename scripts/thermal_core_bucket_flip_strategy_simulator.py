#!/usr/bin/env python3
"""Create paper strategy plans from bucket-flip watch rows.

Read-only: no orders and no live flags.  This turns bucket-flip watch signals
into auditable paper plans so YES-on-printed-bucket and NO-on-upper-neighbor can
build separate performance histories across every city.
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

from project_paths import BASE_DIR, data_file  # noqa: E402
from scripts.thermal_core_bucket_flip_watch import parse_bucket_label, safe_float  # noqa: E402
from scripts.thermal_core_bucket_flip_reporting import city_key, counter_dict, region_for_icao  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
INPUT_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_watch.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_strategy_simulator.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_bucket_flip_strategy_simulator.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_bucket_flip_strategy_simulator.csv"
SCOREBOARD_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_strategy_scoreboard.json"
PLANS_JSONL = data_file("thermal_core_bucket_flip_strategy_plans.jsonl")
SIGNAL_JOURNAL_JSONL = data_file("thermal_core_bucket_flip_signal_journal.jsonl")
MISSED_ENTRY_JOURNAL_JSONL = data_file("thermal_core_bucket_flip_missed_entry_journal.jsonl")

DEFAULT_STAKE_USD = 1.0
MIN_ENTRY_PRICE = 0.01
MAX_YES_ENTRY_PRICE = 0.85
BUSAN_PRINTED_YES_SNIPER_MAX_ENTRY_PRICE = 0.08
NEIGHBOR_FLIP_MAX_TARGET_YES = 0.65
NEIGHBOR_FLIP_MIN_FALSE_LEADER_YES = 0.30
NEIGHBOR_FLIP_MIN_FALSE_LEADER_EDGE = 0.15
MIN_UPPER_YES_PRICE = 0.08
MIN_UPPER_NO_SPLIT_ENTRY_PRICE = 0.10
UPPER_NO_COMPRESSION_MAX_ENTRY_PRICE = 0.35
UPPER_NO_REVERSAL_MAX_ENTRY_PRICE = 0.80
MAX_HOLD_MINUTES = 90
UPPER_NO_COMPRESSION_MAX_HOLD_MINUTES = 45
UPPER_NO_REVERSAL_MAX_HOLD_MINUTES = 60
PLAN_SLOT_MINUTES = 15
PRICE_BAND = 0.025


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


def rows_from_payload(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, Mapping)]
    return []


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


def slot_utc(timestamp_utc: str) -> str:
    parsed = parse_dt(timestamp_utc) or datetime.now(timezone.utc)
    minute = (parsed.minute // PLAN_SLOT_MINUTES) * PLAN_SLOT_MINUTES
    return parsed.replace(minute=minute, second=0, microsecond=0).isoformat()


def price_band(price: Optional[float]) -> str:
    if price is None:
        return "na"
    return f"{round(math.floor(price / PRICE_BAND + 0.5) * PRICE_BAND, 4):.4f}"


def bucket_from_label(value: Any) -> Optional[int]:
    parsed = parse_bucket_label(value)
    if not parsed:
        return None
    low = parsed.get("low")
    high = parsed.get("high")
    if low is not None:
        return int(low)
    if high is not None:
        return int(high)
    return None


def existing_keys(path: Path) -> set[str]:
    return {
        str(row.get("plan_key") or row.get("signal_journal_key") or row.get("missed_entry_key") or "")
        for row in read_jsonl(path)
    }


def signal_journal_key(row: Mapping[str, Any], *, generated_at_utc: str) -> str:
    return "|".join(
        [
            slot_utc(generated_at_utc),
            str(row.get("action") or ""),
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
            str(row.get("actual_market_bucket") or ""),
            price_band(safe_float(row.get("printed_yes"))),
            price_band(safe_float(row.get("upper_yes"))),
        ]
    )


def plan_key(row: Mapping[str, Any], *, strategy: str, side: str, bucket: Optional[int], entry_price: Optional[float], generated_at_utc: str) -> str:
    return "|".join(
        [
            slot_utc(generated_at_utc),
            strategy,
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
            side,
            str(bucket or ""),
            price_band(entry_price),
        ]
    )


def build_signal_journal_rows(rows: Sequence[Mapping[str, Any]], *, generated_at_utc: str) -> list[Dict[str, Any]]:
    output: list[Dict[str, Any]] = []
    for row in rows:
        output.append(
            {
                "signal_journal_key": signal_journal_key(row, generated_at_utc=generated_at_utc),
                "timestamp_utc": generated_at_utc,
                "action": row.get("action"),
                "icao": str(row.get("icao") or "").upper(),
                "city": row.get("city"),
                "region": row.get("region") or region_for_icao(row.get("icao")),
                "local_date": row.get("local_date"),
                "actual_market_bucket": row.get("actual_market_bucket"),
                "market_unit": row.get("market_unit"),
                "printed_yes": row.get("printed_yes"),
                "upper_bucket_label": row.get("upper_bucket_label"),
                "upper_yes": row.get("upper_yes"),
                "source": "thermal_core_bucket_flip_watch",
            }
        )
    return output


def yes_plan(row: Mapping[str, Any], *, generated_at_utc: str) -> Optional[Dict[str, Any]]:
    entry = safe_float(row.get("printed_yes"))
    bucket = safe_float(row.get("actual_market_bucket"))
    if entry is None or bucket is None or not (MIN_ENTRY_PRICE <= entry <= MAX_YES_ENTRY_PRICE):
        return None
    target = min(0.99, max(entry + 0.20, entry * 1.6))
    stop = max(0.001, min(entry * 0.55, entry - 0.08 if entry > 0.12 else entry * 0.5))
    shares = DEFAULT_STAKE_USD / entry
    strategy = "bucket_flip_printed_YES"
    return {
        "plan_key": plan_key(row, strategy=strategy, side="YES", bucket=int(round(bucket)), entry_price=entry, generated_at_utc=generated_at_utc),
        "timestamp_utc": generated_at_utc,
        "strategy": strategy,
        "promotion_class": "bucket_flip_printed_yes",
        "entry_policy": "thermal_core_locked_printed_bucket_yes_repricing",
        "evidence_lane": "bucket_flip_exit_monitor",
        "permission": "paper_bucket_flip_yes_entry",
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "region": row.get("region") or region_for_icao(row.get("icao")),
        "local_date": row.get("local_date"),
        "side": "YES",
        "bucket_c": int(round(bucket)),
        "market_unit": row.get("market_unit"),
        "entry_price": round(entry, 4),
        "target_exit_price": round(target, 4),
        "stop_price": round(stop, 4),
        "max_hold_minutes": MAX_HOLD_MINUTES,
        "stake_usd": DEFAULT_STAKE_USD,
        "simulated_shares": round(shares, 6),
        "exit_rule": "target_stop_timeout",
        "source_action": row.get("action"),
        "source": "thermal_core_bucket_flip_strategy_simulator",
    }


def neighbor_bucket_flip_plan(row: Mapping[str, Any], *, generated_at_utc: str) -> Optional[Dict[str, Any]]:
    entry = safe_float(row.get("printed_yes"))
    bucket = safe_float(row.get("actual_market_bucket"))
    upper_yes = safe_float(row.get("upper_yes"))
    upper_bucket = bucket_from_label(row.get("upper_bucket_label"))
    if entry is None or bucket is None or upper_yes is None or upper_bucket is None:
        return None
    target_bucket = int(round(bucket))
    if upper_bucket != target_bucket + 1:
        return None
    if not (MIN_ENTRY_PRICE <= entry <= NEIGHBOR_FLIP_MAX_TARGET_YES):
        return None
    if upper_yes < NEIGHBOR_FLIP_MIN_FALSE_LEADER_YES:
        return None
    if upper_yes - entry < NEIGHBOR_FLIP_MIN_FALSE_LEADER_EDGE:
        return None
    target = min(0.99, max(entry + 0.25, upper_yes * 0.92))
    stop = max(0.001, min(entry * 0.50, entry - 0.10 if entry > 0.16 else entry * 0.55))
    shares = DEFAULT_STAKE_USD / entry
    strategy = "neighbor_bucket_flip"
    return {
        "plan_key": plan_key(row, strategy=strategy, side="YES", bucket=target_bucket, entry_price=entry, generated_at_utc=generated_at_utc),
        "timestamp_utc": generated_at_utc,
        "strategy": strategy,
        "strategy_family": "bucket_flip",
        "promotion_class": "neighbor_bucket_flip",
        "entry_policy": "thermal_core_neighbor_false_leader_yes_repricing",
        "evidence_lane": "bucket_flip_exit_monitor",
        "permission": "paper_neighbor_bucket_flip_entry",
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "region": row.get("region") or region_for_icao(row.get("icao")),
        "local_date": row.get("local_date"),
        "side": "YES",
        "bucket_c": target_bucket,
        "market_unit": row.get("market_unit"),
        "entry_price": round(entry, 4),
        "false_leader_bucket_c": upper_bucket,
        "false_leader_yes": round(upper_yes, 4),
        "neighbor_edge": round(upper_yes - entry, 4),
        "target_exit_price": round(target, 4),
        "stop_price": round(stop, 4),
        "max_hold_minutes": MAX_HOLD_MINUTES,
        "stake_usd": DEFAULT_STAKE_USD,
        "simulated_shares": round(shares, 6),
        "exit_rule": "target_stop_timeout",
        "source_action": row.get("action"),
        "source": "thermal_core_bucket_flip_strategy_simulator",
    }


def busan_printed_yes_sniper_plan(row: Mapping[str, Any], *, generated_at_utc: str) -> Optional[Dict[str, Any]]:
    icao = str(row.get("icao") or "").upper()
    entry = safe_float(row.get("printed_yes"))
    bucket = safe_float(row.get("actual_market_bucket"))
    if icao != "RKPK" or entry is None or bucket is None:
        return None
    if not (MIN_ENTRY_PRICE <= entry <= BUSAN_PRINTED_YES_SNIPER_MAX_ENTRY_PRICE):
        return None
    target = min(0.99, max(entry + 0.20, entry * 6.0))
    stop = max(0.001, min(entry * 0.45, entry - 0.03 if entry > 0.04 else entry * 0.5))
    shares = DEFAULT_STAKE_USD / entry
    strategy = "bucket_flip_busan_printed_YES_sniper"
    return {
        "plan_key": plan_key(row, strategy=strategy, side="YES", bucket=int(round(bucket)), entry_price=entry, generated_at_utc=generated_at_utc),
        "timestamp_utc": generated_at_utc,
        "strategy": strategy,
        "strategy_family": "bucket_flip_printed_YES",
        "promotion_class": "bucket_flip_busan_printed_yes_sniper",
        "entry_policy": "busan_ultra_cheap_printed_bucket_yes_sniper",
        "evidence_lane": "bucket_flip_exit_monitor",
        "permission": "paper_bucket_flip_busan_yes_sniper_entry",
        "icao": icao,
        "city": row.get("city"),
        "region": row.get("region") or region_for_icao(row.get("icao")),
        "local_date": row.get("local_date"),
        "side": "YES",
        "bucket_c": int(round(bucket)),
        "market_unit": row.get("market_unit"),
        "entry_price": round(entry, 4),
        "target_exit_price": round(target, 4),
        "stop_price": round(stop, 4),
        "max_hold_minutes": MAX_HOLD_MINUTES,
        "stake_usd": DEFAULT_STAKE_USD,
        "simulated_shares": round(shares, 6),
        "exit_rule": "target_stop_timeout",
        "source_action": row.get("action"),
        "source": "thermal_core_bucket_flip_strategy_simulator",
    }


def no_plan(row: Mapping[str, Any], *, generated_at_utc: str) -> Optional[Dict[str, Any]]:
    upper_yes = safe_float(row.get("upper_yes"))
    upper_no = safe_float(row.get("upper_no"), 1.0 - upper_yes if upper_yes is not None else None)
    bucket = bucket_from_label(row.get("upper_bucket_label"))
    if upper_yes is None or upper_no is None or bucket is None:
        return None
    if upper_yes < MIN_UPPER_YES_PRICE or upper_no < MIN_UPPER_NO_SPLIT_ENTRY_PRICE or upper_no > UPPER_NO_REVERSAL_MAX_ENTRY_PRICE:
        return None
    if upper_no <= UPPER_NO_COMPRESSION_MAX_ENTRY_PRICE:
        strategy = "bucket_flip_upper_NO_compression"
        promotion_class = "bucket_flip_upper_no_compression"
        entry_policy = "thermal_core_upper_neighbor_no_compression_repricing"
        max_hold_minutes = UPPER_NO_COMPRESSION_MAX_HOLD_MINUTES
        target = min(0.99, upper_no + 0.18)
        stop = max(0.01, upper_no - 0.08)
    else:
        strategy = "bucket_flip_upper_NO_reversal"
        promotion_class = "bucket_flip_upper_no_reversal"
        entry_policy = "thermal_core_upper_neighbor_no_reversal_repricing"
        max_hold_minutes = UPPER_NO_REVERSAL_MAX_HOLD_MINUTES
        target = min(0.99, upper_no + 0.22)
        stop = max(0.01, upper_no - 0.12)
    shares = DEFAULT_STAKE_USD / upper_no
    return {
        "plan_key": plan_key(row, strategy=strategy, side="NO", bucket=bucket, entry_price=upper_no, generated_at_utc=generated_at_utc),
        "timestamp_utc": generated_at_utc,
        "strategy": strategy,
        "strategy_family": "bucket_flip_upper_NO",
        "upper_no_band": "compression" if strategy.endswith("_compression") else "reversal",
        "promotion_class": promotion_class,
        "entry_policy": entry_policy,
        "evidence_lane": "bucket_flip_exit_monitor",
        "permission": "paper_bucket_flip_upper_no_entry",
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "region": row.get("region") or region_for_icao(row.get("icao")),
        "local_date": row.get("local_date"),
        "side": "NO",
        "bucket_c": bucket,
        "market_unit": row.get("market_unit"),
        "entry_price": round(upper_no, 4),
        "target_exit_price": round(target, 4),
        "stop_price": round(stop, 4),
        "max_hold_minutes": max_hold_minutes,
        "stake_usd": DEFAULT_STAKE_USD,
        "simulated_shares": round(shares, 6),
        "exit_rule": "target_stop_timeout",
        "source_action": row.get("action"),
        "source": "thermal_core_bucket_flip_strategy_simulator",
    }


def build_plans(rows: Sequence[Mapping[str, Any]], *, generated_at_utc: str) -> list[Dict[str, Any]]:
    plans: list[Dict[str, Any]] = []
    for row in rows:
        action = str(row.get("action") or "")
        if action == "printed_bucket_yes_entry_watch":
            plan = (
                busan_printed_yes_sniper_plan(row, generated_at_utc=generated_at_utc)
                or neighbor_bucket_flip_plan(row, generated_at_utc=generated_at_utc)
                or yes_plan(
                    row,
                    generated_at_utc=generated_at_utc,
                )
            )
            if plan:
                plans.append(plan)
        if action == "upper_bucket_no_entry_watch":
            plan = no_plan(row, generated_at_utc=generated_at_utc)
            if plan:
                plans.append(plan)
    return plans


def city_strategy_key(row: Mapping[str, Any]) -> str:
    icao = str(row.get("icao") or "").upper()
    city = str(row.get("city") or icao or "unknown")
    city_part = f"{city}/{icao}" if icao and icao not in city else city
    return f"{city_part}|{row.get('strategy') or 'unknown'}"


def quarantine_index(scoreboard_payload: Mapping[str, Any]) -> dict[str, set[str]]:
    output = {"strategy": set(), "city_strategy": set()}
    rows = scoreboard_payload.get("quarantine_rows")
    if not isinstance(rows, list):
        return output
    for row in rows:
        if not isinstance(row, Mapping) or row.get("status") != "paper_only_quarantine":
            continue
        scope = str(row.get("scope") or "")
        key = str(row.get("key") or "")
        if scope in output and key:
            output[scope].add(key)
    return output


def quarantine_reason(plan: Mapping[str, Any], gates: Mapping[str, set[str]]) -> str:
    strategy = str(plan.get("strategy") or "")
    csk = city_strategy_key(plan)
    if strategy in gates.get("strategy", set()):
        return f"paper_only_quarantine:strategy:{strategy}"
    if csk in gates.get("city_strategy", set()):
        return f"paper_only_quarantine:city_strategy:{csk}"
    return ""


def blocked_plan_to_missed_row(plan: Mapping[str, Any], *, reason: str) -> Dict[str, Any]:
    return {
        "missed_entry_key": str(plan.get("plan_key") or ""),
        "timestamp_utc": plan.get("timestamp_utc"),
        "action": plan.get("source_action"),
        "strategy": plan.get("strategy"),
        "strategy_family": plan.get("strategy_family") or plan.get("strategy"),
        "upper_no_band": plan.get("upper_no_band"),
        "missed_reason": reason,
        "icao": str(plan.get("icao") or "").upper(),
        "city": plan.get("city"),
        "region": plan.get("region") or region_for_icao(plan.get("icao")),
        "local_date": plan.get("local_date"),
        "side": plan.get("side"),
        "bucket_c": plan.get("bucket_c"),
        "market_unit": plan.get("market_unit"),
        "entry_price": plan.get("entry_price"),
        "target_exit_price": plan.get("target_exit_price"),
        "stop_price": plan.get("stop_price"),
        "source": "thermal_core_bucket_flip_strategy_simulator_quarantine_gate",
    }


def missed_entry_key(row: Mapping[str, Any], *, generated_at_utc: str, side: str, bucket: Optional[int], entry_price: Optional[float]) -> str:
    return "|".join(
        [
            slot_utc(generated_at_utc),
            str(row.get("action") or ""),
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
            side,
            str(bucket or ""),
            price_band(entry_price),
        ]
    )


def build_missed_entry_rows(rows: Sequence[Mapping[str, Any]], *, generated_at_utc: str) -> list[Dict[str, Any]]:
    output: list[Dict[str, Any]] = []
    for row in rows:
        action = str(row.get("action") or "")
        side = str(row.get("side") or "").upper()
        if action == "printed_bucket_yes_entry_watch":
            entry = safe_float(row.get("printed_yes"))
            bucket = safe_float(row.get("actual_market_bucket"))
            if entry is not None and bucket is not None and entry < MIN_ENTRY_PRICE:
                output.append(
                    {
                        "missed_entry_key": missed_entry_key(
                            row,
                            generated_at_utc=generated_at_utc,
                            side="YES",
                            bucket=int(round(bucket)),
                            entry_price=entry,
                        ),
                        "timestamp_utc": generated_at_utc,
                        "action": action,
                        "strategy": "bucket_flip_printed_YES",
                        "missed_reason": f"entry_price_below_min:{entry:.4f}<{MIN_ENTRY_PRICE:.4f}",
                        "icao": str(row.get("icao") or "").upper(),
                        "city": row.get("city"),
                        "region": row.get("region") or region_for_icao(row.get("icao")),
                        "local_date": row.get("local_date"),
                        "side": "YES",
                        "bucket_c": int(round(bucket)),
                        "market_unit": row.get("market_unit"),
                        "entry_price": round(entry, 4),
                        "printed_yes": row.get("printed_yes"),
                        "upper_yes": row.get("upper_yes"),
                        "source": "thermal_core_bucket_flip_strategy_simulator",
                    }
                )
        if action == "upper_bucket_no_entry_watch":
            upper_yes = safe_float(row.get("upper_yes"))
            upper_no = safe_float(row.get("upper_no"), 1.0 - upper_yes if upper_yes is not None else None)
            bucket = bucket_from_label(row.get("upper_bucket_label"))
            missed_reason = ""
            if upper_yes is not None and upper_yes < MIN_UPPER_YES_PRICE:
                missed_reason = f"upper_yes_below_min:{upper_yes:.4f}<{MIN_UPPER_YES_PRICE:.4f}"
            elif upper_no is not None and upper_no < MIN_UPPER_NO_SPLIT_ENTRY_PRICE:
                missed_reason = f"upper_no_below_split_floor:{upper_no:.4f}<{MIN_UPPER_NO_SPLIT_ENTRY_PRICE:.4f}"
            elif upper_no is not None and upper_no > UPPER_NO_REVERSAL_MAX_ENTRY_PRICE:
                missed_reason = f"upper_no_above_reversal_ceiling:{upper_no:.4f}>{UPPER_NO_REVERSAL_MAX_ENTRY_PRICE:.4f}"
            if upper_no is not None and bucket is not None and missed_reason:
                output.append(
                    {
                        "missed_entry_key": missed_entry_key(
                            row,
                            generated_at_utc=generated_at_utc,
                            side="NO",
                            bucket=bucket,
                            entry_price=upper_no,
                        ),
                        "timestamp_utc": generated_at_utc,
                        "action": action,
                        "strategy": "bucket_flip_upper_NO",
                        "strategy_family": "bucket_flip_upper_NO",
                        "missed_reason": missed_reason,
                        "icao": str(row.get("icao") or "").upper(),
                        "city": row.get("city"),
                        "region": row.get("region") or region_for_icao(row.get("icao")),
                        "local_date": row.get("local_date"),
                        "side": side or "NO",
                        "bucket_c": bucket,
                        "market_unit": row.get("market_unit"),
                        "entry_price": round(upper_no, 4),
                        "printed_yes": row.get("printed_yes"),
                        "upper_yes": row.get("upper_yes"),
                        "source": "thermal_core_bucket_flip_strategy_simulator",
                    }
                )
    return output


def summarize_plan_history(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    asia_rows = [row for row in rows if (row.get("region") or region_for_icao(row.get("icao"))) == "Asia"]
    by_city = Counter(city_key(row) for row in rows)
    return {
        "total_plans": len(rows),
        "by_strategy": counter_dict(rows, "strategy"),
        "by_region": counter_dict([{**dict(row), "region": row.get("region") or region_for_icao(row.get("icao"))} for row in rows], "region"),
        "by_city": dict(sorted(by_city.items())),
        "asia_plans": len(asia_rows),
        "asia_by_strategy": counter_dict(asia_rows, "strategy"),
        "asia_by_city": dict(sorted(Counter(city_key(row) for row in asia_rows).items())),
    }


def build_payload(
    *,
    input_json: Path = INPUT_JSON,
    plans_jsonl: Path = PLANS_JSONL,
    signal_journal_jsonl: Path = SIGNAL_JOURNAL_JSONL,
    missed_entry_journal_jsonl: Path = MISSED_ENTRY_JOURNAL_JSONL,
    scoreboard_json: Path = SCOREBOARD_JSON,
    generated_at_utc: Optional[str] = None,
    append_enabled: bool = True,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    source = read_json(input_json, {})
    source_rows = rows_from_payload(source if isinstance(source, Mapping) else {})
    scoreboard_payload = read_json(scoreboard_json, {})
    gates = quarantine_index(scoreboard_payload if isinstance(scoreboard_payload, Mapping) else {})
    signal_rows = build_signal_journal_rows(source_rows, generated_at_utc=generated)
    candidate_plans = build_plans(source_rows, generated_at_utc=generated)
    blocked_plans = [
        blocked_plan_to_missed_row(plan, reason=reason)
        for plan in candidate_plans
        for reason in [quarantine_reason(plan, gates)]
        if reason
    ]
    plans = [plan for plan in candidate_plans if not quarantine_reason(plan, gates)]
    missed_entry_rows = build_missed_entry_rows(source_rows, generated_at_utc=generated) + blocked_plans
    existing_plan_keys = existing_keys(plans_jsonl)
    existing_signal_keys = existing_keys(signal_journal_jsonl)
    existing_missed_keys = existing_keys(missed_entry_journal_jsonl)
    new_plans = [row for row in plans if str(row.get("plan_key") or "") not in existing_plan_keys]
    new_signal_rows = [row for row in signal_rows if str(row.get("signal_journal_key") or "") not in existing_signal_keys]
    new_missed_rows = [row for row in missed_entry_rows if str(row.get("missed_entry_key") or "") not in existing_missed_keys]
    plans_appended = append_jsonl(plans_jsonl, new_plans) if append_enabled else 0
    signals_appended = append_jsonl(signal_journal_jsonl, new_signal_rows) if append_enabled else 0
    missed_appended = append_jsonl(missed_entry_journal_jsonl, new_missed_rows) if append_enabled else 0
    all_plans = read_jsonl(plans_jsonl) if append_enabled else plans
    all_missed = read_jsonl(missed_entry_journal_jsonl) if append_enabled else missed_entry_rows
    history_summary = summarize_plan_history(all_plans)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_bucket_flip_strategy_simulator",
        "read_only": True,
        "source_paths": {
            "thermal_core_bucket_flip_watch": str(input_json),
            "plans_jsonl": str(plans_jsonl),
            "signal_journal_jsonl": str(signal_journal_jsonl),
            "missed_entry_journal_jsonl": str(missed_entry_journal_jsonl),
            "strategy_scoreboard_json": str(scoreboard_json),
        },
        "summary": {
            "watch_rows": len(source_rows),
            "candidate_plans_this_run": len(candidate_plans),
            "quarantine_blocked_plans_this_run": len(blocked_plans),
            "missed_entries_this_run": len(missed_entry_rows),
            "new_plans_appended": plans_appended,
            "new_signal_rows_appended": signals_appended,
            "new_missed_entries_appended": missed_appended,
            "total_plans": len(all_plans),
            "total_missed_entries": len(all_missed),
            "missed_by_strategy": counter_dict(all_missed, "strategy"),
            "missed_by_region": counter_dict(all_missed, "region"),
            "active_quarantine_gates": {key: sorted(values) for key, values in gates.items() if values},
            "by_strategy": history_summary.get("by_strategy"),
            "by_region": history_summary.get("by_region"),
            "asia_plans": history_summary.get("asia_plans"),
            "asia_by_strategy": history_summary.get("asia_by_strategy"),
            "plan_history": history_summary,
        },
        "rows": new_plans,
        "missed_entry_rows": new_missed_rows,
        "recent_plans": all_plans[-25:],
        "recent_missed_entries": all_missed[-25:],
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Bucket Flip Strategy Simulator",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only paper strategy simulator**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Watch rows: **{summary.get('watch_rows')}**",
        f"- Candidate plans this run: **{summary.get('candidate_plans_this_run')}**",
        f"- Quarantine-blocked plans this run: **{summary.get('quarantine_blocked_plans_this_run')}**",
        f"- Missed entries this run: **{summary.get('missed_entries_this_run')}**",
        f"- New plans appended: **{summary.get('new_plans_appended')}**",
        f"- New missed entries appended: **{summary.get('new_missed_entries_appended')}**",
        f"- Total plans: **{summary.get('total_plans')}**",
        f"- Total missed entries: **{summary.get('total_missed_entries')}**",
        f"- By strategy: `{summary.get('by_strategy')}`",
        f"- By region: `{summary.get('by_region')}`",
        f"- Missed by strategy: `{summary.get('missed_by_strategy')}`",
        f"- Active quarantine gates: `{summary.get('active_quarantine_gates')}`",
        f"- Asia plans: **{summary.get('asia_plans')}** `{summary.get('asia_by_strategy')}`",
        "",
        "Upper NO split: `compression` when NO entry is 0.10-0.35, `reversal` when NO entry is 0.35-0.80. Thinner or more expensive NO rows are journaled as missed entries.",
        "",
        "## New Plans",
        "",
        "| Strategy | Family | Region | City | Side | Bucket | Entry | Target | Stop | Max hold |",
        "|---|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('strategy')} | {row.get('strategy_family') or row.get('strategy')} | "
            f"{row.get('region')} | {row.get('city')}/{row.get('icao')} | {row.get('side')} | "
            f"{row.get('bucket_c')} {row.get('market_unit') or ''} | {row.get('entry_price')} | "
            f"{row.get('target_exit_price')} | {row.get('stop_price')} | {row.get('max_hold_minutes')} |"
        )
    missed = payload.get("missed_entry_rows") if isinstance(payload.get("missed_entry_rows"), list) else []
    lines.extend(
        [
            "",
            "## New Missed Entries",
            "",
            "| Strategy | Region | City | Side | Bucket | Entry | Reason |",
            "|---|---|---|---|---:|---:|---|",
        ]
    )
    for row in missed:
        lines.append(
            f"| {row.get('strategy')} | {row.get('region')} | {row.get('city')}/{row.get('icao')} | "
            f"{row.get('side')} | {row.get('bucket_c')} {row.get('market_unit') or ''} | "
            f"{row.get('entry_price')} | {row.get('missed_reason')} |"
        )
    recent = payload.get("recent_plans") if isinstance(payload.get("recent_plans"), list) else []
    lines.extend(
        [
            "",
            "## Recent Plan History",
            "",
            "| Timestamp | Strategy | Family | Region | City | Side | Bucket | Entry | Target | Stop |",
            "|---|---|---|---|---|---|---:|---:|---:|---:|",
        ]
    )
    for row in recent:
        lines.append(
            f"| {row.get('timestamp_utc')} | {row.get('strategy')} | {row.get('strategy_family') or row.get('strategy')} | "
            f"{row.get('region') or region_for_icao(row.get('icao'))} | "
            f"{row.get('city')}/{row.get('icao')} | {row.get('side')} | {row.get('bucket_c')} {row.get('market_unit') or ''} | "
            f"{row.get('entry_price')} | {row.get('target_exit_price')} | {row.get('stop_price')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_bucket_flip_strategy_simulator(
    *,
    input_json: Path = INPUT_JSON,
    plans_jsonl: Path = PLANS_JSONL,
    signal_journal_jsonl: Path = SIGNAL_JOURNAL_JSONL,
    missed_entry_journal_jsonl: Path = MISSED_ENTRY_JOURNAL_JSONL,
    scoreboard_json: Path = SCOREBOARD_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(
        input_json=input_json,
        plans_jsonl=plans_jsonl,
        signal_journal_jsonl=signal_journal_jsonl,
        missed_entry_journal_jsonl=missed_entry_journal_jsonl,
        scoreboard_json=scoreboard_json,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") if isinstance(payload.get("rows"), list) else [],
        [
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
            "target_exit_price",
            "stop_price",
            "max_hold_minutes",
            "stake_usd",
            "plan_key",
        ],
    )
    return payload


def main() -> int:
    payload = run_thermal_core_bucket_flip_strategy_simulator()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_bucket_flip_strategy_simulator "
        f"new_plans={summary.get('new_plans_appended')} "
        f"total_plans={summary.get('total_plans')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
