#!/usr/bin/env python3
"""Deal-passport audit for market-inertia watch rows.

This board does not promote, trade, or change risk. It answers one narrow
question: which observed rows have enough point-in-time evidence to be counted
outside research-only analysis?
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EARLY_WATCH_JSON = ANALYSIS_DIR / "weather_market_inertia_early_watch_board.json"
RAW_CLOSEOUT_JSON = ANALYSIS_DIR / "weather_market_inertia_raw_watch_closeout_board.json"
PRE_SIGNAL_CLOSEOUT_JSON = ANALYSIS_DIR / "weather_market_inertia_pre_signal_closeout_board.json"
PASSPORT_JOURNAL_JSONL = ANALYSIS_DIR / "weather_market_inertia_deal_passport_journal.jsonl"

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_deal_passport_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_deal_passport_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_deal_passport_board.csv"

REQUIRED_ENTRY_FIELDS = (
    "icao",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "weather_primary_bucket",
    "entry_no_price",
    "best_no_ask",
    "no_token_id",
    "no_pool_size",
    "signal_time_utc",
    "quote_time_utc",
    "signal_status",
    "timing_label",
    "quote_status",
)
RESEARCH_ONLY_STATUSES = {"cancelled", "not_active", "weakened"}
RESEARCH_ONLY_PERMISSIONS = {"paper_blocked_after_fact_market_moved", "not_requested_pre_signal"}
RESEARCH_ONLY_WATCH_STATUSES = {
    "raw_after_fact_watch",
    "pre_cancelled_reprice_focus",
    "pre_signal_radar_watch",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def read_jsonl(path: Path, *, max_lines: int = 5000) -> list[Mapping[str, Any]]:
    if not path.exists():
        return []
    out: list[Mapping[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in lines[-max_lines:]:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, Mapping):
            out.append(row)
    return out


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def case_key(row: Mapping[str, Any], source: str) -> str:
    return "|".join(
        [
            source,
            str(row.get("icao") or "").strip().upper(),
            str(row.get("local_date") or "").strip(),
            str(row.get("strategy") or "").strip(),
            str(row.get("side") or "NO").strip().upper(),
            str(bucket_int(row.get("strategy_bucket")) or ""),
        ]
    )


def proof_value(row: Mapping[str, Any], field: str) -> Any:
    proof = row.get("current_executable_proof")
    if isinstance(proof, Mapping):
        return proof.get(field)
    return None


def passport_from_row(row: Mapping[str, Any], *, source: str) -> dict[str, Any]:
    signal_time = (
        row.get("execution_proof_captured_at_utc")
        or row.get("liquidity_snapshot_at_utc")
        or row.get("snapshot_at_utc")
        or row.get("signal_time_utc")
        or proof_value(row, "signal_time_utc")
    )
    quote_time = (
        row.get("liquidity_snapshot_at_utc")
        or row.get("snapshot_at_utc")
        or row.get("quote_time_utc")
        or proof_value(row, "quote_time_utc")
    )
    signal_status = (
        row.get("preflip_signal_status")
        or row.get("seed_signal_status")
        or row.get("signal_status")
        or proof_value(row, "signal_status")
    )
    timing_label = (
        row.get("timing_label")
        or row.get("paper_timing_label")
        or row.get("seed_timing_label")
        or proof_value(row, "timing_label")
    )
    quote_status = row.get("liquidity_snapshot_status") or row.get("quote_status") or proof_value(row, "quote_status")
    closeout_status = row.get("closeout_status")
    item = {
        "passport_case_key": case_key(row, source),
        "passport_source": source,
        "icao": str(row.get("icao") or "").strip().upper(),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": str(row.get("side") or "NO").upper(),
        "strategy_bucket": bucket_int(row.get("strategy_bucket")),
        "weather_primary_bucket": bucket_int(row.get("weather_primary_bucket")),
        "entry_no_price": safe_float(row.get("entry_no_price")),
        "best_no_ask": safe_float(row.get("best_no_ask")),
        "no_token_id": row.get("no_token_id"),
        "no_pool_size": safe_float(row.get("no_pool_size")),
        "signal_time_utc": signal_time,
        "quote_time_utc": quote_time,
        "signal_status": signal_status,
        "timing_label": timing_label,
        "quote_status": quote_status,
        "paper_permission": row.get("paper_permission"),
        "brain_verdict": row.get("brain_verdict"),
        "weather_brain_gate": row.get("weather_brain_gate"),
        "brain_primary_bucket": bucket_int(row.get("brain_primary_bucket")),
        "watch_status": row.get("watch_status"),
        "lane": row.get("lane"),
        "execution_proof_status": row.get("execution_proof_status"),
        "closeout_status": closeout_status,
        "truth_bucket": bucket_int(row.get("truth_bucket")),
        "truth_max_c": safe_float(row.get("truth_max_c")),
        "truth_source": row.get("truth_source"),
        "truth_detected_at_utc": row.get("truth_detected_at_utc") or row.get("detected_at_utc"),
        "paper_pnl_usd": safe_float(row.get("paper_pnl_usd")),
        "event_url": row.get("event_url"),
        "journal_recorded_at_utc": row.get("journal_recorded_at_utc"),
        "journal_source": row.get("journal_source"),
        "read_only": True,
    }
    missing = [field for field in REQUIRED_ENTRY_FIELDS if item.get(field) in (None, "")]
    research_reasons: list[str] = []
    if missing:
        research_reasons.append("missing_entry_passport_fields")
    if str(signal_status or "") in RESEARCH_ONLY_STATUSES:
        research_reasons.append("signal_cancelled_or_not_active")
    if str(item.get("paper_permission") or "") in RESEARCH_ONLY_PERMISSIONS:
        research_reasons.append("paper_permission_research_only")
    if str(item.get("watch_status") or "") in RESEARCH_ONLY_WATCH_STATUSES:
        research_reasons.append("watch_lane_research_only")
    if closeout_status in (None, "", "pending_truth"):
        research_reasons.append("settlement_pending_or_missing")
    item["missing_entry_passport_fields"] = missing
    item["entry_passport_status"] = "complete_entry_passport" if not missing else "incomplete_entry_passport"
    item["assessment_lane"] = "research_only" if research_reasons else "main_assessment_ready"
    item["research_only_reasons"] = research_reasons
    return item


def build_rows(
    *,
    early_watch_payload: Mapping[str, Any],
    raw_closeout_payload: Mapping[str, Any],
    pre_signal_closeout_payload: Mapping[str, Any],
    passport_journal_rows: Sequence[Mapping[str, Any]] = (),
) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for source, payload in (
        ("early_watch", early_watch_payload),
        ("raw_closeout", raw_closeout_payload),
        ("pre_signal_closeout", pre_signal_closeout_payload),
    ):
        for row in rows(payload):
            item = passport_from_row(row, source=source)
            merged[item["passport_case_key"]] = item
    for row in passport_journal_rows:
        item = passport_from_row(row, source="passport_journal")
        merged[item["passport_case_key"]] = item
    out = list(merged.values())
    out.sort(
        key=lambda row: (
            0 if row.get("assessment_lane") == "main_assessment_ready" else 1,
            str(row.get("icao")),
            str(row.get("local_date")),
            str(row.get("strategy")),
        )
    )
    return out


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    lanes = Counter(str(row.get("assessment_lane")) for row in out_rows)
    statuses = Counter(str(row.get("entry_passport_status")) for row in out_rows)
    reasons = Counter(reason for row in out_rows for reason in (row.get("research_only_reasons") or []))
    missing_fields = Counter(field for row in out_rows for field in (row.get("missing_entry_passport_fields") or []))
    return {
        "rows": len(out_rows),
        "main_assessment_ready_rows": lanes["main_assessment_ready"],
        "research_only_rows": lanes["research_only"],
        "complete_entry_passport_rows": statuses["complete_entry_passport"],
        "incomplete_entry_passport_rows": statuses["incomplete_entry_passport"],
        "by_assessment_lane": dict(sorted(lanes.items())),
        "by_entry_passport_status": dict(sorted(statuses.items())),
        "top_research_only_reasons": dict(reasons.most_common(12)),
        "top_missing_entry_fields": dict(missing_fields.most_common(12)),
        "top_main_ready_icaos": [
            str(row.get("icao"))
            for row in out_rows
            if row.get("assessment_lane") == "main_assessment_ready" and row.get("icao")
        ][:10],
        "next_action": "keep incomplete or research-only passports out of main model evaluation",
    }


def build_payload(
    *,
    early_watch_json: Path = EARLY_WATCH_JSON,
    raw_closeout_json: Path = RAW_CLOSEOUT_JSON,
    pre_signal_closeout_json: Path = PRE_SIGNAL_CLOSEOUT_JSON,
    passport_journal_jsonl: Path = PASSPORT_JOURNAL_JSONL,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    out_rows = build_rows(
        early_watch_payload=read_json(early_watch_json),
        raw_closeout_payload=read_json(raw_closeout_json),
        pre_signal_closeout_payload=read_json(pre_signal_closeout_json),
        passport_journal_rows=read_jsonl(passport_journal_jsonl),
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_deal_passport_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": summarize(out_rows),
        "rows": out_rows,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "money_lane_counter_changed": False,
        },
        "source_paths": {
            "early_watch_json": str(early_watch_json),
            "raw_closeout_json": str(raw_closeout_json),
            "pre_signal_closeout_json": str(pre_signal_closeout_json),
            "passport_journal_jsonl": str(passport_journal_jsonl),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Deal Passport",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only deal-passport audit**. No promotion, no live flags, no orders.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Main-ready / research-only: **{s.get('main_assessment_ready_rows')}/{s.get('research_only_rows')}**",
        f"- Complete / incomplete entry passports: **{s.get('complete_entry_passport_rows')}/{s.get('incomplete_entry_passport_rows')}**",
        f"- Research-only reasons: `{s.get('top_research_only_reasons')}`",
        f"- Missing entry fields: `{s.get('top_missing_entry_fields')}`",
        f"- Next action: **{s.get('next_action')}**",
        "",
        "| Lane | Passport | ICAO | Date | Strategy | Bucket | Entry NO | Best NO | Depth | Missing | Reasons |",
        "|---|---|---:|---:|---|---:|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping):
            lines.append(
                f"| {row.get('assessment_lane')} | {row.get('entry_passport_status')} | `{row.get('icao')}` | "
                f"{row.get('local_date')} | {row.get('strategy')} | {row.get('strategy_bucket')} | "
                f"{row.get('entry_no_price')} | {row.get('best_no_ask')} | {row.get('no_pool_size')} | "
                f"`{row.get('missing_entry_passport_fields')}` | `{row.get('research_only_reasons')}` |"
            )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "passport_case_key",
    "passport_source",
    "assessment_lane",
    "entry_passport_status",
    "missing_entry_passport_fields",
    "research_only_reasons",
    "icao",
    "city",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "weather_primary_bucket",
    "entry_no_price",
    "best_no_ask",
    "no_pool_size",
    "no_token_id",
    "signal_time_utc",
    "quote_time_utc",
    "signal_status",
    "timing_label",
    "quote_status",
    "paper_permission",
    "brain_verdict",
    "weather_brain_gate",
    "brain_primary_bucket",
    "watch_status",
    "lane",
    "execution_proof_status",
    "closeout_status",
    "truth_bucket",
    "truth_max_c",
    "truth_source",
    "truth_detected_at_utc",
    "paper_pnl_usd",
    "event_url",
    "journal_recorded_at_utc",
    "journal_source",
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


def run_weather_market_inertia_deal_passport_board(
    *,
    early_watch_json: Path = EARLY_WATCH_JSON,
    raw_closeout_json: Path = RAW_CLOSEOUT_JSON,
    pre_signal_closeout_json: Path = PRE_SIGNAL_CLOSEOUT_JSON,
    passport_journal_jsonl: Path = PASSPORT_JOURNAL_JSONL,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        early_watch_json=early_watch_json,
        raw_closeout_json=raw_closeout_json,
        pre_signal_closeout_json=pre_signal_closeout_json,
        passport_journal_jsonl=passport_journal_jsonl,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_deal_passport_board()
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_deal_passport_board "
        f"rows={s.get('rows')} main_ready={s.get('main_assessment_ready_rows')} "
        f"research_only={s.get('research_only_rows')} report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
