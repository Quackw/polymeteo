#!/usr/bin/env python3
"""Progress board for bucket-hold upper-NO passport collection.

This read-only board tracks the narrow safe lane requested for proof building:
weather brain bucket-hold, upper-NO strategy, and complete deal passports.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.weather_market_inertia_deal_passport_board import read_json, read_jsonl, safe_float  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
DEAL_PASSPORT_JSON = ANALYSIS_DIR / "weather_market_inertia_deal_passport_board.json"
PASSPORT_JOURNAL_JSONL = ANALYSIS_DIR / "weather_market_inertia_deal_passport_journal.jsonl"
STRATEGY_ALIGNMENT_JSON = ANALYSIS_DIR / "weather_brain_strategy_alignment_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_bucket_hold_passport_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_bucket_hold_passport_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_bucket_hold_passport_board.csv"

BUCKET_HOLD_VERDICT = "brain_bucket_hold_market_catchup"
SUPPORTED_GATES = {"weather_brain_bucket_hold_supported", "weather_brain_runner_supported"}
UPPER_NO_STRATEGIES = {"pre_peak_stall_upper_NO", "post_peak_upper_NO"}
MILESTONES = (10, 20)


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def row_key(row: Mapping[str, Any]) -> tuple[str, str, str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("local_date") or ""),
        str(row.get("strategy") or ""),
        str(row.get("side") or "NO").upper(),
        str(row.get("strategy_bucket") or ""),
    )


def primary_bucket(row: Mapping[str, Any]) -> float | None:
    for key in ("brain_primary_bucket", "weather_primary_bucket", "primary_bucket"):
        value = safe_float(row.get(key))
        if value is not None:
            return value
    return None


def is_upper_bucket(row: Mapping[str, Any]) -> bool:
    strategy_bucket = safe_float(row.get("strategy_bucket"))
    primary = primary_bucket(row)
    return strategy_bucket is not None and primary is not None and strategy_bucket > primary


def alignment_targets(payload: Mapping[str, Any]) -> dict[tuple[str, str, str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str, str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        if str(row.get("brain_verdict") or "") != BUCKET_HOLD_VERDICT:
            continue
        if str(row.get("weather_brain_gate") or "") not in SUPPORTED_GATES:
            continue
        if str(row.get("strategy") or "") not in UPPER_NO_STRATEGIES or str(row.get("side") or "").upper() != "NO":
            continue
        if not is_upper_bucket(row):
            continue
        out.setdefault(row_key(row), row)
    return out


def is_bucket_hold_upper_no(row: Mapping[str, Any], targets: Mapping[tuple[str, str, str, str, str], Mapping[str, Any]]) -> bool:
    if row_key(row) in targets:
        return True
    return (
        str(row.get("brain_verdict") or "") == BUCKET_HOLD_VERDICT
        and str(row.get("weather_brain_gate") or "") in SUPPORTED_GATES
        and str(row.get("strategy") or "") in UPPER_NO_STRATEGIES
        and str(row.get("side") or "NO").upper() == "NO"
        and is_upper_bucket(row)
    )


def compact(row: Mapping[str, Any], *, target: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return {
        "icao": row.get("icao"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": row.get("side") or "NO",
        "strategy_bucket": row.get("strategy_bucket"),
        "weather_primary_bucket": row.get("weather_primary_bucket") or row.get("brain_primary_bucket") or (target or {}).get("brain_primary_bucket"),
        "brain_verdict": row.get("brain_verdict") or (target or {}).get("brain_verdict"),
        "weather_brain_gate": row.get("weather_brain_gate") or (target or {}).get("weather_brain_gate"),
        "entry_passport_status": row.get("entry_passport_status"),
        "assessment_lane": row.get("assessment_lane"),
        "closeout_status": row.get("closeout_status"),
        "entry_no_price": row.get("entry_no_price"),
        "best_no_ask": row.get("best_no_ask"),
        "no_pool_size": row.get("no_pool_size"),
        "paper_pnl_usd": row.get("paper_pnl_usd"),
        "missing_entry_passport_fields": row.get("missing_entry_passport_fields"),
        "research_only_reasons": row.get("research_only_reasons"),
        "passport_source": row.get("passport_source") or row.get("journal_source"),
    }


def build_rows(
    *,
    deal_passport_payload: Mapping[str, Any],
    passport_journal_rows: Sequence[Mapping[str, Any]],
    strategy_alignment_payload: Mapping[str, Any],
) -> list[dict[str, Any]]:
    targets = alignment_targets(strategy_alignment_payload)
    merged: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
    for row in [*rows(deal_passport_payload), *passport_journal_rows]:
        if not is_bucket_hold_upper_no(row, targets):
            continue
        key = row_key(row)
        item = compact(row, target=targets.get(key))
        current = merged.get(key)
        if current is None:
            merged[key] = item
            continue
        current_rank = (current.get("assessment_lane") == "main_assessment_ready", current.get("entry_passport_status") == "complete_entry_passport")
        item_rank = (item.get("assessment_lane") == "main_assessment_ready", item.get("entry_passport_status") == "complete_entry_passport")
        if item_rank > current_rank:
            merged[key] = item
    out = list(merged.values())
    out.sort(key=lambda row: (str(row.get("local_date")), str(row.get("icao")), str(row.get("strategy_bucket"))), reverse=True)
    return out


def summarize(out_rows: Sequence[Mapping[str, Any]], target_rows: int) -> dict[str, Any]:
    complete_entry = [row for row in out_rows if row.get("entry_passport_status") == "complete_entry_passport"]
    main_ready = [row for row in out_rows if row.get("assessment_lane") == "main_assessment_ready"]
    closed = [row for row in out_rows if row.get("closeout_status") not in (None, "", "pending_truth")]
    pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in main_ready), 4)
    by_closeout = Counter(str(row.get("closeout_status") or "pending_or_missing") for row in out_rows)
    by_gate = Counter(str(row.get("weather_brain_gate") or "missing") for row in out_rows)
    return {
        "target_strategy_alignment_rows": target_rows,
        "passport_rows": len(out_rows),
        "complete_entry_passport_rows": len(complete_entry),
        "main_assessment_ready_rows": len(main_ready),
        "closed_rows": len(closed),
        "trusted_bucket_hold_paper_pnl_usd": pnl,
        "rows_to_10_complete_entry": max(0, 10 - len(complete_entry)),
        "rows_to_20_complete_entry": max(0, 20 - len(complete_entry)),
        "rows_to_10_main_ready": max(0, 10 - len(main_ready)),
        "rows_to_20_main_ready": max(0, 20 - len(main_ready)),
        "by_closeout_status": dict(by_closeout.most_common(10)),
        "by_weather_brain_gate": dict(by_gate.most_common(10)),
        "top_missing_entry_fields": dict(
            Counter(field for row in out_rows for field in (row.get("missing_entry_passport_fields") or [])).most_common(10)
        ),
        "next_action": "collect bucket-hold upper-NO complete entry passports until 10-20 rows are available",
    }


def build_payload(
    *,
    deal_passport_json: Path = DEAL_PASSPORT_JSON,
    passport_journal_jsonl: Path = PASSPORT_JOURNAL_JSONL,
    strategy_alignment_json: Path = STRATEGY_ALIGNMENT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    strategy_alignment = read_json(strategy_alignment_json)
    target_rows = len(alignment_targets(strategy_alignment))
    out_rows = build_rows(
        deal_passport_payload=read_json(deal_passport_json),
        passport_journal_rows=read_jsonl(passport_journal_jsonl, max_lines=50000),
        strategy_alignment_payload=strategy_alignment,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_bucket_hold_passport_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "telegram_sent": 0,
        "summary": summarize(out_rows, target_rows),
        "rows": out_rows,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "count_live_pnl": False,
        },
        "source_paths": {
            "deal_passport_json": str(deal_passport_json),
            "passport_journal_jsonl": str(passport_journal_jsonl),
            "strategy_alignment_json": str(strategy_alignment_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Bucket-Hold Passport Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only bucket-hold upper-NO passport tracker**. No live flags, no Telegram, no orders.",
        "",
        f"- Target rows from strategy alignment: **{s.get('target_strategy_alignment_rows')}**",
        f"- Passport rows: **{s.get('passport_rows')}**",
        f"- Complete entry passports: **{s.get('complete_entry_passport_rows')}**",
        f"- Main-ready closed passports: **{s.get('main_assessment_ready_rows')}**",
        f"- Trusted bucket-hold paper PnL: **{s.get('trusted_bucket_hold_paper_pnl_usd')}**",
        f"- Rows to 10/20 complete entry: **{s.get('rows_to_10_complete_entry')}/{s.get('rows_to_20_complete_entry')}**",
        f"- Rows to 10/20 main-ready: **{s.get('rows_to_10_main_ready')}/{s.get('rows_to_20_main_ready')}**",
        f"- Closeout: `{s.get('by_closeout_status')}`",
        f"- Gates: `{s.get('by_weather_brain_gate')}`",
        f"- Missing fields: `{s.get('top_missing_entry_fields')}`",
        "",
        "| ICAO | Date | Strategy | Bucket | Brain | Entry | Best NO | Depth | Passport | Lane | PnL |",
        "|---:|---:|---|---:|---|---:|---:|---:|---|---|---:|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            f"| `{row.get('icao')}` | {row.get('local_date')} | {row.get('strategy')} | "
            f"{row.get('strategy_bucket')} | {row.get('brain_verdict')} | {row.get('entry_no_price')} | "
            f"{row.get('best_no_ask')} | {row.get('no_pool_size')} | {row.get('entry_passport_status')} | "
            f"{row.get('assessment_lane')} | {row.get('paper_pnl_usd')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "icao",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "weather_primary_bucket",
    "brain_verdict",
    "weather_brain_gate",
    "entry_passport_status",
    "assessment_lane",
    "closeout_status",
    "entry_no_price",
    "best_no_ask",
    "no_pool_size",
    "paper_pnl_usd",
    "passport_source",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, out_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in out_rows:
            writer.writerow(dict(row))


def run_weather_market_inertia_bucket_hold_passport_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_bucket_hold_passport_board()
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_bucket_hold_passport_board "
        f"complete={s.get('complete_entry_passport_rows')} "
        f"main_ready={s.get('main_assessment_ready_rows')} "
        f"to10={s.get('rows_to_10_complete_entry')} report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
