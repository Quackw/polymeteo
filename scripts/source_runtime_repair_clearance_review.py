#!/usr/bin/env python3
"""Review runtime-source repair progress before clearing cities to watch.

This is the human/operator review layer between "clean samples collected" and
"city can leave the repair queue". It is intentionally conservative and
read-only: it does not mutate passports, live flags, limits, or orders.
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


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PROGRESS_JSON = ANALYSIS_DIR / "source_runtime_repair_progress.json"
WORKLIST_JSON = ANALYSIS_DIR / "source_runtime_repair_worklist.json"
CITY_BOARD_JSON = ANALYSIS_DIR / "city_topic_closure_board.json"
CLEARANCE_STATE_JSON = ANALYSIS_DIR / "source_runtime_repair_clearance_state.json"

OUTPUT_JSON = ANALYSIS_DIR / "source_runtime_repair_clearance_review.json"
OUTPUT_MD = ANALYSIS_DIR / "source_runtime_repair_clearance_review.md"
OUTPUT_CSV = ANALYSIS_DIR / "source_runtime_repair_clearance_review.csv"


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


def clearance_state_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    state = payload.get("cleared_by_icao")
    if not isinstance(state, Mapping):
        return {}
    return {str(icao).upper(): row for icao, row in state.items() if isinstance(row, Mapping)}


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "n/a", "—"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def verdict_for(progress: Mapping[str, Any], worklist: Mapping[str, Any] | None) -> tuple[str, list[str], str]:
    status = str(progress.get("repair_status") or "")
    lane = str(progress.get("repair_lane") or "")
    blockers = list(progress.get("sample_blockers") or [])
    obs_age = safe_float(progress.get("fastest_obs_age_min"))
    runtime_grade = str(progress.get("sample_runtime_grade") or progress.get("runtime_source_grade") or "").upper()
    specific_next_action = str(progress.get("next_action") or (worklist or {}).get("next_action") or "").strip()
    if status == "still_blocked":
        return (
            "hold_repair",
            blockers or ["repair_sample_not_clean"],
            specific_next_action or "repair source/runtime before clearing",
        )
    if status == "collecting_clean_samples":
        return "continue_sampling", [], "keep collecting clean samples until required threshold"
    if status == "evidence_ready_for_review":
        return "clear_to_watch_with_evidence_note", [], "move to normal watch; keep source-C/evidence note before money"
    if status != "repair_ready_to_clear_to_watch":
        return "continue_sampling", [], "unknown progress state; keep sampling"
    if obs_age is None or obs_age >= 20:
        return "hold_repair", ["runtime_not_fresh_at_review"], "freshness slipped during clearance review"
    if lane in {"stale_actual_repair", "weak_runtime_source_repair"} and runtime_grade not in {"A", "B"}:
        return "hold_repair", ["runtime_grade_not_AB_at_review"], "runtime grade must be A/B before clearing source repair"
    if worklist and worklist.get("hard_source_live_blocked") is True:
        return "hold_repair", ["hard_source_live_blocked_at_review"], "hard-source block reappeared"
    return "clear_to_watch", [], "move from repair queue to normal watch/shadow review"


def should_keep_persisted_clearance(worklist_row: Mapping[str, Any] | None) -> bool:
    if not isinstance(worklist_row, Mapping):
        return True
    lane = str(worklist_row.get("repair_lane") or "").strip()
    return lane in {"", "monitor_ok"}


def build_payload(
    *,
    progress_json: Path = PROGRESS_JSON,
    worklist_json: Path = WORKLIST_JSON,
    city_board_json: Path = CITY_BOARD_JSON,
    clearance_state_json: Path = CLEARANCE_STATE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    progress = read_json(progress_json)
    worklist_map = by_icao(read_json(worklist_json))
    city_board = read_json(city_board_json)
    city_map = by_icao(city_board)
    previous_cleared = clearance_state_by_icao(read_json(clearance_state_json))
    has_current_worklist = bool(worklist_map)
    out_rows: list[dict[str, Any]] = []
    active_rows: list[dict[str, Any]] = []
    persisted_rows: list[dict[str, Any]] = []
    seen_icaos: set[str] = set()
    for row in rows(progress):
        icao = norm_icao(row)
        if not icao:
            continue
        if has_current_worklist and icao not in worklist_map:
            continue
        seen_icaos.add(icao)
        worklist_row = worklist_map.get(icao)
        verdict, blockers, action = verdict_for(row, worklist_row)
        city_row = city_map.get(icao, {})
        active_rows.append(
            {
                "icao": icao,
                "city": row.get("city") or (worklist_row or {}).get("city") or city_row.get("city"),
                "repair_lane": row.get("repair_lane"),
                "repair_status": row.get("repair_status"),
                "clearance_verdict": verdict,
                "clearance_blockers": blockers,
                "consecutive_pass": row.get("consecutive_pass"),
                "required_clean_samples": row.get("required_clean_samples"),
                "runtime_source_grade": row.get("runtime_source_grade"),
                "sample_runtime_grade": row.get("sample_runtime_grade") or row.get("runtime_source_grade"),
                "runtime_grade_policy_note": row.get("runtime_grade_policy_note"),
                "fastest_obs_age_min": row.get("fastest_obs_age_min"),
                "city_phase": city_row.get("phase"),
                "next_action": action,
                "money_allowed_by_this_report": False,
                "row_scope": "active_repair_review",
            }
        )
    for icao, row in sorted(previous_cleared.items()):
        if icao in seen_icaos:
            continue
        if not should_keep_persisted_clearance(worklist_map.get(icao)):
            continue
        persisted_rows.append(
            {
                "icao": icao,
                "city": row.get("city"),
                "repair_lane": row.get("repair_lane"),
                "repair_status": "cleared_persisted",
                "clearance_verdict": row.get("clearance_verdict") or "clear_to_watch",
                "clearance_blockers": [],
                "consecutive_pass": row.get("consecutive_pass"),
                "required_clean_samples": row.get("required_clean_samples"),
                "runtime_source_grade": row.get("runtime_source_grade"),
                "sample_runtime_grade": row.get("sample_runtime_grade") or row.get("runtime_source_grade"),
                "runtime_grade_policy_note": row.get("runtime_grade_policy_note"),
                "fastest_obs_age_min": row.get("fastest_obs_age_min"),
                "city_phase": row.get("city_phase"),
                "next_action": "already cleared from source repair; keep normal watch/shadow only",
                "money_allowed_by_this_report": False,
                "row_scope": "persisted_cleared_watch_history",
            }
        )
    out_rows.extend(active_rows)
    out_rows.extend(persisted_rows)
    order = {"clear_to_watch": 0, "clear_to_watch_with_evidence_note": 1, "hold_repair": 2, "continue_sampling": 3}
    scope_order = {"active_repair_review": 0, "persisted_cleared_watch_history": 1}
    out_rows.sort(
        key=lambda item: (
            scope_order.get(str(item.get("row_scope")), 9),
            order.get(str(item.get("clearance_verdict")), 9),
            str(item.get("icao")),
        )
    )
    by_verdict = Counter(str(row.get("clearance_verdict")) for row in out_rows)
    active_by_verdict = Counter(str(row.get("clearance_verdict")) for row in active_rows)
    continue_sampling_near_clear = [
        row.get("icao")
        for row in active_rows
        if row.get("clearance_verdict") == "continue_sampling"
        and int(row.get("required_clean_samples") or 0) > 0
        and int(row.get("consecutive_pass") or 0) >= max(1, int(row.get("required_clean_samples") or 0) - 1)
    ]
    hold_repair_focus = [
        {
            "icao": row.get("icao"),
            "repair_lane": row.get("repair_lane"),
            "clearance_blockers": row.get("clearance_blockers") or [],
            "next_action": row.get("next_action"),
        }
        for row in out_rows
        if row.get("clearance_verdict") == "hold_repair"
    ][:3]
    cleared_state = {
        str(row.get("icao")).upper(): {
            "icao": str(row.get("icao")).upper(),
            "city": row.get("city"),
            "repair_lane": row.get("repair_lane"),
            "clearance_verdict": row.get("clearance_verdict"),
            "consecutive_pass": row.get("consecutive_pass"),
            "required_clean_samples": row.get("required_clean_samples"),
            "runtime_source_grade": row.get("runtime_source_grade"),
            "fastest_obs_age_min": row.get("fastest_obs_age_min"),
            "city_phase": row.get("city_phase"),
            "cleared_at_utc": (previous_cleared.get(str(row.get("icao")).upper()) or {}).get("cleared_at_utc")
            or generated_at_utc
            or now_utc(),
        }
        for row in out_rows
        if str(row.get("clearance_verdict") or "") in {"clear_to_watch", "clear_to_watch_with_evidence_note"}
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "source_runtime_repair_clearance_review",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "active_rows": len(active_rows),
            "persisted_cleared_rows": len(persisted_rows),
            "by_clearance_verdict": dict(by_verdict),
            "active_by_clearance_verdict": dict(active_by_verdict),
            "clear_to_watch_icaos": [row.get("icao") for row in out_rows if row.get("clearance_verdict") == "clear_to_watch"],
            "clear_to_watch_with_evidence_note_icaos": [row.get("icao") for row in out_rows if row.get("clearance_verdict") == "clear_to_watch_with_evidence_note"],
            "hold_repair_icaos": [row.get("icao") for row in out_rows if row.get("clearance_verdict") == "hold_repair"],
            "continue_sampling_icaos": [row.get("icao") for row in out_rows if row.get("clearance_verdict") == "continue_sampling"],
            "active_clear_to_watch_icaos": [row.get("icao") for row in active_rows if row.get("clearance_verdict") == "clear_to_watch"],
            "active_clear_to_watch_with_evidence_note_icaos": [
                row.get("icao") for row in active_rows if row.get("clearance_verdict") == "clear_to_watch_with_evidence_note"
            ],
            "active_hold_repair_icaos": [row.get("icao") for row in active_rows if row.get("clearance_verdict") == "hold_repair"],
            "active_continue_sampling_icaos": [row.get("icao") for row in active_rows if row.get("clearance_verdict") == "continue_sampling"],
            "persisted_cleared_icaos": [row.get("icao") for row in persisted_rows],
            "continue_sampling_near_clear_icaos": continue_sampling_near_clear,
            "hold_repair_focus": hold_repair_focus,
        },
        "rows": out_rows,
        "state": {"cleared_by_icao": cleared_state},
        "source_paths": {
            "progress_json": str(progress_json),
            "worklist_json": str(worklist_json),
            "city_board_json": str(city_board_json),
            "clearance_state_json": str(clearance_state_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Source Runtime Repair Clearance Review",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only clearance review**. No orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Active repair review rows: **{s.get('active_rows')}**",
        f"- Persisted cleared watch rows: **{s.get('persisted_cleared_rows')}**",
        f"- By verdict: `{s.get('by_clearance_verdict')}`",
        f"- Active by verdict: `{s.get('active_by_clearance_verdict')}`",
        f"- Clear to watch: `{s.get('clear_to_watch_icaos')}`",
        f"- Active hold repair: `{s.get('active_hold_repair_icaos')}`",
        f"- Continue sampling near clear: `{s.get('continue_sampling_near_clear_icaos')}`",
        "",
        "| ICAO | Scope | City | Lane | Status | Verdict | Clean samples | Runtime | Obs age | Next action |",
        "|---:|---|---|---|---|---|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| `{icao}` | {scope} | {city} | {lane} | {status} | {verdict} | {passed}/{required} | {runtime} | {obs} | {action} |".format(
                icao=row.get("icao"),
                scope=row.get("row_scope"),
                city=row.get("city"),
                lane=row.get("repair_lane"),
                status=row.get("repair_status"),
                verdict=row.get("clearance_verdict"),
                passed=row.get("consecutive_pass"),
                required=row.get("required_clean_samples"),
                runtime=(
                    f"{row.get('sample_runtime_grade')}"
                    if row.get("sample_runtime_grade") == row.get("runtime_source_grade") or not row.get("runtime_source_grade")
                    else f"{row.get('sample_runtime_grade')} (raw {row.get('runtime_source_grade')})"
                ),
                obs=row.get("fastest_obs_age_min"),
                action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    fields = [
        "icao",
        "row_scope",
        "city",
        "repair_lane",
        "repair_status",
        "clearance_verdict",
        "clearance_blockers",
        "consecutive_pass",
        "required_clean_samples",
        "runtime_source_grade",
        "sample_runtime_grade",
        "runtime_grade_policy_note",
        "fastest_obs_age_min",
        "city_phase",
        "next_action",
        "money_allowed_by_this_report",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow({field: row.get(field) if field != "clearance_blockers" else ";".join(row.get("clearance_blockers") or []) for field in fields})


def run_source_runtime_repair_clearance_review(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    clearance_state_json: Path = CLEARANCE_STATE_JSON,
) -> dict[str, Any]:
    payload = build_payload(clearance_state_json=clearance_state_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps({k: v for k, v in payload.items() if k != "state"}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    clearance_state_json.write_text(json.dumps(payload["state"], ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    payload = run_source_runtime_repair_clearance_review()
    s = payload["summary"]
    print(
        "source_runtime_repair_clearance_review "
        f"rows={s['rows']} active_rows={s.get('active_rows')} persisted_rows={s.get('persisted_cleared_rows')} "
        f"verdicts={s['by_clearance_verdict']} active_hold={s.get('active_hold_repair_icaos')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
