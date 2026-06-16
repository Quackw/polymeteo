#!/usr/bin/env python3
"""Concrete execution board for source-quality repairs.

Read-only. Turns runtime repair progress into exact repair actions for the
remaining source tails so the operator sees what to do next per city.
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
PROGRESS_JSON = ANALYSIS_DIR / "source_runtime_repair_progress.json"
WORKLIST_JSON = ANALYSIS_DIR / "source_runtime_repair_worklist.json"
TAIL_JSON = ANALYSIS_DIR / "source_runtime_tail_drilldown.json"
OUTPUT_JSON = ANALYSIS_DIR / "source_quality_execution_board.json"
OUTPUT_MD = ANALYSIS_DIR / "source_quality_execution_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "source_quality_execution_board.csv"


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
        icao = str(row.get("icao") or "").upper()
        if icao:
            out[icao] = row
    return out


def issue_list(row: Mapping[str, Any] | None) -> list[str]:
    if not row:
        return []
    issues = row.get("issues")
    if isinstance(issues, list):
        return [str(item) for item in issues if str(item)]
    return [item for item in str(issues or "").replace(";", "|").split("|") if item]


def preferred_weather_brain_action(worklist: Mapping[str, Any] | None) -> str:
    if not worklist:
        return ""
    return str(
        worklist.get("weather_brain_next_action")
        or worklist.get("weather_brain_recommended_action")
        or worklist.get("next_action")
        or ""
    ).strip()


def action_for(progress: Mapping[str, Any], worklist: Mapping[str, Any] | None, tail: Mapping[str, Any] | None) -> tuple[str, str]:
    blockers = [str(item) for item in progress.get("sample_blockers") or []]
    issues = set(issue_list(worklist) + issue_list(tail))
    repair_lane = str(progress.get("repair_lane") or "")
    weather_brain_action = preferred_weather_brain_action(worklist)
    if progress.get("repair_status") == "repair_ready_to_clear_to_watch":
        return "clear_to_watch_review", "remove from repair queue after one more board refresh; keep watch/shadow only"
    if repair_lane == "source_c_evidence_upgrade":
        return (
            "source_c_evidence_upgrade",
            str(weather_brain_action or "use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean"),
        )
    if (
        repair_lane == "weak_runtime_source_repair"
        and weather_brain_action
        and ("source_conflict" in issues or "taf" in weather_brain_action.lower() or "observed-source" in weather_brain_action.lower())
    ):
        return "repair_source_context_then_grade", weather_brain_action
    if "runtime_grade_not_AB" in blockers and "stale_or_weak_issue_still_present" in blockers:
        if "source_conflict" in issues:
            return "resolve_source_conflict_then_grade", "compare settlement actual vs runtime actual and pin preferred source before grade lift"
        return "repair_runtime_grade", "refresh runtime actual path so grade becomes A/B and stale/weak flags disappear"
    if "runtime_grade_not_AB" in blockers:
        return "repair_runtime_grade", "promote only after runtime source grade is A/B for required clean samples"
    if "stale_or_weak_issue_still_present" in blockers:
        return "remove_stale_weak_flag", "fix stale METAR/nearby support flag or mark it advisory-only if settlement fact is clean"
    if blockers:
        return "clear_sample_blockers", "; ".join(blockers)
    return "monitor_clean_samples", "collect required clean samples before money review"


def execution_priority(progress: Mapping[str, Any], action: str) -> str:
    if action == "clear_to_watch_review":
        return "P2"
    if action in {"monitor_clean_samples", "source_c_evidence_upgrade"}:
        return "P2"
    if str(progress.get("repair_status") or "") == "still_blocked":
        return "P1"
    explicit = str(progress.get("priority") or "").strip().upper()
    return explicit if explicit in {"P0", "P1", "P2"} else "P2"


def build_payload(generated_at_utc: str | None = None) -> dict[str, Any]:
    progress_rows = rows(read_json(PROGRESS_JSON))
    work_map = by_icao(read_json(WORKLIST_JSON))
    tail_map = by_icao(read_json(TAIL_JSON))
    out_rows = []
    for progress in progress_rows:
        icao = str(progress.get("icao") or "").upper()
        if not icao:
            continue
        work = work_map.get(icao)
        tail = tail_map.get(icao)
        action, action_detail = action_for(progress, work, tail)
        out_rows.append(
            {
                "icao": icao,
                "city": progress.get("city"),
                "repair_status": progress.get("repair_status"),
                "repair_lane": progress.get("repair_lane"),
                "priority": execution_priority(progress, action),
                "action": action,
                "action_detail": action_detail,
                "runtime_source_grade": progress.get("runtime_source_grade"),
                "passport_source_grade": progress.get("passport_source_grade"),
                "fastest_obs_age_min": progress.get("fastest_obs_age_min"),
                "city_qc_age_min": progress.get("city_qc_age_min"),
                "consecutive_pass": progress.get("consecutive_pass"),
                "required_clean_samples": progress.get("required_clean_samples"),
                "sample_blockers": progress.get("sample_blockers") or [],
                "source_flags": (tail or {}).get("source_flags"),
                "issues": issue_list(work),
                "money_allowed_by_this_report": False,
            }
        )
    order = {
        "repair_source_context_then_grade": 0,
        "resolve_source_conflict_then_grade": 1,
        "source_c_evidence_upgrade": 2,
        "repair_runtime_grade": 3,
        "remove_stale_weak_flag": 4,
        "clear_sample_blockers": 5,
        "monitor_clean_samples": 6,
        "clear_to_watch_review": 7,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("action")), 9), str(row.get("priority") or "P9"), str(row.get("icao"))))
    by_action = Counter(str(row.get("action")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "source_quality_execution_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_action": dict(by_action),
            "still_blocked": sum(1 for row in out_rows if row.get("repair_status") == "still_blocked"),
            "ready_to_clear": sum(1 for row in out_rows if row.get("repair_status") == "repair_ready_to_clear_to_watch"),
            "top_repairs": [
                {
                    "icao": row.get("icao"),
                    "action": row.get("action"),
                    "grade": row.get("runtime_source_grade"),
                    "blockers": row.get("sample_blockers"),
                }
                for row in out_rows[:6]
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "progress_json": str(PROGRESS_JSON),
            "worklist_json": str(WORKLIST_JSON),
            "tail_json": str(TAIL_JSON),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Source Quality Execution Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- By action: `{s.get('by_action')}`",
        f"- Still blocked: **{s.get('still_blocked')}**; ready to clear: **{s.get('ready_to_clear')}**",
        "",
        "| Action | ICAO | City | Status | Grade | Samples | Blockers | Detail |",
        "|---|---:|---|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping):
            blockers = ", ".join(str(item) for item in row.get("sample_blockers") or []) or "—"
            lines.append(
                "| {action} | `{icao}` | {city} | {status} | {grade} | {passed}/{required} | {blockers} | {detail} |".format(
                    action=row.get("action"),
                    icao=row.get("icao"),
                    city=row.get("city"),
                    status=row.get("repair_status"),
                    grade=row.get("runtime_source_grade"),
                    passed=row.get("consecutive_pass"),
                    required=row.get("required_clean_samples"),
                    blockers=blockers,
                    detail=row.get("action_detail"),
                )
            )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "action",
    "icao",
    "city",
    "repair_status",
    "repair_lane",
    "priority",
    "runtime_source_grade",
    "fastest_obs_age_min",
    "city_qc_age_min",
    "consecutive_pass",
    "required_clean_samples",
    "sample_blockers",
    "source_flags",
    "action_detail",
]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                flat = dict(row)
                flat["sample_blockers"] = ";".join(str(item) for item in row.get("sample_blockers") or [])
                writer.writerow(flat)


def run_source_quality_execution_board(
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


def main() -> None:
    payload = run_source_quality_execution_board()
    s = payload["summary"]
    print(
        "source_quality_execution_board "
        f"rows={s['rows']} still_blocked={s['still_blocked']} ready={s['ready_to_clear']}"
    )


if __name__ == "__main__":
    main()
