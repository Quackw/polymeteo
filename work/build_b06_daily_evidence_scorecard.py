#!/usr/bin/env python3
"""Build a daily B06 evidence scorecard without changing strategy behavior."""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"

SOURCE_PATTERNS = (
    ("b06_source_lag_recovery", "b06_source_lag_recovery_{date}.json"),
    ("b06_wu_only_lag", "wu_only_lag_shadow_{date}.json"),
    ("b06_wu_fast_lag", "wu_fast_lag_shadow_{date}.json"),
    ("b06_wu_event_lag", "wu_event_lag_shadow_{date}.json"),
)


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def fnum(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "", "None") else None
    except (TypeError, ValueError):
        return None


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def minutes_between(start: Any, end: Any) -> float | None:
    left, right = parse_time(start), parse_time(end)
    if left is None or right is None or right < left:
        return None
    return round((right - left).total_seconds() / 60.0, 3)


def cohort_for(row: dict[str, Any], source_family: str) -> tuple[str, str]:
    explicit = str(row.get("evaluation_mode") or row.get("cohort_kind") or "").lower()
    if explicit in {"replay", "prospective"}:
        return explicit, "explicit_row_label"
    identity = "|".join(
        str(row.get(key) or "") for key in ("signal_key", "candidate_key", "schema_version")
    ).upper()
    if "REPLAY" in identity:
        return "replay", "explicit_replay_marker"
    if source_family in {"b06_wu_fast_lag", "b06_wu_event_lag"}:
        return "prospective", "prospective_fast_wu_source"
    if source_family == "b06_wu_only_lag":
        return "prospective", "prospective_wu_only_source"
    if "B11_PROVISIONAL_OFFICIAL_FLOOR" in identity:
        return "prospective", "prospective_b11_marker"
    return "unclassified", "no_reliable_cohort_marker"


def fill_dict(row: dict[str, Any], *names: str) -> dict[str, Any]:
    for name in names:
        value = row.get(name)
        if isinstance(value, dict):
            return value
    return {}


def entry_evidence(row: dict[str, Any]) -> tuple[bool, float | None, float | None]:
    fill = fill_dict(row, "entry_fill")
    opened = parse_time(row.get("opened_at_utc"))
    fully_filled = fill.get("fully_filled") is True
    cash = fnum(row.get("entry_total_cash_usd"))
    if cash is None:
        cash = fnum(fill.get("cost_usd"))
    price = fnum(fill.get("avg_price"))
    proven = opened is not None and fully_filled and cash is not None and cash > 0
    return proven, cash, price


def exit_evidence(row: dict[str, Any]) -> tuple[bool, str | None, float | None]:
    fill = fill_dict(row, "tp25_exit_fill", "exit_fill")
    exited_at = row.get("tp25_exit_at_utc") or row.get("closed_at_utc")
    pnl = fnum(row.get("realized_pnl_usd"))
    status = str(row.get("status") or "").lower()
    proven = (
        parse_time(exited_at) is not None
        and fill.get("fully_filled") is True
        and pnl is not None
        and ("depth_proven" in status or row.get("exit_proven") is True)
    )
    return proven, str(exited_at) if exited_at else None, pnl


def movement_evidence(row: dict[str, Any], exit_at: str | None) -> tuple[str | None, float | None]:
    if exit_at:
        return exit_at, fnum(row.get("realized_pnl_usd"))
    best_at = row.get("best_exit_at_utc") or row.get("max_executable_at_utc")
    best_pnl = fnum(row.get("best_executable_pnl_usd"))
    if best_pnl is None:
        best_pnl = fnum(row.get("max_executable_pnl_usd"))
    return (str(best_at) if best_at else None), best_pnl


def normalize_row(row: dict[str, Any], source_family: str, source_file: str) -> dict[str, Any]:
    cohort, cohort_reason = cohort_for(row, source_family)
    entry_proven, entry_cash, entry_price = entry_evidence(row)
    exit_proven, exit_at, realized = exit_evidence(row)
    opened_at = row.get("opened_at_utc")
    boundary_at = (
        row.get("causal_boundary_at_utc")
        or row.get("official_seen_at_utc")
        or row.get("wu_seen_at_utc")
        or row.get("evidence_available_at_utc")
    )
    movement_at, movement_pnl = movement_evidence(row, exit_at if exit_proven else None)
    move_after_entry = minutes_between(opened_at, movement_at)
    caught = bool(
        entry_proven
        and movement_at
        and move_after_entry is not None
        and movement_pnl is not None
        and movement_pnl > 0
    )
    pnl_per_1 = None
    roi_pct = None
    if exit_proven and entry_cash and realized is not None:
        pnl_per_1 = round(realized / entry_cash, 6)
        roi_pct = round(100.0 * realized / entry_cash, 3)
    opportunity_id = str(
        row.get("signal_key")
        or row.get("candidate_key")
        or "|".join(
            str(row.get(key) or "")
            for key in ("station", "date", "side", "bucket", "token_id")
        )
    )
    return {
        "opportunity_id": opportunity_id,
        "source_family": source_family,
        "source_file": source_file,
        "cohort": cohort,
        "cohort_reason": cohort_reason,
        "date": row.get("date"),
        "station": row.get("station"),
        "city": row.get("city"),
        "side": str(row.get("side") or "").upper(),
        "token_id": str(row.get("token_id") or ""),
        "bucket": row.get("bucket") if row.get("bucket") is not None else row.get("guaranteed_bucket"),
        "causal_boundary_at_utc": boundary_at,
        "opened_at_utc": opened_at,
        "exited_at_utc": exit_at if exit_proven else None,
        "executable_entry": entry_proven,
        "executable_exit": exit_proven,
        "caught_before_move": caught,
        "entry_cash_usd": round(entry_cash, 8) if entry_cash is not None else None,
        "entry_price": entry_price,
        "realized_pnl_usd_raw": realized if exit_proven else None,
        "pnl_per_1_usd": pnl_per_1,
        "roi_pct": roi_pct,
        "duration_lag_minutes": minutes_between(boundary_at, opened_at) if entry_proven else None,
        "entry_to_executable_exit_minutes": minutes_between(opened_at, exit_at) if exit_proven else None,
        "movement_evidence_at_utc": movement_at,
        "status": row.get("status"),
        "paper_only": True,
    }


def collect(outputs: Path, date: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for family, pattern in SOURCE_PATTERNS:
        path = outputs / pattern.format(date=date)
        for row in read_json(path).get("rows", []):
            if (
                isinstance(row, dict)
                and str(row.get("date") or date) == date
                and not row.get("evidence_invalidated")
                and not str(row.get("status") or "").startswith("invalidated_")
            ):
                rows.append(normalize_row(row, family, path.name))
    # Deduplicate the same executable market exposure inside a cohort. Replay
    # can never replace prospective evidence, and PnL never selects the winner.
    unique: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        exposure = "|".join(
            str(row.get(key) or "") for key in ("date", "station", "token_id", "side")
        )
        key = (str(row["cohort"]), exposure if row.get("token_id") else str(row["opportunity_id"]))
        current = unique.get(key)
        opened = parse_time(row.get("opened_at_utc"))
        current_opened = parse_time(current.get("opened_at_utc")) if current else None
        quality = (int(row["executable_entry"]), int(row["executable_exit"]))
        current_quality = (int(current["executable_entry"]), int(current["executable_exit"])) if current else (-1, -1)
        earlier = bool(opened and (current_opened is None or opened < current_opened))
        if current is None or (row.get("token_id") and earlier) or (
            not row.get("token_id") and (quality > current_quality or (quality == current_quality and earlier))
        ):
            unique[key] = row
    return sorted(
        unique.values(),
        key=lambda row: (str(row.get("cohort")), str(row.get("opened_at_utc") or ""), str(row["opportunity_id"])),
    )


def cohort_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    closed = [row for row in rows if row.get("executable_exit") and row.get("pnl_per_1_usd") is not None]
    pnl_values = [float(row["pnl_per_1_usd"]) for row in closed]
    lag_values = [float(row["duration_lag_minutes"]) for row in rows if row.get("duration_lag_minutes") is not None]
    exit_values = [
        float(row["entry_to_executable_exit_minutes"])
        for row in closed
        if row.get("entry_to_executable_exit_minutes") is not None
    ]
    total = round(sum(pnl_values), 6)
    best = max(pnl_values, default=0.0)
    return {
        "cases": len(rows),
        "caught_before_move": sum(bool(row.get("caught_before_move")) for row in rows),
        "executable_entries": sum(bool(row.get("executable_entry")) for row in rows),
        "executable_exits": len(closed),
        "realized_pnl_per_1_usd": total,
        "realized_pnl_per_1_usd_without_best_case": round(total - best, 6),
        "average_roi_pct": round(sum(float(row["roi_pct"]) for row in closed) / len(closed), 3) if closed else None,
        "median_duration_lag_minutes": round(median(lag_values), 3) if lag_values else None,
        "median_entry_to_exit_minutes": round(median(exit_values), 3) if exit_values else None,
    }


def build(outputs: Path, date: str) -> dict[str, Any]:
    rows = collect(outputs, date)
    groups = {name: [row for row in rows if row["cohort"] == name] for name in ("replay", "prospective", "unclassified")}
    return {
        "schema_version": "b06_daily_evidence_scorecard_v1",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "date": date,
        "status": "PAPER_EVIDENCE_ONLY",
        "definitions": {
            "pnl_per_1_usd": "realized PnL divided by actual entry cash including recorded entry fee",
            "caught_before_move": "executable entry timestamp precedes a positive executable movement or depth-proven exit",
            "duration_lag_minutes": "causal WU evidence timestamp to first executable entry",
            "unclassified": "excluded from replay and prospective PnL because no reliable cohort marker exists",
        },
        "cohorts": {name: cohort_summary(groups[name]) for name in groups},
        "rows": rows,
        "paper_only": True,
        "telegram_enabled": False,
        "live_enabled": False,
        "orders_enabled": False,
    }


def markdown(payload: dict[str, Any]) -> str:
    lines = ["# B06 Daily Evidence Scorecard", "", f"- date: `{payload['date']}`", f"- status: `{payload['status']}`", ""]
    lines += [
        "| Cohort | Cases | Caught before move | Entry / exit | PnL per $1 | Without best | Median lag |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name in ("replay", "prospective", "unclassified"):
        row = payload["cohorts"][name]
        lines.append(
            f"| {name} | {row['cases']} | {row['caught_before_move']} | "
            f"{row['executable_entries']} / {row['executable_exits']} | "
            f"{row['realized_pnl_per_1_usd']} | {row['realized_pnl_per_1_usd_without_best_case']} | "
            f"{row['median_duration_lag_minutes']} |"
        )
    lines += ["", "Replay and prospective evidence are never combined. Unclassified rows never affect either result.", "", "Paper measurement only. Telegram, live trading and orders remain disabled.", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--json-out", type=Path)
    parser.add_argument("--md-out", type=Path)
    args = parser.parse_args()
    payload = build(args.outputs, args.date)
    json_out = args.json_out or args.outputs / f"B06_DAILY_EVIDENCE_SCORECARD_{args.date}.json"
    md_out = args.md_out or args.outputs / f"B06_DAILY_EVIDENCE_SCORECARD_{args.date}.md"
    atomic_json(json_out, payload)
    md_out.write_text(markdown(payload), encoding="utf-8")
    print(json.dumps({key: value for key, value in payload.items() if key != "rows"}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
