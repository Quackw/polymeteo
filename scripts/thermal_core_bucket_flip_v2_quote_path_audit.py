#!/usr/bin/env python3
"""Find Bucket Flip v2 candidates from recorded Polymarket quote paths.

This is the first filter layer for the user's repeated examples: the printed
bucket YES drifts from a tradable range into a final repricing.  It is strictly
read-only: no orders, no live flags.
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
from scripts.thermal_core_bucket_flip_reporting import counter_dict, region_for_icao  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
QUOTE_HISTORY_DIR = data_file("polymarket_quote_history")
SOURCE_AUDIT_JSON = ANALYSIS_DIR / "source_thermal_movement_audit.json"
CITY_PASSPORT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_v2_quote_path_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_bucket_flip_v2_quote_path_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_bucket_flip_v2_quote_path_audit.csv"

MIN_ENTRY_PRICE = 0.10
MAX_ENTRY_PRICE = 0.65
SOFT_PRE_SIGNAL_MIN_PRICE = 0.03
SOFT_PRE_SIGNAL_MAX_PRICE = 0.20
SOFT_PRE_SIGNAL_MIN_MOVE = 0.02
STRONG_ENTRY_MAX_PRICE = 0.45
TARGET_PRICE = 0.85
FINAL_PRICE = 0.95
MIN_MOVE = 0.25
MAX_SOURCE_GRADE_FOR_LIVE = {"A", "B"}
SOFT_PRE_SIGNAL_BLOCKED_GRADES = {"D"}
DEFAULT_LOOKBACK_DAYS = 2


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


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
    return parsed if math.isfinite(parsed) else default


def rows_from_payload(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def iter_jsonl(path: Path) -> Iterable[Dict[str, Any]]:
    if not path.exists():
        return
    try:
        handle = path.open("r", encoding="utf-8")
    except OSError:
        return
    with handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                yield row


def history_paths(history_dir: Path, *, generated_at_utc: str, lookback_days: int) -> list[Path]:
    generated = parse_dt(generated_at_utc) or datetime.now(timezone.utc)
    paths = []
    for offset in range(max(1, lookback_days)):
        day = generated.date() - timedelta(days=offset)
        paths.append(history_dir / f"{day.isoformat()}.jsonl")
    return [path for path in paths if path.exists()]


def source_index(source_rows: Sequence[Mapping[str, Any]], passport_rows: Sequence[Mapping[str, Any]]) -> Dict[tuple[str, str], Dict[str, Any]]:
    index: Dict[tuple[str, str], Dict[str, Any]] = {}
    for row in source_rows:
        icao = str(row.get("icao") or "").upper()
        date = str(row.get("local_date") or "")
        bucket = row.get("actual_bucket") or row.get("current_bucket")
        if icao and date and bucket not in (None, ""):
            index[(icao, date)] = {
                "actual_bucket": int(round(safe_float(bucket, 0) or 0)),
                "source_grade": str(row.get("source_grade") or ""),
                "source_status": row.get("source_status"),
                "source_flags": row.get("source_flags"),
                "thermal_class": row.get("thermal_class"),
                "thermal_phase": row.get("temperature_phase") or row.get("thermal_phase"),
                "thermal_opportunity": row.get("opportunity_class"),
            }
    for row in passport_rows:
        icao = str(row.get("icao") or "").upper()
        date = str(row.get("local_date") or "")
        if not icao or not date:
            continue
        existing = index.setdefault((icao, date), {})
        bucket = row.get("actual_bucket")
        if "actual_bucket" not in existing and bucket not in (None, ""):
            parsed = safe_float(bucket)
            if parsed is not None:
                existing["actual_bucket"] = int(round(parsed))
        for key in ("source_grade", "source_status", "thermal_class", "thermal_phase", "thermal_opportunity"):
            existing.setdefault(key, row.get(key))
    return index


def load_history_rows(
    paths: Sequence[Path],
    *,
    source_keys: set[tuple[str, str, int]] | None = None,
) -> list[Mapping[str, Any]]:
    rows: list[Mapping[str, Any]] = []
    for path in paths:
        for row in iter_jsonl(path):
            key = quote_group_key(row)
            if source_keys is not None and key not in source_keys:
                continue
            rows.append(row)
    return rows


def quote_group_key(row: Mapping[str, Any]) -> Optional[tuple[str, str, int]]:
    if str(row.get("side") or "").upper() != "YES":
        return None
    icao = str(row.get("icao") or "").upper()
    date = str(row.get("local_date") or "")
    bucket = safe_float(row.get("bucket_c"))
    if not icao or not date or bucket is None:
        return None
    return (icao, date, int(round(bucket)))


def group_yes_rows(rows: Sequence[Mapping[str, Any]]) -> dict[tuple[str, str, int], list[Mapping[str, Any]]]:
    grouped: dict[tuple[str, str, int], list[Mapping[str, Any]]] = {}
    for row in rows:
        key = quote_group_key(row)
        price = safe_float(row.get("price"))
        ts = parse_dt(row.get("observed_at_utc"))
        if key is None or price is None or ts is None:
            continue
        grouped.setdefault(key, []).append(row)
    for values in grouped.values():
        values.sort(key=lambda row: parse_dt(row.get("observed_at_utc")) or datetime.min.replace(tzinfo=timezone.utc))
    return grouped


def first_row_in_band(rows: Sequence[Mapping[str, Any]], *, low: float = MIN_ENTRY_PRICE, high: float = MAX_ENTRY_PRICE) -> Optional[Mapping[str, Any]]:
    for row in rows:
        price = safe_float(row.get("price"))
        if price is not None and low <= price <= high:
            return row
    return None


def row_with_first_price_at_or_above(rows: Sequence[Mapping[str, Any]], threshold: float) -> Optional[Mapping[str, Any]]:
    for row in rows:
        price = safe_float(row.get("price"))
        if price is not None and price >= threshold:
            return row
    return None


def price_path(rows: Sequence[Mapping[str, Any]], *, max_points: int = 8) -> list[float]:
    if len(rows) <= max_points:
        return [round(safe_float(row.get("price"), 0.0) or 0.0, 4) for row in rows]
    indexes = sorted({round(i * (len(rows) - 1) / (max_points - 1)) for i in range(max_points)})
    return [round(safe_float(rows[index].get("price"), 0.0) or 0.0, 4) for index in indexes]


def grade_decision(*, source_grade: str, entry_price: Optional[float], max_price: float, latest_price: float, points: int) -> tuple[str, list[str]]:
    blockers: list[str] = []
    if source_grade not in MAX_SOURCE_GRADE_FOR_LIVE:
        blockers.append(f"source_grade_not_live:{source_grade or 'unknown'}")
    if entry_price is None:
        blockers.append("no_entry_band_seen")
    elif entry_price > STRONG_ENTRY_MAX_PRICE:
        blockers.append(f"entry_not_strong:{entry_price:.3f}>{STRONG_ENTRY_MAX_PRICE:.2f}")
    if max_price < TARGET_PRICE:
        blockers.append(f"target_not_reached:{max_price:.3f}<{TARGET_PRICE:.2f}")
    if points < 2:
        blockers.append("insufficient_quote_path_points")
    if blockers:
        if entry_price is not None and max_price >= TARGET_PRICE:
            return "v2_paper_candidate", blockers
        if latest_price >= FINAL_PRICE:
            return "v2_completed_after_fact_learn", blockers
        return "v2_watch_only", blockers
    return "v2_shadow_candidate", blockers


def soft_pre_signal_decision(
    *,
    source: Mapping[str, Any],
    prices: Sequence[float],
    points: int,
) -> tuple[Optional[str], list[str]]:
    if not prices:
        return None, ["missing_quote_path"]
    latest_price = prices[-1]
    first_price = prices[0]
    max_price = max(prices)
    move = max_price - first_price
    blockers: list[str] = []
    source_grade = str(source.get("source_grade") or "")
    source_status = str(source.get("source_status") or "").lower()
    thermal_opportunity = str(source.get("thermal_opportunity") or "")
    thermal_phase = str(source.get("thermal_phase") or "")

    if source_grade in SOFT_PRE_SIGNAL_BLOCKED_GRADES:
        blockers.append(f"source_grade_blocked:{source_grade}")
    if source_status == "critical":
        blockers.append("source_status_critical")
    if points < 2:
        blockers.append("insufficient_quote_path_points")
    if not (SOFT_PRE_SIGNAL_MIN_PRICE <= latest_price <= SOFT_PRE_SIGNAL_MAX_PRICE):
        blockers.append(
            f"latest_price_outside_soft_band:{latest_price:.3f}"
            f"!={SOFT_PRE_SIGNAL_MIN_PRICE:.2f}-{SOFT_PRE_SIGNAL_MAX_PRICE:.2f}"
        )
    if move < SOFT_PRE_SIGNAL_MIN_MOVE:
        blockers.append(f"price_not_lifting_yet:{move:.3f}<{SOFT_PRE_SIGNAL_MIN_MOVE:.2f}")
    if thermal_opportunity not in {
        "confirmed_bucket_lag_candidate",
        "confirmed_bucket_seen_late",
        "post_peak_upper_NO_candidate",
        "pre_peak_stall_upper_NO_candidate",
    } and thermal_phase not in {"post_peak_or_stalling", "spent_or_plateau", "active_fast_warm"}:
        blockers.append("weather_core_not_supportive")
    if blockers:
        return None, blockers
    return "v2_soft_pre_signal", blockers


def build_rows(history_rows: Sequence[Mapping[str, Any]], source_by_key: Mapping[tuple[str, str], Mapping[str, Any]]) -> list[Dict[str, Any]]:
    grouped = group_yes_rows(history_rows)
    output: list[Dict[str, Any]] = []
    for (icao, local_date, bucket), rows in sorted(grouped.items()):
        source = source_by_key.get((icao, local_date), {})
        actual_bucket = source.get("actual_bucket")
        if actual_bucket is None or int(actual_bucket) != bucket:
            continue
        prices = [safe_float(row.get("price")) for row in rows]
        prices = [value for value in prices if value is not None]
        if not prices:
            continue
        first = rows[0]
        latest = rows[-1]
        entry = first_row_in_band(rows)
        target = row_with_first_price_at_or_above(rows, TARGET_PRICE)
        final = row_with_first_price_at_or_above(rows, FINAL_PRICE)
        entry_price = safe_float(entry.get("price")) if entry else None
        latest_price = safe_float(latest.get("price"), 0.0) or 0.0
        max_price = max(prices)
        min_price = min(prices)
        move = max_price - (entry_price if entry_price is not None else min_price)
        soft_decision, soft_blockers = soft_pre_signal_decision(source=source, prices=prices, points=len(rows))
        if max_price < TARGET_PRICE and move < MIN_MOVE and latest_price < FINAL_PRICE and soft_decision is None:
            continue
        source_grade = str(source.get("source_grade") or "")
        if soft_decision is not None and max_price < TARGET_PRICE:
            decision, blockers = soft_decision, soft_blockers
            entry = latest
            entry_price = latest_price
            target = None
            final = None
            move = max_price - min_price
        else:
            decision, blockers = grade_decision(
                source_grade=source_grade,
                entry_price=entry_price,
                max_price=max_price,
                latest_price=latest_price,
                points=len(rows),
            )
        output.append(
            {
                "strategy": "printed_bucket_market_lag_v2",
                "permission": decision,
                "blockers": blockers,
                "icao": icao,
                "city": first.get("city") or icao,
                "region": region_for_icao(icao),
                "local_date": local_date,
                "bucket_c": bucket,
                "market_unit": first.get("market_unit"),
                "source_grade": source_grade,
                "source_status": source.get("source_status"),
                "thermal_class": source.get("thermal_class"),
                "thermal_phase": source.get("thermal_phase"),
                "thermal_opportunity": source.get("thermal_opportunity"),
                "weather_core_required": True,
                "weather_core_supported": soft_decision is not None
                or bool(source.get("actual_bucket") is not None and int(source.get("actual_bucket")) == bucket),
                "quote_points": len(rows),
                "first_seen_utc": first.get("observed_at_utc"),
                "latest_seen_utc": latest.get("observed_at_utc"),
                "entry_seen_utc": entry.get("observed_at_utc") if entry else None,
                "target_seen_utc": target.get("observed_at_utc") if target else None,
                "final_seen_utc": final.get("observed_at_utc") if final else None,
                "entry_price": round(entry_price, 4) if entry_price is not None else None,
                "min_price": round(min_price, 4),
                "max_price": round(max_price, 4),
                "latest_price": round(latest_price, 4),
                "move_from_entry": round(move, 4),
                "soft_pre_signal": decision == "v2_soft_pre_signal",
                "soft_pre_signal_band": f"{SOFT_PRE_SIGNAL_MIN_PRICE:.2f}-{SOFT_PRE_SIGNAL_MAX_PRICE:.2f}",
                "price_path": price_path(rows),
                "event_url": first.get("event_url"),
                "read_only": True,
                "live_allowed": False,
                "real_polymarket_order_sent": False,
            }
        )
    output.sort(key=lambda row: (str(row.get("permission") or ""), -(safe_float(row.get("move_from_entry"), 0.0) or 0.0), str(row.get("city") or "")))
    return output


def summarize(rows: Sequence[Mapping[str, Any]], *, history_row_count: int, path_count: int) -> Dict[str, Any]:
    return {
        "history_rows_scanned": history_row_count,
        "history_files_scanned": path_count,
        "rows": len(rows),
        "by_permission": counter_dict(rows, "permission"),
        "by_region": counter_dict(rows, "region"),
        "by_source_grade": counter_dict(rows, "source_grade"),
        "shadow_candidates": [row.get("icao") for row in rows if row.get("permission") == "v2_shadow_candidate"],
        "soft_pre_signals": [row.get("icao") for row in rows if row.get("permission") == "v2_soft_pre_signal"],
        "paper_candidates": [row.get("icao") for row in rows if row.get("permission") == "v2_paper_candidate"],
        "completed_after_fact": [row.get("icao") for row in rows if row.get("permission") == "v2_completed_after_fact_learn"],
        "avg_move_from_entry": round(
            sum(safe_float(row.get("move_from_entry"), 0.0) or 0.0 for row in rows) / len(rows),
            4,
        )
        if rows
        else None,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Bucket Flip v2 Quote Path Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only quote-path audit**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- History rows scanned: **{summary.get('history_rows_scanned')}**",
        f"- By permission: `{summary.get('by_permission')}`",
        f"- By source grade: `{summary.get('by_source_grade')}`",
        f"- Soft pre-signals: `{summary.get('soft_pre_signals')}`",
        f"- Shadow candidates: `{summary.get('shadow_candidates')}`",
        f"- Paper candidates: `{summary.get('paper_candidates')}`",
        "",
        "| Permission | Region | City | Bucket | Grade | Entry | Max | Latest | Move | Points | Path |",
        "|---|---|---|---:|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('permission')} | {row.get('region')} | {row.get('city')}/{row.get('icao')} | "
            f"{row.get('bucket_c')} {row.get('market_unit') or ''} | {row.get('source_grade')} | "
            f"{row.get('entry_price')} | {row.get('max_price')} | {row.get('latest_price')} | "
            f"{row.get('move_from_entry')} | {row.get('quote_points')} | `{row.get('price_path')}` |"
        )
    return "\n".join(lines).rstrip() + "\n"


def build_payload(
    *,
    quote_history_dir: Path = QUOTE_HISTORY_DIR,
    source_audit_json: Path = SOURCE_AUDIT_JSON,
    city_passport_json: Path = CITY_PASSPORT_JSON,
    generated_at_utc: Optional[str] = None,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    paths = history_paths(quote_history_dir, generated_at_utc=generated, lookback_days=lookback_days)
    source_payload = read_json(source_audit_json, {})
    passport_payload = read_json(city_passport_json, {})
    source_rows = rows_from_payload(source_payload if isinstance(source_payload, Mapping) else {})
    passport_rows = rows_from_payload(passport_payload if isinstance(passport_payload, Mapping) else {})
    source_by_key = source_index(source_rows, passport_rows)
    source_keys = {
        (icao, local_date, int(source.get("actual_bucket")))
        for (icao, local_date), source in source_by_key.items()
        if source.get("actual_bucket") is not None
    }
    history_rows = load_history_rows(paths, source_keys=source_keys)
    rows = build_rows(history_rows, source_by_key)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_bucket_flip_v2_quote_path_audit",
        "read_only": True,
        "thresholds": {
            "min_entry_price": MIN_ENTRY_PRICE,
            "max_entry_price": MAX_ENTRY_PRICE,
            "strong_entry_max_price": STRONG_ENTRY_MAX_PRICE,
            "soft_pre_signal_min_price": SOFT_PRE_SIGNAL_MIN_PRICE,
            "soft_pre_signal_max_price": SOFT_PRE_SIGNAL_MAX_PRICE,
            "soft_pre_signal_min_move": SOFT_PRE_SIGNAL_MIN_MOVE,
            "target_price": TARGET_PRICE,
            "final_price": FINAL_PRICE,
            "min_move": MIN_MOVE,
        },
        "source_paths": {
            "quote_history_dir": str(quote_history_dir),
            "history_files": [str(path) for path in paths],
            "source_thermal_movement_audit": str(source_audit_json),
            "city_passport_matrix": str(city_passport_json),
        },
        "summary": summarize(rows, history_row_count=len(history_rows), path_count=len(paths)),
        "rows": rows,
    }


def run_thermal_core_bucket_flip_v2_quote_path_audit(
    *,
    quote_history_dir: Path = QUOTE_HISTORY_DIR,
    source_audit_json: Path = SOURCE_AUDIT_JSON,
    city_passport_json: Path = CITY_PASSPORT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(
        quote_history_dir=quote_history_dir,
        source_audit_json=source_audit_json,
        city_passport_json=city_passport_json,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") if isinstance(payload.get("rows"), list) else [],
        [
            "permission",
            "region",
            "icao",
            "city",
            "local_date",
            "bucket_c",
            "market_unit",
            "source_grade",
            "entry_price",
            "max_price",
            "latest_price",
            "move_from_entry",
            "quote_points",
            "first_seen_utc",
            "entry_seen_utc",
            "target_seen_utc",
            "final_seen_utc",
        ],
    )
    return payload


def main() -> int:
    payload = run_thermal_core_bucket_flip_v2_quote_path_audit()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_bucket_flip_v2_quote_path_audit "
        f"rows={summary.get('rows')} "
        f"shadow={len(summary.get('shadow_candidates') or [])} "
        f"paper={len(summary.get('paper_candidates') or [])} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
