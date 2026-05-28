#!/usr/bin/env python3
"""Journal missed market repricing and create read-only paper triggers.

This layer turns late Polymarket moves into evidence. It never places orders
and never changes live flags; it only records when a strategy would have needed
an earlier entry.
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
from scripts.thermal_core_bucket_flip_reporting import city_key, counter_dict, region_for_icao  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
LIVE_CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
BUCKET_FLIP_WATCH_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_watch.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_missed_repricing_journal.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_missed_repricing_journal.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_missed_repricing_journal.csv"
JOURNAL_JSONL = data_file("thermal_core_missed_repricing_journal.jsonl")
PAPER_TRIGGER_JSONL = data_file("thermal_core_repricing_early_paper_triggers.jsonl")

PRINTED_EARLY_MAX_YES_PRICE = 0.35
YES_LADDER_MAX_YES_PRICE = 0.55
UPPER_NO_EARLY_MAX_NO_PRICE = 0.35
MIN_ENTRY_PRICE = 0.01
PRICE_BAND = 0.025
SLOT_MINUTES = 15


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


def rows_from_payload(payload: Any) -> list[Mapping[str, Any]]:
    if not isinstance(payload, Mapping):
        return []
    rows = payload.get("rows")
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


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


def slot_utc(value: str) -> str:
    parsed = parse_dt(value) or datetime.now(timezone.utc)
    minute = (parsed.minute // SLOT_MINUTES) * SLOT_MINUTES
    return parsed.replace(minute=minute, second=0, microsecond=0).isoformat()


def price_band(price: Optional[float]) -> str:
    if price is None:
        return "na"
    return f"{round(math.floor(price / PRICE_BAND + 0.5) * PRICE_BAND, 4):.4f}"


def existing_keys(path: Path, key_name: str) -> set[str]:
    return {str(row.get(key_name) or "") for row in read_jsonl(path)}


def unique_rows(rows: Sequence[Mapping[str, Any]], key_name: str) -> list[Dict[str, Any]]:
    seen: set[str] = set()
    output: list[Dict[str, Any]] = []
    for row in rows:
        key = str(row.get(key_name) or "")
        if not key or key in seen:
            continue
        seen.add(key)
        output.append(dict(row))
    return output


def first_present(row: Mapping[str, Any], names: Sequence[str]) -> Any:
    for name in names:
        value = row.get(name)
        if value not in (None, "", "—"):
            return value
    return None


def bucket_value(row: Mapping[str, Any]) -> Any:
    return first_present(
        row,
        (
            "bucket_c",
            "target_bucket_c",
            "actual_market_bucket",
            "actual_bucket",
            "bucket",
            "candidate_bucket_c",
        ),
    )


def repricing_reason(row: Mapping[str, Any]) -> str:
    blockers = row.get("corridor_blockers")
    if isinstance(blockers, list):
        for blocker in blockers:
            text = str(blocker or "")
            if "market_repriced_before_corridor" in text:
                return text
    for name in ("opportunity_timing_reason", "block_reason", "decision_reason"):
        text = str(row.get(name) or "")
        if "market_repriced_before_corridor" in text or "market already repriced" in text:
            return text
    if str(row.get("opportunity_timing") or "") == "missed_repricing_too_late":
        return str(row.get("opportunity_timing_reason") or "missed_repricing_too_late")
    return ""


def strategy_label(row: Mapping[str, Any], reason: str = "") -> str:
    for name in ("strategy_label", "candidate_label", "label", "rule_match", "strategy"):
        value = str(row.get(name) or "")
        if value:
            return value
    text = reason
    if "printed_bucket_market_lag" in text:
        return "printed_bucket_market_lag"
    if "yes_ladder_hot" in text:
        return "yes_ladder_hot"
    if "post_peak_upper_NO" in text:
        return "post_peak_upper_NO"
    return ""


def repricing_class(label: str) -> Optional[str]:
    if "printed_bucket_market_lag" in label or "yes_ladder_hot" in label:
        return "printed_bucket_market_lag_early"
    if "post_peak_upper_NO" in label or "upper_bucket_NO_repricing_early" in label:
        return "upper_bucket_NO_repricing_early"
    return None


def side_for_class(class_name: str) -> str:
    return "NO" if class_name == "upper_bucket_NO_repricing_early" else "YES"


def entry_price(row: Mapping[str, Any], *, class_name: str) -> Optional[float]:
    if class_name == "upper_bucket_NO_repricing_early":
        return safe_float(
            first_present(
                row,
                (
                    "candidate_no_price",
                    "candidate_side_price",
                    "no_price",
                    "price",
                    "fresh_no_price",
                    "fresh_price",
                ),
            )
        )
    return safe_float(
        first_present(
            row,
            (
                "candidate_yes_price",
                "candidate_side_price",
                "yes_price",
                "price",
                "fresh_yes_price",
                "fresh_price",
            ),
        )
    )


def fresh_price(row: Mapping[str, Any], *, class_name: str) -> Optional[float]:
    if class_name == "upper_bucket_NO_repricing_early":
        return safe_float(first_present(row, ("fresh_no_price", "fresh_side_price", "fresh_price", "no_price", "price")))
    return safe_float(first_present(row, ("fresh_yes_price", "fresh_side_price", "fresh_price", "yes_price", "price")))


def entry_band(class_name: str, label: str, entry: Optional[float]) -> tuple[str, bool]:
    if entry is None:
        return "missing_entry_price", False
    if entry < MIN_ENTRY_PRICE:
        return "below_min_tick", False
    if class_name == "upper_bucket_NO_repricing_early":
        return ("paperable_early_no", True) if entry <= UPPER_NO_EARLY_MAX_NO_PRICE else ("too_expensive_no", False)
    if label == "yes_ladder_hot":
        return ("paperable_ladder_yes", True) if entry <= YES_LADDER_MAX_YES_PRICE else ("too_expensive_yes", False)
    return ("paperable_cheap_yes", True) if entry <= PRINTED_EARLY_MAX_YES_PRICE else ("too_expensive_yes", False)


def row_key(row: Mapping[str, Any], *, class_name: str, side: str, entry: Optional[float], generated_at_utc: str) -> str:
    return "|".join(
        [
            slot_utc(str(row.get("timestamp_utc") or row.get("generated_at_utc") or generated_at_utc)),
            class_name,
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
            side,
            str(bucket_value(row) or ""),
            price_band(entry),
        ]
    )


def build_journal_row_from_corridor(row: Mapping[str, Any], *, generated_at_utc: str) -> Optional[Dict[str, Any]]:
    reason = repricing_reason(row)
    label = strategy_label(row, reason)
    class_name = repricing_class(label)
    if not class_name:
        return None
    entry = entry_price(row, class_name=class_name)
    current = fresh_price(row, class_name=class_name)
    side = side_for_class(class_name)
    band, paperable = entry_band(class_name, label, entry)
    icao = str(row.get("icao") or "").upper()
    key = row_key(row, class_name=class_name, side=side, entry=entry, generated_at_utc=generated_at_utc)
    return {
        "missed_repricing_key": key,
        "timestamp_utc": generated_at_utc,
        "source_timestamp_utc": row.get("timestamp_utc") or row.get("generated_at_utc"),
        "source": "thermal_core_live_corridor",
        "event_type": "market_repriced_before_corridor",
        "strategy_label": label,
        "repricing_class": class_name,
        "entry_band": band,
        "paper_trigger_eligible": paperable,
        "permission": "paper_only_repricing_evidence",
        "live_allowed": False,
        "real_polymarket_order_sent": False,
        "icao": icao,
        "city": row.get("city"),
        "region": row.get("region") or region_for_icao(icao),
        "local_date": row.get("local_date"),
        "side": side,
        "bucket_c": bucket_value(row),
        "market_unit": row.get("market_unit") or row.get("unit"),
        "entry_price": round(entry, 4) if entry is not None else None,
        "current_price": round(current, 4) if current is not None else None,
        "repricing_reason": reason,
        "thermal_core_corridor_decision": row.get("thermal_core_corridor_decision"),
        "source_signal": row.get("source") or "thermal_core_live_corridor",
    }


def build_journal_row_from_bucket_flip(row: Mapping[str, Any], *, generated_at_utc: str) -> Optional[Dict[str, Any]]:
    action = str(row.get("action") or "")
    if action != "completed_bucket_flip_learn":
        return None
    printed_yes = safe_float(row.get("printed_yes"))
    upper_yes = safe_float(row.get("upper_yes"))
    class_name = "printed_bucket_market_lag_early"
    side = "YES"
    entry = printed_yes
    if upper_yes is not None and upper_yes <= 0.01:
        class_name = "upper_bucket_NO_repricing_early"
        side = "NO"
        entry = safe_float(row.get("upper_no"), 1.0 - upper_yes)
    label = "completed_bucket_flip_learn"
    band, paperable = entry_band(class_name, label, entry)
    icao = str(row.get("icao") or "").upper()
    key = row_key(row, class_name=class_name, side=side, entry=entry, generated_at_utc=generated_at_utc)
    return {
        "missed_repricing_key": key,
        "timestamp_utc": generated_at_utc,
        "source_timestamp_utc": row.get("timestamp_utc") or row.get("generated_at_utc"),
        "source": "thermal_core_bucket_flip_watch",
        "event_type": "completed_after_fact",
        "strategy_label": label,
        "repricing_class": class_name,
        "entry_band": band,
        "paper_trigger_eligible": False if paperable else False,
        "permission": "learn_only_completed_after_fact",
        "live_allowed": False,
        "real_polymarket_order_sent": False,
        "icao": icao,
        "city": row.get("city"),
        "region": row.get("region") or region_for_icao(icao),
        "local_date": row.get("local_date"),
        "side": side,
        "bucket_c": row.get("actual_market_bucket") if side == "YES" else row.get("upper_bucket_label"),
        "market_unit": row.get("market_unit"),
        "entry_price": round(entry, 4) if entry is not None else None,
        "current_price": round(entry, 4) if entry is not None else None,
        "repricing_reason": "completed_bucket_flip_seen_after_market_finished",
        "source_signal": "thermal_core_bucket_flip_watch",
    }


def paper_trigger_from_journal(row: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    if not row.get("paper_trigger_eligible"):
        return None
    entry = safe_float(row.get("entry_price"))
    if entry is None:
        return None
    class_name = str(row.get("repricing_class") or "")
    side = str(row.get("side") or "")
    if class_name == "upper_bucket_NO_repricing_early":
        target = min(0.99, max(entry + 0.18, entry * 1.65))
        stop = max(0.01, entry - 0.08)
        max_hold = 60
        exit_rule = "early_upper_no_target_stop_timeout"
    else:
        target = min(0.99, max(entry + 0.25, entry * 1.8))
        stop = max(0.001, min(entry * 0.55, entry - 0.08 if entry > 0.12 else entry * 0.5))
        max_hold = 120
        exit_rule = "early_printed_yes_target_stop_timeout"
    key = str(row.get("missed_repricing_key") or "")
    return {
        "paper_trigger_key": f"paper|{key}",
        "timestamp_utc": row.get("timestamp_utc"),
        "source": "thermal_core_missed_repricing_journal",
        "repricing_class": class_name,
        "strategy": class_name,
        "permission": "paper_repricing_trigger_only",
        "live_allowed": False,
        "real_polymarket_order_sent": False,
        "icao": row.get("icao"),
        "city": row.get("city"),
        "region": row.get("region"),
        "local_date": row.get("local_date"),
        "side": side,
        "bucket_c": row.get("bucket_c"),
        "market_unit": row.get("market_unit"),
        "entry_price": round(entry, 4),
        "target_exit_price": round(target, 4),
        "stop_price": round(stop, 4),
        "max_hold_minutes": max_hold,
        "exit_rule": exit_rule,
        "trigger_kind": "missed_entry_replay_paper",
        "source_missed_repricing_key": key,
    }


def summarize(rows: Sequence[Mapping[str, Any]], paper_triggers: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    return {
        "journal_rows": len(rows),
        "paper_triggers_total": len(paper_triggers),
        "by_class": counter_dict(rows, "repricing_class"),
        "by_event_type": counter_dict(rows, "event_type"),
        "by_entry_band": counter_dict(rows, "entry_band"),
        "by_region": counter_dict(rows, "region"),
        "by_city": dict(sorted(Counter(city_key(row) for row in rows).items())),
        "paper_triggers_by_class": counter_dict(paper_triggers, "repricing_class"),
        "live_allowed_rows": sum(1 for row in rows if row.get("live_allowed")),
        "real_polymarket_order_sent_rows": sum(1 for row in rows if row.get("real_polymarket_order_sent")),
    }


def build_payload(
    *,
    live_corridor_json: Path = LIVE_CORRIDOR_JSON,
    bucket_flip_watch_json: Path = BUCKET_FLIP_WATCH_JSON,
    journal_jsonl: Path = JOURNAL_JSONL,
    paper_trigger_jsonl: Path = PAPER_TRIGGER_JSONL,
    generated_at_utc: Optional[str] = None,
    append_enabled: bool = True,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    corridor_rows = rows_from_payload(read_json(live_corridor_json, {}))
    bucket_rows = rows_from_payload(read_json(bucket_flip_watch_json, {}))
    corridor_candidates = [
        row
        for row in (build_journal_row_from_corridor(row, generated_at_utc=generated) for row in corridor_rows)
        if row is not None
    ]
    bucket_candidates = [
        row
        for row in (build_journal_row_from_bucket_flip(row, generated_at_utc=generated) for row in bucket_rows)
        if row is not None
    ]
    candidate_rows = unique_rows(
        [*corridor_candidates, *bucket_candidates],
        "missed_repricing_key",
    )
    existing_journal_keys = existing_keys(journal_jsonl, "missed_repricing_key")
    new_rows = [row for row in candidate_rows if str(row.get("missed_repricing_key") or "") not in existing_journal_keys]
    appended = append_jsonl(journal_jsonl, new_rows) if append_enabled else 0
    paper_candidates = unique_rows(
        [row for row in (paper_trigger_from_journal(row) for row in new_rows) if row is not None],
        "paper_trigger_key",
    )
    existing_paper_keys = existing_keys(paper_trigger_jsonl, "paper_trigger_key")
    new_paper = [row for row in paper_candidates if str(row.get("paper_trigger_key") or "") not in existing_paper_keys]
    paper_appended = append_jsonl(paper_trigger_jsonl, new_paper) if append_enabled else 0
    all_rows = read_jsonl(journal_jsonl) if append_enabled else candidate_rows
    all_paper = read_jsonl(paper_trigger_jsonl) if append_enabled else paper_candidates
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_missed_repricing_journal",
        "read_only": True,
        "source_paths": {
            "thermal_core_live_corridor": str(live_corridor_json),
            "thermal_core_bucket_flip_watch": str(bucket_flip_watch_json),
            "journal_jsonl": str(journal_jsonl),
            "paper_trigger_jsonl": str(paper_trigger_jsonl),
        },
        "summary": {
            "corridor_rows_scanned": len(corridor_rows),
            "bucket_flip_rows_scanned": len(bucket_rows),
            "candidate_rows_this_run": len(candidate_rows),
            "new_journal_rows_appended": appended,
            "new_paper_triggers_appended": paper_appended,
            **summarize(all_rows, all_paper),
        },
        "rows": new_rows,
        "paper_trigger_rows": new_paper,
        "recent_journal_rows": all_rows[-50:],
        "recent_paper_triggers": all_paper[-50:],
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Missed Repricing Journal",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only missed repricing journal + paper triggers**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- New journal rows appended: **{summary.get('new_journal_rows_appended')}**",
        f"- New paper triggers appended: **{summary.get('new_paper_triggers_appended')}**",
        f"- Journal rows total: **{summary.get('journal_rows')}**",
        f"- Paper triggers total: **{summary.get('paper_triggers_total')}**",
        f"- By class: `{summary.get('by_class')}`",
        f"- By entry band: `{summary.get('by_entry_band')}`",
        f"- By region: `{summary.get('by_region')}`",
        f"- Live allowed rows: **{summary.get('live_allowed_rows')}**",
        f"- Real order rows: **{summary.get('real_polymarket_order_sent_rows')}**",
        "",
        "## New Journal Rows",
        "",
        "| Class | Event | Band | Region | City | Side | Bucket | Entry | Current |",
        "|---|---|---|---|---|---|---:|---:|---:|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('repricing_class')} | {row.get('event_type')} | {row.get('entry_band')} | "
            f"{row.get('region')} | {row.get('city')}/{row.get('icao')} | {row.get('side')} | "
            f"{row.get('bucket_c')} {row.get('market_unit') or ''} | {row.get('entry_price')} | {row.get('current_price')} |"
        )
    lines.extend(
        [
            "",
            "## New Paper Triggers",
            "",
            "| Class | Region | City | Side | Bucket | Entry | Target | Stop | Hold |",
            "|---|---|---|---|---:|---:|---:|---:|---:|",
        ]
    )
    for row in payload.get("paper_trigger_rows") or []:
        lines.append(
            f"| {row.get('repricing_class')} | {row.get('region')} | {row.get('city')}/{row.get('icao')} | "
            f"{row.get('side')} | {row.get('bucket_c')} {row.get('market_unit') or ''} | "
            f"{row.get('entry_price')} | {row.get('target_exit_price')} | {row.get('stop_price')} | {row.get('max_hold_minutes')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_missed_repricing_journal(
    *,
    live_corridor_json: Path = LIVE_CORRIDOR_JSON,
    bucket_flip_watch_json: Path = BUCKET_FLIP_WATCH_JSON,
    journal_jsonl: Path = JOURNAL_JSONL,
    paper_trigger_jsonl: Path = PAPER_TRIGGER_JSONL,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(
        live_corridor_json=live_corridor_json,
        bucket_flip_watch_json=bucket_flip_watch_json,
        journal_jsonl=journal_jsonl,
        paper_trigger_jsonl=paper_trigger_jsonl,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") if isinstance(payload.get("rows"), list) else [],
        [
            "repricing_class",
            "event_type",
            "entry_band",
            "region",
            "icao",
            "city",
            "local_date",
            "side",
            "bucket_c",
            "market_unit",
            "entry_price",
            "current_price",
            "paper_trigger_eligible",
            "missed_repricing_key",
        ],
    )
    return payload


def main() -> int:
    payload = run_thermal_core_missed_repricing_journal()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_missed_repricing_journal "
        f"new_rows={summary.get('new_journal_rows_appended')} "
        f"paper_triggers={summary.get('new_paper_triggers_appended')} "
        f"total={summary.get('journal_rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
