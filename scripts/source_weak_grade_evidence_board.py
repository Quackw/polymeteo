#!/usr/bin/env python3
"""Classify weak runtime-source rows for simulation evidence.

Some cities should stay money-blocked because runtime source grade is D/C, but
they can still be useful for shadow simulations when the settlement actual is
fresh, the active bucket is scanned, and the market is visible. This read-only
board keeps that distinction explicit.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
SOURCE_RESPONSE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
REPAIR_PROGRESS_JSON = ANALYSIS_DIR / "source_runtime_repair_progress.json"
SOURCE_TAIL_JSON = ANALYSIS_DIR / "source_tail_evidence_board.json"
FORWARD_TRACKER_JSON = ANALYSIS_DIR / "source_forward_target_tracker.json"

OUTPUT_JSON = ANALYSIS_DIR / "source_weak_grade_evidence_board.json"
OUTPUT_MD = ANALYSIS_DIR / "source_weak_grade_evidence_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "source_weak_grade_evidence_board.csv"
JOURNAL_JSONL = ANALYSIS_DIR / "source_weak_grade_evidence_journal.jsonl"

WATCH_ICAOS = {"KBKF", "KMIA", "RPLL", "SAEZ", "SBGR", "OEJN", "FACT", "OPKC"}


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


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or row.get("ICAO") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def split_flags(value: Any) -> set[str]:
    if isinstance(value, list):
        return {str(item) for item in value if str(item)}
    return {item for item in str(value or "").replace(";", "|").split("|") if item}


def source_grade(row: Mapping[str, Any]) -> str:
    return str(row.get("source_grade") or row.get("runtime_source_grade") or "").strip().upper()[:1]


def classify_row(source: Mapping[str, Any], progress: Mapping[str, Any], tail: Mapping[str, Any]) -> tuple[str, list[str], str]:
    grade = source_grade(source) or source_grade(progress)
    obs_age = safe_float(source.get("fastest_obs_age_min"))
    wu_age = safe_float(source.get("wu_age_min"))
    market_count = safe_float(source.get("open_child_market_count"), 0.0) or 0.0
    actual_scanned = source.get("actual_bucket_scanned") is True
    issues = split_flags(source.get("issues")) | split_flags(progress.get("sample_blockers")) | split_flags(tail.get("sample_blockers"))
    flags = split_flags(source.get("source_flags"))

    blockers: list[str] = []
    if grade not in {"C", "D", "F"}:
        return "not_weak_grade", [], "normal source quality; no weak-grade evidence needed"
    if obs_age is None or obs_age > 20:
        blockers.append(f"actual_not_fresh:{obs_age}")
    if wu_age is None or wu_age > 20:
        blockers.append(f"wu_not_fresh:{wu_age}")
    if not actual_scanned:
        blockers.append("actual_bucket_not_scanned")
    if market_count <= 0:
        blockers.append("market_not_visible")

    hard_flags = {"wu_metar_divergence", "pws_metar_divergence"}
    if hard_flags & flags:
        blockers.append("hard_live_source_divergence")
    if "missing_closeout_evidence_mode" in issues:
        blockers.append("missing_closeout_evidence_mode")

    if not blockers and grade == "C":
        return "closeout_or_shadow_evidence_ok", [], "usable for shadow evidence; needs closeout proof before money"
    if not blockers and grade in {"D", "F"}:
        if {"stale_metar", "taf_conflict", "nowcast_conflict"} & flags:
            return "settlement_actual_shadow_ok_money_blocked", [], "fresh settlement actual is usable for simulations; money remains blocked until grade A/B"
        return "weak_grade_shadow_ok_money_blocked", [], "usable for simulations only; money remains blocked"
    return "repair_required_before_simulation", blockers, "repair runtime source before counting this city as clean simulation evidence"


def build_payload(
    *,
    source_response_json: Path = SOURCE_RESPONSE_JSON,
    repair_progress_json: Path = REPAIR_PROGRESS_JSON,
    source_tail_json: Path = SOURCE_TAIL_JSON,
    forward_tracker_json: Path = FORWARD_TRACKER_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    source_map = by_icao(read_json(source_response_json))
    progress_map = by_icao(read_json(repair_progress_json))
    tail_map = by_icao(read_json(source_tail_json))
    forward_map = by_icao(read_json(forward_tracker_json))

    icaos = sorted(WATCH_ICAOS | set(progress_map) | set(tail_map))
    out_rows: list[dict[str, Any]] = []
    for icao in icaos:
        source = source_map.get(icao, {})
        progress = progress_map.get(icao, {})
        tail = tail_map.get(icao, {})
        if not source and not progress and not tail:
            continue
        status, blockers, meaning = classify_row(source, progress, tail)
        if status == "not_weak_grade" and icao not in WATCH_ICAOS:
            continue
        out_rows.append(
            {
                "icao": icao,
                "city": source.get("city") or progress.get("city") or tail.get("city") or icao,
                "weak_grade_status": status,
                "meaning": meaning,
                "source_grade": source_grade(source) or source_grade(progress),
                "fastest_obs_age_min": source.get("fastest_obs_age_min"),
                "wu_age_min": source.get("wu_age_min"),
                "metar_age_min": source.get("metar_age_min"),
                "actual_bucket": source.get("actual_bucket"),
                "actual_bucket_scanned": source.get("actual_bucket_scanned"),
                "open_child_market_count": source.get("open_child_market_count"),
                "source_flags": sorted(split_flags(source.get("source_flags"))),
                "issues": sorted(split_flags(source.get("issues"))),
                "repair_status": progress.get("repair_status"),
                "repair_lane": progress.get("repair_lane"),
                "consecutive_pass": progress.get("consecutive_pass"),
                "required_clean_samples": progress.get("required_clean_samples"),
                "sample_blockers": sorted(set(blockers) | split_flags(progress.get("sample_blockers"))),
                "forward_action": forward_map.get(icao, {}).get("work_action"),
                "forward_quality_score": forward_map.get(icao, {}).get("quality_score"),
                "money_allowed_by_this_report": False,
            }
        )

    order = {
        "repair_required_before_simulation": 0,
        "settlement_actual_shadow_ok_money_blocked": 1,
        "weak_grade_shadow_ok_money_blocked": 2,
        "closeout_or_shadow_evidence_ok": 3,
        "not_weak_grade": 4,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("weak_grade_status")), 9), str(row.get("icao"))))
    by_status = Counter(str(row.get("weak_grade_status")) for row in out_rows)
    simulation_ok = [
        row.get("icao")
        for row in out_rows
        if row.get("weak_grade_status")
        in {"settlement_actual_shadow_ok_money_blocked", "weak_grade_shadow_ok_money_blocked", "closeout_or_shadow_evidence_ok", "not_weak_grade"}
    ]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "source_weak_grade_evidence_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_weak_grade_status": dict(by_status),
            "simulation_evidence_ok_icaos": simulation_ok,
            "repair_required_icaos": [row.get("icao") for row in out_rows if row.get("weak_grade_status") == "repair_required_before_simulation"],
            "money_allowed_by_this_report": False,
        },
        "rows": out_rows,
        "source_paths": {
            "source_response_json": str(source_response_json),
            "repair_progress_json": str(repair_progress_json),
            "source_tail_json": str(source_tail_json),
            "forward_tracker_json": str(forward_tracker_json),
            "journal_jsonl": str(JOURNAL_JSONL),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Source Weak Grade Evidence Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. Simulation/shadow evidence only; no money permission.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By status: `{summary.get('by_weak_grade_status')}`",
        f"- Simulation evidence OK: `{summary.get('simulation_evidence_ok_icaos')}`",
        f"- Repair required: `{summary.get('repair_required_icaos')}`",
        "",
        "| Status | ICAO | City | Grade | Actual | WU age | Blockers | Meaning |",
        "|---|---:|---|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        blockers = ", ".join(str(item) for item in row.get("sample_blockers") or []) or "—"
        lines.append(
            "| {status} | `{icao}` | {city} | {grade} | {actual} | {wu} | {blockers} | {meaning} |".format(
                status=row.get("weak_grade_status"),
                icao=row.get("icao"),
                city=row.get("city"),
                grade=row.get("source_grade") or "—",
                actual=row.get("actual_bucket") or "—",
                wu=row.get("wu_age_min") if row.get("wu_age_min") is not None else "—",
                blockers=blockers,
                meaning=row.get("meaning"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "weak_grade_status",
    "icao",
    "city",
    "source_grade",
    "fastest_obs_age_min",
    "wu_age_min",
    "metar_age_min",
    "actual_bucket",
    "actual_bucket_scanned",
    "open_child_market_count",
    "repair_status",
    "repair_lane",
    "consecutive_pass",
    "required_clean_samples",
    "forward_action",
    "forward_quality_score",
    "money_allowed_by_this_report",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))
    with JOURNAL_JSONL.open("a", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {
                    "timestamp_utc": payload.get("generated_at_utc"),
                    "summary": payload.get("summary"),
                    "rows": [
                        {
                            "icao": row.get("icao"),
                            "status": row.get("weak_grade_status"),
                            "grade": row.get("source_grade"),
                            "blockers": row.get("sample_blockers"),
                        }
                        for row in payload.get("rows") or []
                        if isinstance(row, Mapping)
                    ],
                },
                ensure_ascii=False,
                sort_keys=True,
            )
            + "\n"
        )


def main() -> None:
    payload = build_payload()
    write_outputs(payload)
    summary = payload.get("summary", {})
    print(
        "source_weak_grade_evidence_board "
        f"rows={summary.get('rows')} "
        f"status={summary.get('by_weak_grade_status')} "
        f"sim_ok={summary.get('simulation_evidence_ok_icaos')}"
    )


if __name__ == "__main__":
    main()
