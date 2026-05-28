#!/usr/bin/env python3
"""Build a read-only autopsy for the Wellington/NZWN bucket-flip case."""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
WATCH_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_watch.json"
SIM_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_strategy_simulator.json"
EXIT_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_exit_monitor.json"
QUOTE_JSON = ANALYSIS_DIR / "thermal_core_quote_enricher.json"
CITY_REVIEW_JSON = ANALYSIS_DIR / "thermal_core_city_group_review.json"
QUOTE_CACHE_JSON = data_file("polymarket_connection_quote_cache.json")
SIGNAL_JOURNAL_JSONL = data_file("thermal_core_bucket_flip_signal_journal.jsonl")
PLANS_JSONL = data_file("thermal_core_bucket_flip_strategy_plans.jsonl")
MISSED_JSONL = data_file("thermal_core_bucket_flip_missed_entry_journal.jsonl")

OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_wellington_autopsy.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_wellington_autopsy.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_wellington_autopsy.csv"

ICAO = "NZWN"


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def read_jsonl(path: Path) -> list[Mapping[str, Any]]:
    if not path.exists():
        return []
    output: list[Mapping[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, Mapping):
            output.append(row)
    return output


def rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def nzwn(items: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [row for row in items if str(row.get("icao") or "").upper() == ICAO]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def summarize_prices(watch_rows: Sequence[Mapping[str, Any]], missed_rows: Sequence[Mapping[str, Any]], plan_rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    prices = [row.get("watch_price") for row in watch_rows if row.get("watch_price") is not None]
    missed_prices = [row.get("entry_price") for row in missed_rows if row.get("entry_price") is not None]
    plan_prices = [row.get("entry_price") for row in plan_rows if row.get("entry_price") is not None]
    return {
        "watch_prices": prices,
        "missed_entry_prices": missed_prices,
        "paper_plan_entry_prices": plan_prices,
        "min_watch_price": min(prices) if prices else None,
        "max_watch_price": max(prices) if prices else None,
    }


def verdict(*, watch_rows: Sequence[Mapping[str, Any]], missed_rows: Sequence[Mapping[str, Any]], plan_rows: Sequence[Mapping[str, Any]]) -> tuple[str, str, str]:
    if plan_rows:
        return (
            "paper_captured_after_loop_fix",
            "The minute loop created a paper Bucket Flip plan, but only at the floor price; keep this as evidence, not live.",
            "Add earlier pressure detection so the system sees Wellington before the lock/near-zero phase.",
        )
    if missed_rows and watch_rows:
        return (
            "seen_too_late",
            "The detector sees the pattern, but entry prices are below the paper minimum.",
            "Add earlier pressure detection and keep minute history running.",
        )
    if watch_rows:
        return (
            "watch_only",
            "The watch layer sees Wellington but no paper plan/missed row was written.",
            "Inspect simulator thresholds and journal append rules.",
        )
    return (
        "not_detected",
        "No current Wellington Bucket Flip watch row was found.",
        "Inspect runtime lock conditions and Polymarket bucket mapping.",
    )


def build_payload() -> Dict[str, Any]:
    watch_rows = nzwn(rows(read_json(WATCH_JSON, {})))
    quote_rows = nzwn(rows(read_json(QUOTE_JSON, {})))
    city_review_rows = nzwn(rows(read_json(CITY_REVIEW_JSON, {})))
    quote_cache_rows = nzwn(rows(read_json(QUOTE_CACHE_JSON, {})))
    signal_rows = nzwn(read_jsonl(SIGNAL_JOURNAL_JSONL))
    plan_rows = nzwn(read_jsonl(PLANS_JSONL))
    missed_rows = nzwn(read_jsonl(MISSED_JSONL))
    exit_rows = nzwn(rows(read_json(EXIT_JSON, {})))
    status, diagnosis, next_action = verdict(watch_rows=watch_rows, missed_rows=missed_rows, plan_rows=plan_rows)
    return {
        "schema_version": 1,
        "mode": "thermal_core_wellington_autopsy",
        "read_only": True,
        "icao": ICAO,
        "city": "Wellington",
        "source_paths": {
            "watch": str(WATCH_JSON),
            "simulator": str(SIM_JSON),
            "exit_monitor": str(EXIT_JSON),
            "quote_enricher": str(QUOTE_JSON),
            "city_group_review": str(CITY_REVIEW_JSON),
            "quote_cache": str(QUOTE_CACHE_JSON),
            "signal_journal": str(SIGNAL_JOURNAL_JSONL),
            "plans": str(PLANS_JSONL),
            "missed": str(MISSED_JSONL),
        },
        "summary": {
            "status": status,
            "diagnosis": diagnosis,
            "next_action": next_action,
            "watch_rows": len(watch_rows),
            "signal_journal_rows": len(signal_rows),
            "paper_plan_rows": len(plan_rows),
            "missed_rows": len(missed_rows),
            "exit_rows": len(exit_rows),
            "quote_enricher_rows": len(quote_rows),
            "quote_cache_rows": len(quote_cache_rows),
            "actions": dict(Counter(str(row.get("action") or row.get("strategy") or "unknown") for row in watch_rows + missed_rows + plan_rows)),
            **summarize_prices(watch_rows, missed_rows, plan_rows),
        },
        "watch_rows": watch_rows,
        "signal_rows": signal_rows[-20:],
        "paper_plan_rows": plan_rows[-20:],
        "missed_rows": missed_rows[-20:],
        "exit_rows": exit_rows[-20:],
        "quote_rows": quote_rows,
        "city_review_rows": city_review_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Wellington Bucket Flip Autopsy",
        "",
        "Mode: **read-only autopsy**. No orders, no live flags.",
        "",
        "## Verdict",
        "",
        f"- Status: **{summary.get('status')}**",
        f"- Diagnosis: {summary.get('diagnosis')}",
        f"- Next action: {summary.get('next_action')}",
        "",
        "## Evidence",
        "",
        f"- Watch rows: **{summary.get('watch_rows')}**",
        f"- Signal journal rows: **{summary.get('signal_journal_rows')}**",
        f"- Paper plan rows: **{summary.get('paper_plan_rows')}**",
        f"- Missed rows: **{summary.get('missed_rows')}**",
        f"- Quote cache rows: **{summary.get('quote_cache_rows')}**",
        f"- Watch prices: `{summary.get('watch_prices')}`",
        f"- Paper plan entry prices: `{summary.get('paper_plan_entry_prices')}`",
        f"- Missed entry prices: `{summary.get('missed_entry_prices')}`",
        "",
        "## Watch Rows",
        "",
        "| Action | Side | Bucket | Watch price | Printed YES | Upper YES | Reason |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("watch_rows") or []:
        lines.append(
            f"| {row.get('action')} | {row.get('side')} | {row.get('actual_market_bucket')} | "
            f"{row.get('watch_price')} | {row.get('printed_yes')} | {row.get('upper_yes')} | {row.get('reason')} |"
        )
    lines.extend(["", "## Paper Plans", "", "| Strategy | Side | Bucket | Entry | Target | Stop | Timestamp |", "|---|---|---:|---:|---:|---:|---|"])
    for row in payload.get("paper_plan_rows") or []:
        lines.append(
            f"| {row.get('strategy')} | {row.get('side')} | {row.get('bucket_c')} | {row.get('entry_price')} | "
            f"{row.get('target_exit_price')} | {row.get('stop_price')} | {row.get('timestamp_utc')} |"
        )
    lines.extend(["", "## Missed Entries", "", "| Strategy | Side | Bucket | Entry | Reason | Timestamp |", "|---|---|---:|---:|---|---|"])
    for row in payload.get("missed_rows") or []:
        lines.append(
            f"| {row.get('strategy')} | {row.get('side')} | {row.get('bucket_c')} | {row.get('entry_price')} | "
            f"{row.get('missed_reason')} | {row.get('timestamp_utc')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, payload: Mapping[str, Any]) -> None:
    fields = ["kind", "strategy", "action", "side", "bucket_c", "entry_price", "watch_price", "reason", "timestamp_utc"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for kind, key in (("watch", "watch_rows"), ("plan", "paper_plan_rows"), ("missed", "missed_rows")):
            for row in payload.get(key) or []:
                writer.writerow({"kind": kind, **dict(row)})


def run_thermal_core_wellington_autopsy(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload)
    return payload


def main() -> int:
    payload = run_thermal_core_wellington_autopsy()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_wellington_autopsy "
        f"status={summary.get('status')} "
        f"plans={summary.get('paper_plan_rows')} "
        f"missed={summary.get('missed_rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
