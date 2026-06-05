#!/usr/bin/env python3
"""Reconcile source repair tails with temperature-core source blockers.

This board separates three cases that look similar in broad dashboards:

- real runtime source repair: brain-quality confidence must stay blocked until repair clears;
- cleared/normal watch: source is no longer the blocker, even if late/context
  boards still show warnings;
- late/closeout/context-only rows: useful for learning, not source repair.

Read-only: no live flags, no limits, no orders.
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
TEMP_CORE_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
SOURCE_RESPONSE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
WORKLIST_JSON = ANALYSIS_DIR / "source_runtime_repair_worklist.json"
PROGRESS_JSON = ANALYSIS_DIR / "source_runtime_repair_progress.json"
CLEARANCE_JSON = ANALYSIS_DIR / "source_runtime_repair_clearance_review.json"
CITY_MONEY_JSON = ANALYSIS_DIR / "city_money_readiness_board.json"
CORE_ERROR_JSON = ANALYSIS_DIR / "core_error_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "source_core_blocker_reconciliation_board.json"
OUTPUT_MD = ANALYSIS_DIR / "source_core_blocker_reconciliation_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "source_core_blocker_reconciliation_board.csv"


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
    data = payload.get("rows")
    return [row for row in data if isinstance(row, Mapping)] if isinstance(data, list) else []


def norm_icao(row: Mapping[str, Any]) -> str:
    return str(row.get("icao") or row.get("ICAO") or "").strip().upper()


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if icao:
            out[icao] = row
    return out


def split_flags(value: Any) -> set[str]:
    if isinstance(value, list):
        return {str(item) for item in value if str(item)}
    return {item for item in str(value or "").replace(";", "|").split("|") if item}


def safe_float(value: Any) -> float | None:
    if value in (None, "", "n/a"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def safe_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def source_blocker_set(core: Mapping[str, Any]) -> set[str]:
    return {str(item) for item in core.get("core_blockers") or [] if str(item)}


def source_core_temperature_mismatch(core: Mapping[str, Any] | None, source: Mapping[str, Any] | None) -> dict[str, Any]:
    source_bucket = safe_int((source or {}).get("actual_bucket"))
    core_day_bucket = safe_int((core or {}).get("day_max_bucket"))
    core_current_bucket = safe_int((core or {}).get("current_bucket"))
    source_day_max_c = safe_float((source or {}).get("day_max_c"))
    core_day_max_c = safe_float((core or {}).get("day_max_c"))
    bucket_delta_candidates = [
        abs(source_bucket - candidate)
        for candidate in (core_day_bucket, core_current_bucket)
        if source_bucket is not None and candidate is not None
    ]
    temp_delta = abs(source_day_max_c - core_day_max_c) if source_day_max_c is not None and core_day_max_c is not None else None
    bucket_delta = min(bucket_delta_candidates) if bucket_delta_candidates else None
    is_mismatch = (bucket_delta is not None and bucket_delta >= 2) or (temp_delta is not None and temp_delta >= 0.8)
    return {
        "source_actual_bucket": source_bucket,
        "core_day_max_bucket": core_day_bucket,
        "core_current_bucket": core_current_bucket,
        "source_day_max_c": source_day_max_c,
        "core_day_max_c": core_day_max_c,
        "source_core_bucket_delta": bucket_delta,
        "source_core_day_max_delta_c": round(temp_delta, 3) if temp_delta is not None else None,
        "source_core_temp_mismatch": is_mismatch,
    }


def source_repair_reason(
    *,
    core: Mapping[str, Any] | None,
    source: Mapping[str, Any] | None,
    work: Mapping[str, Any] | None,
    progress: Mapping[str, Any] | None,
    clearance: Mapping[str, Any] | None,
    city_money: Mapping[str, Any] | None,
) -> tuple[str, str, str]:
    core_verdict = str((core or {}).get("core_verdict") or "")
    blockers = source_blocker_set(core or {})
    issues = split_flags((source or {}).get("issues"))
    clearance_verdict = str((clearance or {}).get("clearance_verdict") or "")
    repair_status = str((progress or {}).get("repair_status") or "")
    city_money_status = str((city_money or {}).get("money_status") or "")
    repair_lane = str((work or progress or city_money or {}).get("repair_lane") or "")
    core_source_grade = str((core or {}).get("source_grade") or "")
    core_conflict_class = str((core or {}).get("source_conflict_class") or "")
    advisory_conflict = core_conflict_class in {
        "advisory_taf_mapping_conflict",
        "advisory_nowcast_conflict",
        "candidate_for_advisory_downgrade",
        "grade_only_watch",
    }
    temp_mismatch = source_core_temperature_mismatch(core, source)
    hard_current_source_block = core_verdict == "blocked_source" and (
        core_source_grade in {"D", "F"}
        or "weak_source_grade_D_live_block" in issues
        or (core_conflict_class == "hard_source_conflict")
        or ("source_conflict" in issues and not advisory_conflict)
        or any(item.startswith("source_grade:") or item.startswith("source_status:") for item in blockers)
    )

    if clearance_verdict == "clear_to_watch":
        if hard_current_source_block:
            return (
                "stale_clearance_current_source_block",
                "clearance is stale against current source evidence; live source still blocks brain confidence",
                "rerun source repair/clearance review after current source conflict clears",
            )
        if core_verdict == "blocked_late":
            return (
                "cleared_normal_watch",
                "source repair is cleared; remaining blocker is only late timing/context, not source confidence",
                "keep normal quality watch, do not count as source repair",
            )
        if city_money_status == "blocked_repair":
            return (
                "board_state_mismatch",
                "clearance says watch, but downstream readiness still says blocked_repair",
                "refresh downstream readiness boards or align source status terminology",
            )
        return (
            "cleared_normal_watch",
            "source repair is cleared; remaining blockers are timing/context/model quality",
            "keep normal quality watch, do not count as source repair",
        )

    if work or progress:
        if repair_status == "still_blocked":
            return (
                "runtime_repair_active",
                "source layer is actively blocking core brain-quality confidence",
                "repair runtime/source, then collect clean samples",
            )
        if repair_status == "collecting_clean_samples":
            return (
                "clean_sample_collection",
                "source is not cleared yet; clean samples are being counted",
                "wait for required clean cycles before moving to watch",
            )
        if repair_status == "repair_ready_to_clear_to_watch":
            return (
                "clearance_ready",
                "source repair sample threshold passed",
                "run clearance review and persist clear-to-watch",
            )

    if "closeout_mode_active" in issues or "forecast_above_daymax_post_peak_edge" in issues:
        return (
            "late_closeout_context",
            "source is usable for closeout/learning, but the trade window is late",
            "use for lessons only; wait for next local heating window",
        )

    if core_verdict == "blocked_late":
        return (
            "late_not_source_repair",
            "core blocked this by time/phase, not runtime source repair",
            "do not repair source; wait for active session and fresh pre-signal",
        )

    if blockers == {"note:source_status:warning"} or (not repair_lane and "preview_blocked" in issues):
        return (
            "warning_not_brain_source_block",
            "broad source warning exists, but no runtime repair lane is active",
            "keep watch; only block brain-quality confidence if current source evidence also fails",
        )

    if core_verdict == "blocked_source" and repair_lane in {"watch_repair", "evidence_repair"}:
        if temp_mismatch.get("source_core_temp_mismatch"):
            return (
                "source_temp_trace_mismatch",
                "source response and temperature core disagree on the observed temperature bucket",
                "align source response, day-state, and feature trace before trusting brain bucket",
            )
        return (
            "source_evidence_watch",
            "core blocks brain-quality confidence on source evidence quality, but this is not runtime repair",
            "collect/refresh source evidence and keep quality watch until core source grade clears",
        )

    if core_verdict == "blocked_source" and core_source_grade == "D" and city_money_status == "blocked_repair":
        if temp_mismatch.get("source_core_temp_mismatch"):
            return (
                "source_temp_trace_mismatch",
                "source response and temperature core disagree on the observed temperature bucket",
                "align source response, day-state, and feature trace before trusting brain bucket",
            )
        return (
            "source_evidence_watch",
            "core source grade is D for brain-quality confidence, but no runtime repair row is active",
            "collect source proof or align downstream watch_repair evidence before clearing brain confidence",
        )

    if core_verdict == "blocked_source":
        if temp_mismatch.get("source_core_temp_mismatch"):
            return (
                "source_temp_trace_mismatch",
                "source response and temperature core disagree on the observed temperature bucket",
                "align source response, day-state, and feature trace before trusting brain bucket",
            )
        return (
            "core_source_block_without_repair_lane",
            "core says source-blocked but no runtime repair worklist row exists",
            "inspect source flags and align core blocker taxonomy",
        )

    return (
        "normal_context",
        "no active source repair relationship found",
        "normal monitoring",
    )


def build_payload(
    *,
    temp_core_json: Path = TEMP_CORE_JSON,
    source_response_json: Path = SOURCE_RESPONSE_JSON,
    worklist_json: Path = WORKLIST_JSON,
    progress_json: Path = PROGRESS_JSON,
    clearance_json: Path = CLEARANCE_JSON,
    city_money_json: Path = CITY_MONEY_JSON,
    core_error_json: Path = CORE_ERROR_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    core_map = by_icao(read_json(temp_core_json))
    source_map = by_icao(read_json(source_response_json))
    work_map = by_icao(read_json(worklist_json))
    progress_map = by_icao(read_json(progress_json))
    clearance_map = by_icao(read_json(clearance_json))
    city_money_map = by_icao(read_json(city_money_json))
    error_map = by_icao(read_json(core_error_json))
    interesting = set(work_map) | set(progress_map) | set(clearance_map)
    interesting |= {icao for icao, row in core_map.items() if str(row.get("core_verdict")) in {"blocked_source", "blocked_late"}}
    interesting |= {icao for icao, row in city_money_map.items() if str(row.get("money_status")) == "blocked_repair"}

    out_rows: list[dict[str, Any]] = []
    for icao in sorted(interesting):
        core = core_map.get(icao)
        source = source_map.get(icao)
        work = work_map.get(icao)
        progress = progress_map.get(icao)
        clearance = clearance_map.get(icao)
        city_money = city_money_map.get(icao)
        temp_mismatch = source_core_temperature_mismatch(core, source)
        category, reason, next_action = source_repair_reason(
            core=core,
            source=source,
            work=work,
            progress=progress,
            clearance=clearance,
            city_money=city_money,
        )
        out_rows.append(
            {
                "icao": icao,
                "city": (core or source or work or city_money or {}).get("city"),
                "category": category,
                "reason": reason,
                "next_action": next_action,
                "core_verdict": (core or {}).get("core_verdict"),
                "core_blockers": sorted(source_blocker_set(core or {})),
                "source_grade": (source or work or {}).get("source_grade") or (work or {}).get("runtime_source_grade"),
                "source_issues": sorted(split_flags((source or {}).get("issues"))),
                **temp_mismatch,
                "repair_lane": (work or progress or city_money or {}).get("repair_lane"),
                "repair_status": (progress or {}).get("repair_status"),
                "consecutive_pass": (progress or {}).get("consecutive_pass"),
                "required_clean_samples": (progress or {}).get("required_clean_samples"),
                "clearance_verdict": (clearance or {}).get("clearance_verdict"),
                "city_money_status": (city_money or {}).get("money_status"),
                "city_operational_status": (city_money or {}).get("operational_status"),
                "core_error_type": (error_map.get(icao) or {}).get("error_type"),
                "brain_quality_only_report": True,
            }
        )

    order = {
        "runtime_repair_active": 0,
        "core_source_block_without_repair_lane": 1,
        "source_evidence_watch": 2,
        "source_temp_trace_mismatch": 2,
        "stale_clearance_current_source_block": 2,
        "board_state_mismatch": 3,
        "clean_sample_collection": 4,
        "clearance_ready": 5,
        "late_closeout_context": 6,
        "late_not_source_repair": 7,
        "warning_not_brain_source_block": 8,
        "cleared_normal_watch": 9,
        "normal_context": 10,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("category")), 99), str(row.get("icao"))))
    by_category = Counter(str(row.get("category")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "source_core_blocker_reconciliation_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_category": dict(by_category),
            "runtime_repair_active_icaos": [row["icao"] for row in out_rows if row.get("category") == "runtime_repair_active"],
            "clean_sample_collection_icaos": [row["icao"] for row in out_rows if row.get("category") == "clean_sample_collection"],
            "cleared_normal_watch_icaos": [row["icao"] for row in out_rows if row.get("category") == "cleared_normal_watch"],
            "late_not_source_repair_icaos": [row["icao"] for row in out_rows if row.get("category") == "late_not_source_repair"],
            "late_closeout_context_icaos": [row["icao"] for row in out_rows if row.get("category") == "late_closeout_context"],
            "source_evidence_watch_icaos": [row["icao"] for row in out_rows if row.get("category") == "source_evidence_watch"],
            "source_temp_trace_mismatch_icaos": [
                row["icao"] for row in out_rows if row.get("category") == "source_temp_trace_mismatch"
            ],
            "stale_clearance_current_source_block_icaos": [
                row["icao"] for row in out_rows if row.get("category") == "stale_clearance_current_source_block"
            ],
            "core_source_block_without_repair_lane_icaos": [row["icao"] for row in out_rows if row.get("category") == "core_source_block_without_repair_lane"],
            "board_state_mismatch_icaos": [row["icao"] for row in out_rows if row.get("category") == "board_state_mismatch"],
        },
        "rows": out_rows,
        "source_paths": {
            "temp_core_json": str(temp_core_json),
            "source_response_json": str(source_response_json),
            "worklist_json": str(worklist_json),
            "progress_json": str(progress_json),
            "clearance_json": str(clearance_json),
            "city_money_json": str(city_money_json),
            "core_error_json": str(core_error_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Source/Core Blocker Reconciliation Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only reconciliation**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- By category: `{s.get('by_category')}`",
        f"- Runtime repair active: `{s.get('runtime_repair_active_icaos')}`",
        f"- Clean sample collection: `{s.get('clean_sample_collection_icaos')}`",
        f"- Cleared normal watch: `{s.get('cleared_normal_watch_icaos')}`",
        f"- Source evidence watch: `{s.get('source_evidence_watch_icaos')}`",
        f"- Core-source without repair lane: `{s.get('core_source_block_without_repair_lane_icaos')}`",
        "",
        "| Category | ICAO | City | Core | Source | Repair | Clearance | Downstream readiness | Next action |",
        "|---|---:|---|---|---:|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {category} | `{icao}` | {city} | {core} | {source} | {repair} | {clearance} | {money} | {action} |".format(
                category=row.get("category"),
                icao=row.get("icao"),
                city=row.get("city"),
                core=row.get("core_verdict"),
                source=row.get("source_grade"),
                repair=row.get("repair_status") or row.get("repair_lane"),
                clearance=row.get("clearance_verdict"),
                money=row.get("city_money_status"),
                action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "category",
    "icao",
    "city",
    "core_verdict",
    "core_blockers",
    "source_grade",
    "source_issues",
    "repair_lane",
    "repair_status",
    "consecutive_pass",
    "required_clean_samples",
    "clearance_verdict",
    "city_money_status",
    "city_operational_status",
    "core_error_type",
    "reason",
    "next_action",
    "brain_quality_only_report",
]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                flat = dict(row)
                flat["core_blockers"] = ";".join(str(item) for item in row.get("core_blockers") or [])
                flat["source_issues"] = ";".join(str(item) for item in row.get("source_issues") or [])
                writer.writerow(flat)


def run_source_core_blocker_reconciliation_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> int:
    payload = run_source_core_blocker_reconciliation_board()
    s = payload["summary"]
    print(
        "source_core_blocker_reconciliation_board "
        f"rows={s['rows']} categories={s['by_category']} repair={s['runtime_repair_active_icaos']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
