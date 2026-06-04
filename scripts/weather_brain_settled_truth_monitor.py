#!/usr/bin/env python3
"""Settled-truth monitor for weather-brain QA.

This is a small read-only automation layer. It watches the weather-brain truth
audit and gap repair board for the current focus cohort and for any newly active
P0/P1 repairs after truth arrives.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
TRUTH_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
GAP_REPAIR_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"

STATE_JSONL = data_file("weather_brain_settled_truth_monitor_seen.jsonl")
OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_settled_truth_monitor.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_settled_truth_monitor.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_settled_truth_monitor.csv"

DEFAULT_FOCUS_ICAOS = ("KATL", "KLGA", "CYYZ", "KBKF", "KORD", "KMIA")
SCORED_VERDICTS = {"exact_hit", "runner_up_hit", "neighbor_miss", "wrong_bucket", "context_only_not_claimed"}
MISS_VERDICTS = {"neighbor_miss", "wrong_bucket"}
ACTIVE_PRIORITIES = {"P0", "P1"}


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


def iter_jsonl(path: Path) -> Iterable[Mapping[str, Any]]:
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
            if isinstance(row, Mapping):
                yield row


def seen_keys(path: Path) -> set[str]:
    return {str(row.get("settled_key") or "") for row in iter_jsonl(path) if row.get("settled_key")}


def append_seen(path: Path, settled_rows: Sequence[Mapping[str, Any]], generated_at_utc: str) -> int:
    existing = seen_keys(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    appended = 0
    with path.open("a", encoding="utf-8") as handle:
        for row in settled_rows:
            key = str(row.get("settled_key") or "")
            if not key or key in existing:
                continue
            record = {
                "seen_at_utc": generated_at_utc,
                "settled_key": key,
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "audit_verdict": row.get("audit_verdict"),
                "primary_bucket": row.get("primary_bucket"),
                "truth_bucket": row.get("truth_bucket"),
                "bucket_error": row.get("bucket_error"),
            }
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            existing.add(key)
            appended += 1
    return appended


def latest_truth_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        key = str(row.get("detected_at_utc") or row.get("snapshot_hour_utc") or "")
        old_key = str((out.get(icao) or {}).get("detected_at_utc") or (out.get(icao) or {}).get("snapshot_hour_utc") or "")
        if icao not in out or key >= old_key:
            out[icao] = row
    return out


def latest_gap_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def settled_key(row: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("snapshot_key") or row.get("detected_at_utc") or row.get("snapshot_hour_utc") or ""),
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
            str(row.get("primary_bucket") or ""),
            str(row.get("truth_bucket") or ""),
            str(row.get("audit_verdict") or ""),
        ]
    )


def monitor_status(audit_verdict: str, priority: str) -> str:
    if priority in ACTIVE_PRIORITIES:
        return "active_repair_after_truth"
    if audit_verdict in MISS_VERDICTS:
        return "truth_miss_review"
    if audit_verdict in {"exact_hit", "runner_up_hit"}:
        return "truth_confirmed_usable"
    if audit_verdict == "pending_truth":
        return "waiting_for_truth"
    if audit_verdict == "context_only_not_claimed":
        return "context_only_scored"
    return "truth_state_watch"


def build_payload(
    *,
    truth_audit_json: Path = TRUTH_AUDIT_JSON,
    gap_repair_json: Path = GAP_REPAIR_JSON,
    state_jsonl: Path = STATE_JSONL,
    focus_icaos: Sequence[str] = DEFAULT_FOCUS_ICAOS,
    append_state: bool = True,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    truth_by_icao = latest_truth_by_icao(read_json(truth_audit_json))
    gap_by_icao = latest_gap_by_icao(read_json(gap_repair_json))
    focus_set = {icao.upper() for icao in focus_icaos}
    seen = seen_keys(state_jsonl)

    out_rows: list[dict[str, Any]] = []
    for icao in sorted(focus_set | set(truth_by_icao) | set(gap_by_icao)):
        truth = truth_by_icao.get(icao, {})
        gap = gap_by_icao.get(icao, {})
        audit_verdict = str(truth.get("audit_verdict") or gap.get("truth_audit_verdict") or "pending_truth")
        priority = str(gap.get("priority") or "P2")
        key = settled_key(truth) if audit_verdict in SCORED_VERDICTS else ""
        row = {
            "icao": icao,
            "city": truth.get("city") or gap.get("city"),
            "local_date": truth.get("local_date") or gap.get("local_date"),
            "focus_city": icao in focus_set,
            "monitor_status": monitor_status(audit_verdict, priority),
            "priority": priority,
            "audit_verdict": audit_verdict,
            "primary_bucket": truth.get("primary_bucket") or gap.get("primary_bucket"),
            "truth_bucket": truth.get("truth_bucket") or gap.get("truth_bucket"),
            "bucket_error": truth.get("bucket_error") if truth else gap.get("bucket_error"),
            "brain_verdict": truth.get("brain_verdict") or gap.get("brain_verdict"),
            "confidence": truth.get("confidence") or gap.get("confidence"),
            "heating_path": truth.get("heating_path") or gap.get("heating_path"),
            "brain_gaps": gap.get("brain_gaps") or [],
            "primary_repair": gap.get("primary_repair"),
            "why_this_bucket": truth.get("why_this_bucket") or gap.get("why_this_bucket"),
            "settled_key": key,
            "newly_settled": bool(key and key not in seen),
            "model_quality_only": True,
            "market_inputs_used": False,
            "strategy_inputs_used": False,
            "orders_sent": 0,
        }
        if row["focus_city"] or priority in ACTIVE_PRIORITIES or audit_verdict in MISS_VERDICTS:
            out_rows.append(row)

    newly_settled = [row for row in out_rows if row.get("newly_settled")]
    appended = append_seen(state_jsonl, newly_settled, generated) if append_state else 0
    active_repairs = [row for row in out_rows if row.get("priority") in ACTIVE_PRIORITIES]
    focus_rows = [row for row in out_rows if row.get("focus_city")]
    by_status = Counter(str(row.get("monitor_status")) for row in out_rows)
    by_focus_verdict = Counter(str(row.get("audit_verdict")) for row in focus_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_brain_settled_truth_monitor",
        "read_only": True,
        "model_quality_only": True,
        "market_inputs_used": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
        "summary": {
            "focus_icaos": sorted(focus_set),
            "focus_rows": len(focus_rows),
            "focus_pending_truth_icaos": sorted(row["icao"] for row in focus_rows if row.get("audit_verdict") == "pending_truth"),
            "focus_scored_icaos": sorted(row["icao"] for row in focus_rows if row.get("audit_verdict") in SCORED_VERDICTS),
            "newly_settled_icaos": sorted(row["icao"] for row in newly_settled),
            "newly_settled_appended": appended,
            "active_p0_icaos": sorted(row["icao"] for row in active_repairs if row.get("priority") == "P0"),
            "active_p1_icaos": sorted(row["icao"] for row in active_repairs if row.get("priority") == "P1"),
            "truth_miss_icaos": sorted(row["icao"] for row in out_rows if row.get("audit_verdict") in MISS_VERDICTS),
            "by_monitor_status": dict(by_status),
            "by_focus_audit_verdict": dict(by_focus_verdict),
            "automation_verdict": "repair_needed_after_truth" if active_repairs else "observe_until_truth",
        },
        "rows": sorted(
            out_rows,
            key=lambda row: (
                0 if row.get("priority") == "P0" else 1 if row.get("priority") == "P1" else 2,
                0 if row.get("focus_city") else 1,
                str(row.get("icao")),
            ),
        ),
        "source_paths": {
            "truth_audit_json": str(truth_audit_json),
            "gap_repair_json": str(gap_repair_json),
            "state_jsonl": str(state_jsonl),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Settled Truth Monitor",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **weather-brain truth observation only**. No prices, strategy boards, PnL, execution state, or orders.",
        "",
        f"- Focus ICAO: `{summary.get('focus_icaos')}`",
        f"- Focus pending truth: `{summary.get('focus_pending_truth_icaos')}`",
        f"- Focus scored: `{summary.get('focus_scored_icaos')}`",
        f"- Newly settled: `{summary.get('newly_settled_icaos')}`",
        f"- Active P0: `{summary.get('active_p0_icaos')}`",
        f"- Active P1: `{summary.get('active_p1_icaos')}`",
        f"- Truth misses: `{summary.get('truth_miss_icaos')}`",
        f"- Automation verdict: **{summary.get('automation_verdict')}**",
        "",
        "| ICAO | Focus | Status | Priority | Truth verdict | Primary | Truth | Error | Repair |",
        "|---|---:|---|---:|---|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| `{icao}` | {focus} | {status} | {priority} | {verdict} | {primary} | {truth} | {error} | {repair} |".format(
                icao=row.get("icao"),
                focus="yes" if row.get("focus_city") else "no",
                status=row.get("monitor_status"),
                priority=row.get("priority"),
                verdict=row.get("audit_verdict"),
                primary=row.get("primary_bucket"),
                truth=row.get("truth_bucket"),
                error=row.get("bucket_error"),
                repair=row.get("primary_repair"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "icao",
    "city",
    "local_date",
    "focus_city",
    "monitor_status",
    "priority",
    "audit_verdict",
    "primary_bucket",
    "truth_bucket",
    "bucket_error",
    "brain_verdict",
    "confidence",
    "heating_path",
    "brain_gaps",
    "primary_repair",
    "why_this_bucket",
    "newly_settled",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            flat = dict(row)
            flat["brain_gaps"] = ";".join(str(item) for item in row.get("brain_gaps") or [])
            writer.writerow(flat)


def run_weather_brain_settled_truth_monitor() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_settled_truth_monitor()
    summary = payload["summary"]
    print(
        "weather_brain_settled_truth_monitor "
        f"focus_pending={summary['focus_pending_truth_icaos']} "
        f"newly_settled={summary['newly_settled_icaos']} "
        f"active_p0={summary['active_p0_icaos']} active_p1={summary['active_p1_icaos']} "
        f"verdict={summary['automation_verdict']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
