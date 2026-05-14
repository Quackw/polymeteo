#!/usr/bin/env python3
"""Shadow-only automatic paper executor for Polymeteo.

This module turns the daily Strategy/Risk shortlist into paper micro entries.
It never sends orders to Polymarket and never changes live BUY/WAIT/NO.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from project_micro_live_entries import MICRO_LIVE_ENTRIES_JSONL, append_micro_entry
from project_paths import BASE_DIR, data_file
from project_trade_tickets import format_bucket_token, safe_float


DAILY_SHORTLIST_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_daily_shortlist.json"
AUTO_PAPER_STATE_JSON = data_file("auto_paper_executor_state.json")
AUTO_PAPER_REPORT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_auto_paper_executor.json"
DEFAULT_STAKE_USD = 1.0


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
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def shortlist_rows(payload: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    rows = payload.get("rows")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, Mapping)]
    return []


def normalize_side(value: Any) -> Optional[str]:
    text = str(value or "").strip().upper()
    if text in {"YES", "NO"}:
        return text
    return None


def entry_price_for(row: Mapping[str, Any], side: str) -> Optional[float]:
    if side == "NO":
        price = safe_float(row.get("no_price") or row.get("price"))
    else:
        price = safe_float(row.get("yes_probability") or row.get("yes_price") or row.get("price"))
    if price is None:
        return None
    if 0.0 < price < 1.0:
        return round(float(price), 6)
    return None


def signal_key(row: Mapping[str, Any], side: str, bucket_token: str) -> str:
    parts = [
        str(row.get("local_date") or ""),
        str(row.get("icao") or "").upper(),
        bucket_token,
        side,
        str(row.get("operator_action") or row.get("desk_action") or ""),
        str(row.get("polymarket_url") or ""),
    ]
    return "|".join(parts)


def should_auto_paper(row: Mapping[str, Any]) -> Tuple[bool, str]:
    """Return whether a shortlist row is safe enough for automatic paper logging."""
    side = normalize_side(row.get("side"))
    if side not in {"YES", "NO"}:
        return False, "not_yes_no"
    if side == "YES":
        action = str(row.get("operator_action") or row.get("desk_action") or "").lower()
        state = str(row.get("yes_lr_state") or "").upper()
        strategy = str(row.get("strategy_code") or row.get("strategy") or "").upper()
        confidence = str(row.get("confidence") or "").lower()
        priority = str(row.get("priority") or "").lower()
        edge = safe_float(row.get("edge_pct")) or 0.0
        price = entry_price_for(row, side)
        hot = state == "YES_HOT" or "yes lr hot" in action
        if strategy in {"YES_LR", "YES LR"} and hot and confidence == "high" and priority == "high":
            if price is not None and 0.005 <= price <= 0.35 and edge >= 12.0:
                return True, "yes_lr_hot"
            return False, "yes_lr_hot_price_or_edge_block"
        # All other YES ideas stay shadow/manual until closeout proves them.
        return False, "yes_auto_paper_disabled"

    confidence = str(row.get("confidence") or "").lower()
    priority = str(row.get("priority") or "").lower()
    city_status = str(row.get("city_status") or "").lower()
    action = str(row.get("operator_action") or row.get("desk_action") or "").lower()
    edge = safe_float(row.get("edge_pct")) or 0.0
    price = entry_price_for(row, side)

    if price is None:
        return False, "missing_price"
    if not row.get("icao") or not row.get("local_date") or row.get("bucket_c") is None:
        return False, "missing_identity"
    if confidence == "low":
        return False, "low_confidence"
    if priority not in {"high", "medium"}:
        return False, "weak_priority"
    if "no review" in action or city_status == "search_no":
        return True, "search_no_shortlist"
    if edge <= -20.0 and 0.15 <= price <= 0.9:
        return True, "large_negative_edge"
    return False, "not_strong_enough"


def load_seen_keys(path: Path) -> set[str]:
    payload = read_json(path, {})
    keys = payload.get("seen_signal_keys") if isinstance(payload, Mapping) else []
    keys = keys or []
    return {str(key) for key in keys if key}


def save_seen_keys(path: Path, seen: Iterable[str]) -> None:
    write_json(path, {"updated_at_utc": now_utc(), "seen_signal_keys": sorted(set(seen))})


def build_auto_paper_entries(
    rows: Sequence[Mapping[str, Any]],
    *,
    seen_keys: set[str],
    generated_at_utc: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    timestamp = generated_at_utc or now_utc()
    entries: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    for row in rows:
        side = normalize_side(row.get("side"))
        bucket_token = format_bucket_token(row.get("bucket_c"))
        ok, reason = should_auto_paper(row)
        if not ok or side is None or bucket_token is None:
            skipped.append(
                {
                    "icao": row.get("icao"),
                    "local_date": row.get("local_date"),
                    "bucket_c": row.get("bucket_c"),
                    "side": row.get("side"),
                    "reason": reason,
                }
            )
            continue

        key = signal_key(row, side, bucket_token)
        if key in seen_keys:
            skipped.append(
                {
                    "icao": row.get("icao"),
                    "local_date": row.get("local_date"),
                    "bucket_c": row.get("bucket_c"),
                    "side": side,
                    "reason": "duplicate_signal",
                }
            )
            continue

        price = entry_price_for(row, side)
        entry = {
            "timestamp_utc": timestamp,
            "icao": str(row.get("icao") or "").upper(),
            "city": row.get("city") or row.get("icao"),
            "local_date": row.get("local_date"),
            "bucket_c": float(bucket_token),
            "side": side,
            "price": price,
            "stake_usd": DEFAULT_STAKE_USD,
            "mode": "auto_paper",
            "source": "auto_paper_executor",
            "paper_execution": True,
            "execution_logged_only": True,
            "no_auto_execution": True,
            "real_polymarket_order_sent": False,
            "auto_paper_signal_key": key,
            "auto_paper_reason": reason,
            "operator_action": row.get("operator_action"),
            "confidence": row.get("confidence"),
            "priority": row.get("priority"),
            "priority_score": row.get("priority_score"),
            "city_status": row.get("city_status"),
            "trust_level": row.get("trust_level"),
            "edge_pct": row.get("edge_pct"),
            "yes_probability": row.get("yes_probability"),
            "no_price": row.get("no_price"),
            "rule_match": row.get("rule_match"),
            "rule_beneficial_rate": row.get("rule_beneficial_rate"),
            "window_type": row.get("window_type"),
            "regime": row.get("regime"),
            "reason": row.get("reason"),
            "polymarket_url": row.get("polymarket_url"),
        }
        entries.append(entry)
        seen_keys.add(key)
    return entries, skipped


def summarize(entries: Sequence[Mapping[str, Any]], skipped: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    return {
        "selected": len(entries),
        "skipped": len(skipped),
        "by_side": {
            side: sum(1 for row in entries if row.get("side") == side)
            for side in ("YES", "NO")
        },
        "skipped_reasons": {
            reason: sum(1 for row in skipped if row.get("reason") == reason)
            for reason in sorted({str(row.get("reason") or "") for row in skipped})
        },
    }


def run_auto_paper_executor(
    *,
    shortlist_json: Path = DAILY_SHORTLIST_JSON,
    entries_jsonl: Path = MICRO_LIVE_ENTRIES_JSONL,
    state_json: Path = AUTO_PAPER_STATE_JSON,
    report_json: Path = AUTO_PAPER_REPORT_JSON,
    append: bool = True,
) -> Dict[str, Any]:
    generated_at = now_utc()
    payload = read_json(shortlist_json, {})
    rows = shortlist_rows(payload if isinstance(payload, Mapping) else {})
    seen = load_seen_keys(state_json)
    before_seen = set(seen)
    entries, skipped = build_auto_paper_entries(rows, seen_keys=seen, generated_at_utc=generated_at)
    saved: List[Mapping[str, Any]] = []
    if append:
        for entry in entries:
            saved.append(append_micro_entry(entry, path=entries_jsonl))
        save_seen_keys(state_json, seen)
    else:
        seen = before_seen

    report = {
        "generated_at_utc": generated_at,
        "mode": "shadow_only_auto_paper",
        "schema_version": 1,
        "append_enabled": append,
        "source_paths": {
            "daily_shortlist": str(shortlist_json),
            "entries": str(entries_jsonl),
            "state": str(state_json),
        },
        "summary": summarize(saved if append else entries, skipped),
        "entries": saved if append else entries,
        "skipped": skipped[:100],
    }
    write_json(report_json, report)
    return report
