#!/usr/bin/env python3
"""Normalized gate for whether the weather brain may trust source inputs.

This board keeps source gating explicit and detached from settlement mechanics.
It summarizes the effective brain-grade, normalized conflict class, runtime
repair state, and the final allow/hold verdict for each ICAO.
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
SOURCE_CONFLICT_JSON = ANALYSIS_DIR / "source_conflict_resolution_board.json"
TEMP_CORE_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
RUNTIME_PROGRESS_JSON = ANALYSIS_DIR / "source_runtime_repair_progress.json"
CLEARANCE_JSON = ANALYSIS_DIR / "source_runtime_repair_clearance_review.json"
BRAIN_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "brain_source_gate_board.json"
OUTPUT_MD = ANALYSIS_DIR / "brain_source_gate_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "brain_source_gate_board.csv"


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


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or row.get("ICAO") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def gate_verdict(
    source_gate: str,
    temp_core_verdict: str,
    repair_status: str,
    clearance_verdict: str,
) -> tuple[bool, str]:
    if clearance_verdict in {"clear_to_watch", "clear_to_watch_with_evidence_note"} and source_gate == "advisory_watch":
        return True, "cleared_after_sampling"
    if repair_status == "still_blocked":
        return False, "runtime_repair_active"
    if source_gate == "source_repair_required":
        return False, "normalized_source_gate_hold"
    if temp_core_verdict in {"blocked_source", "blocked_missing_trace"}:
        return False, temp_core_verdict
    if repair_status == "collecting_clean_samples":
        return True, "advisory_watch_sampling"
    if source_gate == "advisory_watch":
        return True, "advisory_watch"
    return True, "source_clear"


def build_payload(
    *,
    source_conflict_json: Path = SOURCE_CONFLICT_JSON,
    temp_core_json: Path = TEMP_CORE_JSON,
    runtime_progress_json: Path = RUNTIME_PROGRESS_JSON,
    clearance_json: Path = CLEARANCE_JSON,
    brain_json: Path = BRAIN_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    source_map = by_icao(read_json(source_conflict_json))
    temp_map = by_icao(read_json(temp_core_json))
    progress_map = by_icao(read_json(runtime_progress_json))
    clearance_map = by_icao(read_json(clearance_json))
    brain_map = by_icao(read_json(brain_json))
    icaos = sorted(set(source_map) | set(temp_map) | set(progress_map) | set(clearance_map) | set(brain_map))
    out_rows: list[dict[str, Any]] = []
    for icao in icaos:
        source = source_map.get(icao, {})
        temp = temp_map.get(icao, {})
        progress = progress_map.get(icao, {})
        clearance = clearance_map.get(icao, {})
        brain = brain_map.get(icao, {})
        gate = str(source.get("brain_gate_recommendation") or "")
        temp_verdict = str(temp.get("core_verdict") or "")
        repair_status = str(progress.get("repair_status") or "")
        clearance_verdict = str(clearance.get("clearance_verdict") or "")
        allow_brain, final_gate = gate_verdict(gate, temp_verdict, repair_status, clearance_verdict)
        out_rows.append(
            {
                "icao": icao,
                "city": source.get("city") or temp.get("city") or brain.get("city"),
                "local_date": brain.get("local_date") or temp.get("local_date"),
                "source_role": source.get("source_role"),
                "primary_observed_source": source.get("primary_observed_source"),
                "settlement_reference_source": source.get("settlement_reference_source"),
                "effective_brain_grade": source.get("effective_brain_grade"),
                "conflict_class": source.get("conflict_class"),
                "brain_gate_recommendation": gate,
                "brain_gate_confidence_cap": source.get("brain_gate_confidence_cap"),
                "brain_gate_reason": source.get("brain_gate_reason"),
                "temperature_core_verdict": temp_verdict,
                "runtime_repair_lane": progress.get("repair_lane"),
                "runtime_repair_status": repair_status,
                "clearance_verdict": clearance_verdict,
                "allow_brain": allow_brain,
                "final_gate_status": final_gate,
                "required_repair": progress.get("repair_lane")
                or ("refresh_temperature_trace" if temp_verdict == "blocked_missing_trace" else source.get("brain_gate_reason")),
            }
        )
    out_rows.sort(key=lambda row: (not bool(row.get("allow_brain")), str(row.get("icao"))))
    by_gate = Counter(str(row.get("final_gate_status") or "") for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "brain_source_gate_board",
        "read_only": True,
        "summary": {
            "rows": len(out_rows),
            "allow_brain_rows": sum(1 for row in out_rows if row.get("allow_brain") is True),
            "hold_rows": sum(1 for row in out_rows if row.get("allow_brain") is not True),
            "by_final_gate_status": dict(by_gate),
            "holding_icaos": [row.get("icao") for row in out_rows if row.get("allow_brain") is not True],
        },
        "rows": out_rows,
        "source_paths": {
            "source_conflict_json": str(source_conflict_json),
            "temp_core_json": str(temp_core_json),
            "runtime_progress_json": str(runtime_progress_json),
            "clearance_json": str(clearance_json),
            "brain_json": str(brain_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Brain Source Gate Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Allow brain: **{summary.get('allow_brain_rows')}**",
        f"- Hold: **{summary.get('hold_rows')}**",
        f"- Final gate statuses: `{summary.get('by_final_gate_status')}`",
        "",
        "| ICAO | Final gate | Allow | Grade | Conflict | Temp core | Repair | Clearance |",
        "|---:|---|---:|---:|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping):
            lines.append(
                "| `{icao}` | {gate} | {allow} | {grade} | {conflict} | {temp} | {repair} | {clearance} |".format(
                    icao=row.get("icao"),
                    gate=row.get("final_gate_status"),
                    allow="yes" if row.get("allow_brain") else "no",
                    grade=row.get("effective_brain_grade"),
                    conflict=row.get("conflict_class"),
                    temp=row.get("temperature_core_verdict"),
                    repair=row.get("runtime_repair_status") or "",
                    clearance=row.get("clearance_verdict") or "",
                )
            )
    return "\n".join(lines) + "\n"


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    fields = [
        "icao",
        "city",
        "local_date",
        "source_role",
        "primary_observed_source",
        "settlement_reference_source",
        "effective_brain_grade",
        "conflict_class",
        "brain_gate_recommendation",
        "brain_gate_confidence_cap",
        "brain_gate_reason",
        "temperature_core_verdict",
        "runtime_repair_lane",
        "runtime_repair_status",
        "clearance_verdict",
        "allow_brain",
        "final_gate_status",
        "required_repair",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow({field: row.get(field) for field in fields})


def run_brain_source_gate_board() -> dict[str, Any]:
    payload = build_payload()
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, OUTPUT_CSV)
    return payload


def main() -> int:
    payload = run_brain_source_gate_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
