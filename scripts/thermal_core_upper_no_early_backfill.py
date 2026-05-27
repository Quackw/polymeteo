#!/usr/bin/env python3
"""Backfill legacy upper-NO paper rows into a separate evidence journal.

This does not create native executor history. It normalizes older
post_peak_upper_NO/pre_peak_stall_upper_NO paper rows into a separate backfill
file so review packages can show historical context without pretending those
rows were produced by the new upper-NO early executor.
"""

from __future__ import annotations

import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import data_file  # noqa: E402


MICRO_LIVE_ENTRIES_JSONL = data_file("micro_live_entries.jsonl")
AUTO_BOT_ORDERS_JSONL = data_file("auto_bot_orders.jsonl")
OUTPUT_JSONL = data_file("thermal_core_upper_no_early_orders_backfill.jsonl")
OUTPUT_SUMMARY_JSON = data_file("thermal_core_upper_no_early_orders_backfill_summary.json")

TARGET_LABELS = {"post_peak_upper_NO", "pre_peak_stall_upper_NO"}
DEFAULT_TARGET_EXIT_NO = 0.70
DEFAULT_STOP_EXIT_NO = 0.08
DEFAULT_TIMEOUT_MINUTES = 120
DEFAULT_STAKE_USD = 1.0


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_jsonl(path: Path) -> list[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def write_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8",
    )


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def thermal_label(row: Mapping[str, Any]) -> str:
    label = str(row.get("thermal_core_label") or "").strip()
    if label in TARGET_LABELS:
        return label
    text = " ".join(str(row.get(key) or "") for key in ("operator_action", "reason", "rule_match", "auto_paper_reason"))
    for target in TARGET_LABELS:
        if target in text:
            return target
    return ""


def is_upper_no_row(row: Mapping[str, Any]) -> bool:
    if str(row.get("side") or "").upper() != "NO":
        return False
    return thermal_label(row) in TARGET_LABELS


def row_timestamp(row: Mapping[str, Any]) -> str:
    return str(
        row.get("timestamp_utc")
        or row.get("ledger_timestamp_utc")
        or row.get("created_at_utc")
        or row.get("entry_key")
        or ""
    ).split("|")[0]


def row_key(row: Mapping[str, Any]) -> str:
    execution = row.get("execution") if isinstance(row.get("execution"), Mapping) else {}
    return str(
        row.get("entry_key")
        or execution.get("entry_key")
        or row.get("auto_paper_signal_key")
        or "|".join(
            [
                row_timestamp(row),
                str(row.get("icao") or "").upper(),
                str(row.get("local_date") or ""),
                str(row.get("bucket_c") or ""),
                "NO",
                str(row.get("price") or row.get("no_price") or ""),
            ]
        )
    )


def normalize_row(row: Mapping[str, Any], *, source_file: Path, generated_at_utc: str) -> Dict[str, Any]:
    price = safe_float(row.get("price"), safe_float(row.get("no_price")))
    stake = DEFAULT_STAKE_USD
    shares = round(stake / price, 4) if price and price > 0 else None
    timestamp = row_timestamp(row) or generated_at_utc
    label = thermal_label(row)
    bucket = safe_float(row.get("bucket_c"))
    signature = "|".join(
        [
            str(row.get("local_date") or ""),
            str(row.get("icao") or "").upper(),
            label,
            "NO",
            "" if bucket is None else str(int(round(bucket))),
            "" if price is None else f"{price:.3f}",
        ]
    )
    return {
        "schema_version": 1,
        "timestamp_utc": timestamp,
        "mode": "upper_bucket_no_lag_early_historical_backfill",
        "historical_backfill": True,
        "native_executor_journal": False,
        "execution_logged_only": True,
        "paper_execution": True,
        "real_polymarket_order_sent": bool(row.get("real_polymarket_order_sent")),
        "would_place_live_if_enabled": False,
        "promotion_required_before_live": True,
        "hold_to_settlement_allowed": False,
        "entry_policy": "upper_bucket_no_lag_early_backfill_from_legacy_upper_no",
        "exit_policy": "target_stop_timeout",
        "target_exit_no_price": DEFAULT_TARGET_EXIT_NO,
        "stop_exit_no_price": DEFAULT_STOP_EXIT_NO,
        "timeout_minutes": DEFAULT_TIMEOUT_MINUTES,
        "stake_usd": stake,
        "simulated_shares": shares,
        "price": price,
        "side": "NO",
        "bucket_c": bucket,
        "market_unit": row.get("market_unit"),
        "bucket_display": row.get("bucket_display") or row.get("thermal_core_bucket_display") or row.get("bucket_c"),
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city") or row.get("icao"),
        "local_date": row.get("local_date"),
        "thermal_core_label": label,
        "actual_market_bucket": row.get("actual_market_bucket"),
        "current_market_bucket": row.get("current_market_bucket"),
        "no_token_id": row.get("no_token_id"),
        "polymarket_url": row.get("polymarket_url"),
        "legacy_entry_key": row_key(row),
        "legacy_source_file": str(source_file),
        "legacy_entry_source": row.get("entry_source"),
        "legacy_mode": row.get("mode"),
        "legacy_operator_action": row.get("operator_action"),
        "legacy_reason": row.get("reason"),
        "early_signal_signature": signature,
        "source": "thermal_core_upper_no_early_backfill",
    }


def build_rows(
    *,
    source_paths: Sequence[Path] = (MICRO_LIVE_ENTRIES_JSONL, AUTO_BOT_ORDERS_JSONL),
    generated_at_utc: Optional[str] = None,
) -> list[Dict[str, Any]]:
    generated = generated_at_utc or now_utc()
    rows: list[Dict[str, Any]] = []
    seen: set[str] = set()
    for source in source_paths:
        for row in read_jsonl(source):
            if not is_upper_no_row(row):
                continue
            key = row_key(row)
            if key in seen:
                continue
            seen.add(key)
            rows.append(normalize_row(row, source_file=source, generated_at_utc=generated))
    rows.sort(key=lambda item: (str(item.get("timestamp_utc") or ""), str(item.get("icao") or ""), str(item.get("bucket_c") or "")))
    return rows


def summarize(
    rows: list[Mapping[str, Any]],
    *,
    generated_at_utc: str,
    source_paths: Sequence[Path] = (MICRO_LIVE_ENTRIES_JSONL, AUTO_BOT_ORDERS_JSONL),
) -> Dict[str, Any]:
    by_icao: dict[str, int] = {}
    by_date: dict[str, int] = {}
    for row in rows:
        by_icao[str(row.get("icao") or "UNKNOWN")] = by_icao.get(str(row.get("icao") or "UNKNOWN"), 0) + 1
        by_date[str(row.get("local_date") or "UNKNOWN")] = by_date.get(str(row.get("local_date") or "UNKNOWN"), 0) + 1
    return {
        "generated_at_utc": generated_at_utc,
        "mode": "thermal_core_upper_no_early_backfill_summary",
        "rows": len(rows),
        "real_orders_sent": sum(1 for row in rows if row.get("real_polymarket_order_sent")),
        "by_icao": dict(sorted(by_icao.items())),
        "by_local_date": dict(sorted(by_date.items())),
        "output_jsonl": str(OUTPUT_JSONL),
        "source_files": [str(path) for path in source_paths],
        "policy": "Historical context only; do not merge into native executor journal.",
    }


def run_backfill(
    *,
    source_paths: Sequence[Path] = (MICRO_LIVE_ENTRIES_JSONL, AUTO_BOT_ORDERS_JSONL),
    output_jsonl: Path = OUTPUT_JSONL,
    output_summary_json: Path = OUTPUT_SUMMARY_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    rows = build_rows(source_paths=source_paths, generated_at_utc=generated)
    write_jsonl(output_jsonl, rows)
    summary = summarize(rows, generated_at_utc=generated, source_paths=source_paths)
    summary["output_jsonl"] = str(output_jsonl)
    write_json(output_summary_json, summary)
    return summary


def main() -> int:
    summary = run_backfill()
    print(
        "thermal_core_upper_no_early_backfill "
        f"rows={summary.get('rows')} "
        f"real_orders={summary.get('real_orders_sent')} "
        f"output={summary.get('output_jsonl')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
