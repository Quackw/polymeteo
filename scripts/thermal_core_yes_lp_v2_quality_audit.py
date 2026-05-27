#!/usr/bin/env python3
"""Audit YES-LP v2 quality: repeated slots vs first-entry-only edge.

Read-only.  This report checks whether the v2 paper PnL is coming from real
city/token/bucket edge or from repeated slot collection on the same market.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


REPORT_DIR = BASE_DIR / "reports" / "analysis"
V2_EXIT_JSON = REPORT_DIR / "thermal_core_yes_lp_v2_exit_monitor.json"
V2_PLANS_JSONL = data_file("thermal_core_yes_lp_v2_shadow_lab_plans.jsonl")
OUTPUT_JSON = REPORT_DIR / "thermal_core_yes_lp_v2_quality_audit.json"
OUTPUT_MD = REPORT_DIR / "thermal_core_yes_lp_v2_quality_audit.md"
OUTPUT_CSV = REPORT_DIR / "thermal_core_yes_lp_v2_quality_audit.csv"
TOKEN_CSV = REPORT_DIR / "thermal_core_yes_lp_v2_quality_tokens.csv"

MIN_FIRST_ENTRY_CLOSED_FOR_CITY_KEEP = 2
MIN_FIRST_ENTRY_WIN_RATE = 0.45
MAX_REPEAT_PNL_SHARE_FOR_CLEAN_EDGE = 0.65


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


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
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


def rows_from_payload(payload: Any, key: str = "rows") -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get(key), list):
        return [row for row in payload[key] if isinstance(row, Mapping)]
    return []


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "n/a", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def parse_dt(value: Any) -> datetime:
    text = str(value or "")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def token_for(row: Mapping[str, Any]) -> str:
    return str(row.get("yes_token_id") or row.get("token_id") or row.get("condition_id") or "").strip()


def bucket_key(value: Any) -> str:
    parsed = safe_float(value)
    return "" if parsed is None else str(int(round(parsed)))


def group_key(row: Mapping[str, Any], plan: Mapping[str, Any]) -> tuple[str, str, str, str, str, str]:
    return (
        str(row.get("strategy") or plan.get("strategy") or ""),
        str(row.get("local_date") or plan.get("local_date") or ""),
        str(row.get("icao") or plan.get("icao") or "").upper(),
        bucket_key(row.get("bucket_c") if row.get("bucket_c") is not None else plan.get("bucket_c")),
        token_for(plan),
        str(plan.get("entry_price_band") or row.get("entry_price_band") or ""),
    )


def city_key(row: Mapping[str, Any]) -> tuple[str, str]:
    return (str(row.get("icao") or "").upper(), str(row.get("city") or row.get("icao") or ""))


def plan_index(plans: Iterable[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {str(plan.get("plan_key") or ""): plan for plan in plans if plan.get("plan_key")}


def enrich_exit_rows(rows: Sequence[Mapping[str, Any]], plans: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    by_plan_key = plan_index(plans)
    output: list[dict[str, Any]] = []
    for row in rows:
        plan = by_plan_key.get(str(row.get("plan_key") or ""), {})
        item = dict(row)
        item["yes_token_id"] = token_for(plan)
        item["entry_price_band"] = plan.get("entry_price_band") or row.get("entry_price_band")
        item["quality_group_key"] = "|".join(group_key(row, plan))
        item["quality_city_key"] = "|".join(city_key(row))
        output.append(item)
    return output


def summarize_rows(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    closed = [row for row in rows if row.get("is_closed")]
    wins = [row for row in closed if (safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0) > 0]
    losses = [row for row in closed if (safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0) <= 0]
    pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4)
    return {
        "plans": len(rows),
        "closed": len(closed),
        "pending": len(rows) - len(closed),
        "wins": len(wins),
        "losses_or_flat": len(losses),
        "win_rate_closed": round(len(wins) / len(closed), 4) if closed else None,
        "paper_pnl_usd": pnl,
    }


def first_rows_by_group(rows: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get("quality_group_key") or "")].append(row)
    first_rows = []
    for selected in grouped.values():
        ordered = sorted(selected, key=lambda item: parse_dt(item.get("timestamp_utc")))
        first_rows.append(ordered[0])
    return first_rows


def quality_verdict(
    *,
    all_summary: Mapping[str, Any],
    first_summary: Mapping[str, Any],
    repeated_slots: int,
) -> tuple[str, str]:
    all_pnl = safe_float(all_summary.get("paper_pnl_usd"), 0.0) or 0.0
    first_pnl = safe_float(first_summary.get("paper_pnl_usd"), 0.0) or 0.0
    first_closed = int(first_summary.get("closed") or 0)
    first_win_rate = safe_float(first_summary.get("win_rate_closed"))
    repeat_pnl = round(all_pnl - first_pnl, 4)
    repeat_share = repeat_pnl / all_pnl if all_pnl > 0 else 0.0
    if first_pnl <= 0:
        return "block_slot_spam", f"first-entry PnL is not positive: {first_pnl}"
    if first_closed < MIN_FIRST_ENTRY_CLOSED_FOR_CITY_KEEP:
        return "collect_more_first_entries", f"first-entry sample too small: {first_closed}<{MIN_FIRST_ENTRY_CLOSED_FOR_CITY_KEEP}"
    if first_win_rate is not None and first_win_rate < MIN_FIRST_ENTRY_WIN_RATE:
        return "block_low_first_entry_win_rate", f"first-entry win rate too weak: {first_win_rate}"
    if repeated_slots > 0 and repeat_share > MAX_REPEAT_PNL_SHARE_FOR_CLEAN_EDGE:
        return "cooldown_required", f"repeat PnL share too high: {repeat_share:.3f}"
    return "keep_v2_candidate", "first-entry-only edge remains positive"


def build_quality_row(label: str, rows: Sequence[Mapping[str, Any]], *, group_type: str) -> dict[str, Any]:
    ordered = sorted(rows, key=lambda item: parse_dt(item.get("timestamp_utc")))
    first_rows = first_rows_by_group(ordered)
    all_summary = summarize_rows(ordered)
    first_summary = summarize_rows(first_rows)
    all_pnl = safe_float(all_summary.get("paper_pnl_usd"), 0.0) or 0.0
    first_pnl = safe_float(first_summary.get("paper_pnl_usd"), 0.0) or 0.0
    repeated_slots = max(0, len(ordered) - len(first_rows))
    repeated_pnl = round(all_pnl - first_pnl, 4)
    repeated_pnl_share = round(repeated_pnl / all_pnl, 4) if all_pnl > 0 else None
    verdict, reason = quality_verdict(
        all_summary=all_summary,
        first_summary=first_summary,
        repeated_slots=repeated_slots,
    )
    sample = ordered[0] if ordered else {}
    return {
        "group_type": group_type,
        "group_key": label,
        "quality_verdict": verdict,
        "quality_reason": reason,
        "strategy": sample.get("strategy"),
        "icao": sample.get("icao"),
        "city": sample.get("city"),
        "local_date": sample.get("local_date"),
        "bucket_c": sample.get("bucket_c"),
        "yes_token_id": sample.get("yes_token_id"),
        "entry_price_band": sample.get("entry_price_band"),
        "plans": all_summary["plans"],
        "closed": all_summary["closed"],
        "wins": all_summary["wins"],
        "losses_or_flat": all_summary["losses_or_flat"],
        "win_rate_closed": all_summary["win_rate_closed"],
        "paper_pnl_usd": all_summary["paper_pnl_usd"],
        "first_entry_plans": first_summary["plans"],
        "first_entry_closed": first_summary["closed"],
        "first_entry_wins": first_summary["wins"],
        "first_entry_losses_or_flat": first_summary["losses_or_flat"],
        "first_entry_win_rate_closed": first_summary["win_rate_closed"],
        "first_entry_pnl_usd": first_summary["paper_pnl_usd"],
        "repeated_slots": repeated_slots,
        "repeated_slot_pnl_usd": repeated_pnl,
        "repeated_slot_pnl_share": repeated_pnl_share,
    }


def grouped_rows(rows: Sequence[Mapping[str, Any]], key_name: str) -> dict[str, list[Mapping[str, Any]]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get(key_name) or "")].append(row)
    return grouped


def build_payload(
    *,
    v2_exit_json: Path = V2_EXIT_JSON,
    v2_plans_jsonl: Path = V2_PLANS_JSONL,
    generated_at_utc: Optional[str] = None,
) -> dict[str, Any]:
    exit_payload = read_json(v2_exit_json, {})
    plans = read_jsonl(v2_plans_jsonl)
    rows = enrich_exit_rows(rows_from_payload(exit_payload), plans)
    first_rows = first_rows_by_group(rows)
    all_summary = summarize_rows(rows)
    first_summary = summarize_rows(first_rows)
    token_rows = [
        build_quality_row(key, selected, group_type="token")
        for key, selected in sorted(grouped_rows(rows, "quality_group_key").items())
        if key
    ]
    city_rows = [
        build_quality_row(key, selected, group_type="city")
        for key, selected in sorted(grouped_rows(rows, "quality_city_key").items())
        if key
    ]
    verdict_counts = Counter(str(row.get("quality_verdict") or "unknown") for row in token_rows)
    city_verdict_counts = Counter(str(row.get("quality_verdict") or "unknown") for row in city_rows)
    repeat_pnl = round((safe_float(all_summary.get("paper_pnl_usd"), 0.0) or 0.0) - (safe_float(first_summary.get("paper_pnl_usd"), 0.0) or 0.0), 4)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_yes_lp_v2_quality_audit",
        "read_only": True,
        "paper_only": True,
        "source_paths": {
            "thermal_core_yes_lp_v2_exit_monitor": str(v2_exit_json),
            "thermal_core_yes_lp_v2_shadow_lab_plans": str(v2_plans_jsonl),
        },
        "policy": {
            "dedupe_scope": "first plan per strategy/local_date/icao/bucket/token/entry_price_band",
            "min_first_entry_closed_for_city_keep": MIN_FIRST_ENTRY_CLOSED_FOR_CITY_KEEP,
            "min_first_entry_win_rate": MIN_FIRST_ENTRY_WIN_RATE,
            "max_repeat_pnl_share_for_clean_edge": MAX_REPEAT_PNL_SHARE_FOR_CLEAN_EDGE,
            "orders_placed": False,
            "live_flags_changed": False,
            "legacy_yes_lp_ledger_touched": False,
        },
        "summary": {
            **all_summary,
            "first_entry_only_plans": first_summary["plans"],
            "first_entry_only_closed": first_summary["closed"],
            "first_entry_only_wins": first_summary["wins"],
            "first_entry_only_losses_or_flat": first_summary["losses_or_flat"],
            "first_entry_only_win_rate_closed": first_summary["win_rate_closed"],
            "first_entry_only_pnl_usd": first_summary["paper_pnl_usd"],
            "repeated_slots": max(0, len(rows) - len(first_rows)),
            "repeated_slot_pnl_usd": repeat_pnl,
            "token_groups": len(token_rows),
            "city_groups": len(city_rows),
            "token_quality_verdict_counts": dict(verdict_counts),
            "city_quality_verdict_counts": dict(city_verdict_counts),
            "orders_placed": False,
            "live_flags_changed": False,
            "legacy_yes_lp_ledger_touched": False,
        },
        "city_rows": city_rows,
        "token_rows": token_rows,
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core YES-LP v2 Quality Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only v2 quality audit**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- All-slot PnL: **{summary.get('paper_pnl_usd')}**",
        f"- First-entry-only PnL: **{summary.get('first_entry_only_pnl_usd')}**",
        f"- Repeated slots / PnL: **{summary.get('repeated_slots')} / {summary.get('repeated_slot_pnl_usd')}**",
        f"- All-slot win rate: **{summary.get('win_rate_closed')}**",
        f"- First-entry-only win rate: **{summary.get('first_entry_only_win_rate_closed')}**",
        f"- Token verdicts: `{summary.get('token_quality_verdict_counts')}`",
        f"- City verdicts: `{summary.get('city_quality_verdict_counts')}`",
        "",
        "## City Quality",
        "",
        "| Verdict | City | Plans | First | PnL all | PnL first | Repeat PnL | Win all | Win first | Reason |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("city_rows") or []:
        lines.append(
            f"| {row.get('quality_verdict')} | {row.get('city')} / {row.get('icao')} | {row.get('plans')} | "
            f"{row.get('first_entry_plans')} | {row.get('paper_pnl_usd')} | {row.get('first_entry_pnl_usd')} | "
            f"{row.get('repeated_slot_pnl_usd')} | {row.get('win_rate_closed')} | {row.get('first_entry_win_rate_closed')} | "
            f"{row.get('quality_reason')} |"
        )
    lines.extend(
        [
            "",
            "## Token Quality",
            "",
            "| Verdict | Strategy | City | Bucket | Band | Plans | First | PnL all | PnL first | Repeat slots |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in payload.get("token_rows") or []:
        lines.append(
            f"| {row.get('quality_verdict')} | {row.get('strategy')} | {row.get('city')} / {row.get('icao')} | "
            f"{row.get('bucket_c')} | {row.get('entry_price_band')} | {row.get('plans')} | "
            f"{row.get('first_entry_plans')} | {row.get('paper_pnl_usd')} | {row.get('first_entry_pnl_usd')} | "
            f"{row.get('repeated_slots')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


QUALITY_FIELDS = [
    "group_type",
    "quality_verdict",
    "quality_reason",
    "strategy",
    "icao",
    "city",
    "local_date",
    "bucket_c",
    "yes_token_id",
    "entry_price_band",
    "plans",
    "closed",
    "wins",
    "losses_or_flat",
    "win_rate_closed",
    "paper_pnl_usd",
    "first_entry_plans",
    "first_entry_closed",
    "first_entry_wins",
    "first_entry_losses_or_flat",
    "first_entry_win_rate_closed",
    "first_entry_pnl_usd",
    "repeated_slots",
    "repeated_slot_pnl_usd",
    "repeated_slot_pnl_share",
    "group_key",
]


def persist_payload(
    payload: Mapping[str, Any],
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    token_csv: Path = TOKEN_CSV,
) -> None:
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("city_rows") if isinstance(payload.get("city_rows"), list) else [], QUALITY_FIELDS)
    write_csv(token_csv, payload.get("token_rows") if isinstance(payload.get("token_rows"), list) else [], QUALITY_FIELDS)


def run_thermal_core_yes_lp_v2_quality_audit(
    *,
    v2_exit_json: Path = V2_EXIT_JSON,
    v2_plans_jsonl: Path = V2_PLANS_JSONL,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    token_csv: Path = TOKEN_CSV,
) -> dict[str, Any]:
    payload = build_payload(v2_exit_json=v2_exit_json, v2_plans_jsonl=v2_plans_jsonl)
    persist_payload(
        payload,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        token_csv=token_csv,
    )
    return payload


def main() -> int:
    payload = run_thermal_core_yes_lp_v2_quality_audit()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_yes_lp_v2_quality_audit "
        f"pnl={summary.get('paper_pnl_usd')} "
        f"first_pnl={summary.get('first_entry_only_pnl_usd')} "
        f"repeat_slots={summary.get('repeated_slots')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
