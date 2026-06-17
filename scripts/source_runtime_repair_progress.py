#!/usr/bin/env python3
"""Track runtime-source repair progress across cycles.

`source_runtime_repair_worklist.py` tells us what is wrong right now. This
report adds memory: a city should hold clean runtime samples for several cycles
before we stop treating the issue as a city repair tail.

Read-only: no live flags, no risk limits, no orders.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
WORKLIST_JSON = ANALYSIS_DIR / "source_runtime_repair_worklist.json"
STATE_JSON = ANALYSIS_DIR / "source_runtime_repair_progress_state.json"
SOURCE_CONFLICT_JSON = ANALYSIS_DIR / "source_conflict_resolution_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "source_runtime_repair_progress.json"
OUTPUT_MD = ANALYSIS_DIR / "source_runtime_repair_progress.md"
OUTPUT_CSV = ANALYSIS_DIR / "source_runtime_repair_progress.csv"

REQUIRED_SAMPLES_BY_LANE = {
    "integrity_critical_repair": 3,
    "stale_actual_repair": 3,
    "weak_runtime_source_repair": 3,
    "advisory_conflict_validation": 6,
    "source_c_evidence_upgrade": 8,
    "closeout_evidence_only": 1,
    "monitor_ok": 1,
}
MIN_SAMPLE_INTERVAL_SEC = 15 * 60


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_dt(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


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


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def issue_set(row: Mapping[str, Any]) -> set[str]:
    issues = row.get("issues")
    if isinstance(issues, list):
        return {str(item) for item in issues if str(item)}
    return {item for item in str(issues or "").replace(";", "|").split("|") if item}


def flag_set(row: Mapping[str, Any]) -> set[str]:
    flags = row.get("source_flags")
    if isinstance(flags, list):
        return {str(item) for item in flags if str(item)}
    return {item for item in str(flags or "").replace(";", "|").split("|") if item}


def conflict_classification_by_icao(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for row in rows(read_json(path)):
        icao = str(row.get("icao") or "").upper()
        classification = str(row.get("conflict_class") or row.get("classification") or "")
        if icao and classification:
            out[icao] = classification
    return out


def runtime_grade(row: Mapping[str, Any]) -> str:
    effective = str(row.get("effective_brain_grade") or "").upper()
    if effective in {"A", "B", "C", "D", "F"}:
        return effective
    grade = str(row.get("runtime_source_grade") or "").upper()
    issues = issue_set(row)
    if "weak_source_grade_D_obs_support_advisory" in issues and "weak_source_grade_D_live_block" not in issues:
        return "C"
    return grade


def passport_ok(row: Mapping[str, Any]) -> bool:
    return (
        str(row.get("passport_source_status") or "") == "contract_ok"
        and str(row.get("settlement_match_status") or "") == "match"
        and row.get("hard_source_live_blocked") is not True
    )


def fresh_enough(row: Mapping[str, Any], issues: set[str] | None = None, lane: str = "") -> bool:
    obs = safe_float(row.get("fastest_obs_age_min"))
    qc = safe_float(row.get("city_qc_age_min"), 0.0)
    if (
        lane in {"advisory_conflict_validation", "source_c_evidence_upgrade"}
        and obs is not None
        and obs < 20.0
        and issues
        and "city_qc_stale_advisory_obs_fresh" in issues
    ):
        return True
    return obs is not None and obs < 20.0 and (qc is None or qc < 45.0)


def fresh_observed_source_preference_advisory(
    *,
    root_cause: str,
    conflict_classification: str,
    obs_age: float | None,
    issues: set[str],
) -> bool:
    return (
        root_cause == "observed_source_preference_conflict"
        and conflict_classification == "candidate_for_advisory_downgrade"
        and obs_age is not None
        and obs_age < 20.0
        and "obs_signal_stale_over_25m" not in issues
        and "obs_signal_stale_over_45m" not in issues
        and "shadow_source_repair_obs_signal_stale_over_45m" not in issues
    )


def sample_pass(row: Mapping[str, Any], conflict_map: Mapping[str, str] | None = None) -> tuple[bool, list[str]]:
    lane = str(row.get("repair_lane") or "")
    icao = str(row.get("icao") or "").upper()
    issues = issue_set(row)
    flags = flag_set(row)
    conflict_classification = str(row.get("source_conflict_class") or (conflict_map or {}).get(icao) or "")
    root_cause = str(row.get("weather_brain_root_cause") or "")
    shadow_watch_only = bool(row.get("shadow_watch_only"))
    obs_age = safe_float(row.get("fastest_obs_age_min"))
    source_preference_advisory = fresh_observed_source_preference_advisory(
        root_cause=root_cause,
        conflict_classification=conflict_classification,
        obs_age=obs_age,
        issues=issues,
    )
    blockers: list[str] = []
    if not passport_ok(row):
        blockers.append("passport_or_settlement_not_clean")
    if lane == "monitor_ok":
        return (not blockers, blockers)
    if not fresh_enough(row, issues, lane):
        blockers.append("runtime_not_fresh_enough")
    if lane in {"integrity_critical_repair", "stale_actual_repair", "weak_runtime_source_repair"}:
        if runtime_grade(row) not in {"A", "B"}:
            blockers.append("runtime_grade_not_AB")
        if any(item in issues for item in {"city_qc_stale_over_90m", "shadow_source_repair_obs_signal_stale_over_45m", "shadow_source_repair_weak_source_grade_D", "weak_source_grade_D_live_block"}):
            blockers.append("stale_or_weak_issue_still_present")
    elif lane == "advisory_conflict_validation":
        if runtime_grade(row) not in {"A", "B", "C"}:
            blockers.append("runtime_grade_not_ABC")
        if (
            "runtime_not_fresh_enough" not in blockers
            and (
                (root_cause == "stale_observation" and not source_preference_advisory and not shadow_watch_only)
                or "obs_signal_stale_over_25m" in issues
                or "obs_signal_stale_over_45m" in issues
                or "shadow_source_repair_obs_signal_stale_over_45m" in issues
            )
        ):
            blockers.append("runtime_not_fresh_enough")
        hard_conflicts = {"source_conflict", "settlement_mismatch", "bucket_settlement_disagreement"}
        advisory_conflict_classes = {
            "advisory_taf_mapping_conflict",
            "advisory_nowcast_conflict",
            "candidate_for_advisory_downgrade",
        }
        if issues & hard_conflicts and conflict_classification not in advisory_conflict_classes:
            blockers.append("hard_conflict_not_advisory")
    elif lane == "source_c_evidence_upgrade":
        if runtime_grade(row) != "C":
            blockers.append("runtime_not_source_C_sample")
        if (
            "runtime_not_fresh_enough" not in blockers
            and (
                (root_cause == "stale_observation" and not source_preference_advisory)
                or "obs_signal_stale_over_25m" in issues
                or "obs_signal_stale_over_45m" in issues
                or "shadow_source_repair_obs_signal_stale_over_45m" in issues
            )
        ):
            blockers.append("runtime_not_fresh_enough")
        if (
            "closeout_mode_active" not in issues
            and conflict_classification != "late_context_conflict_watch"
        ):
            blockers.append("missing_closeout_evidence_mode")
    elif lane == "closeout_evidence_only":
        if "closeout_mode_active" not in issues:
            blockers.append("missing_closeout_evidence_mode")
    return (not blockers, blockers)


def repair_status(lane: str, consecutive_pass: int, sample_ok: bool) -> str:
    required = REQUIRED_SAMPLES_BY_LANE.get(lane, 3)
    if sample_ok and consecutive_pass >= required:
        if lane in {"source_c_evidence_upgrade", "closeout_evidence_only"}:
            return "evidence_ready_for_review"
        return "repair_ready_to_clear_to_watch"
    if sample_ok:
        return "collecting_clean_samples"
    return "still_blocked"


def should_count_new_sample(
    *,
    generated_at_utc: str,
    previous_row: Mapping[str, Any],
    lane: str,
    sample_ok: bool,
) -> bool:
    if str(previous_row.get("repair_lane") or "") != lane:
        return True
    if previous_row.get("last_sample_ok") is not sample_ok:
        return True
    last_counted = parse_dt(previous_row.get("last_counted_at_utc") or previous_row.get("last_seen_at_utc"))
    current = parse_dt(generated_at_utc)
    if last_counted is None or current is None:
        return True
    return (current - last_counted).total_seconds() >= MIN_SAMPLE_INTERVAL_SEC


def next_sample_eligible_at(value: Any) -> str | None:
    counted_at = parse_dt(value)
    if counted_at is None:
        return None
    return (counted_at + timedelta(seconds=MIN_SAMPLE_INTERVAL_SEC)).replace(microsecond=0).isoformat()


def sample_window_state(
    *,
    generated_at_utc: str,
    sample_counted: bool,
    sample_ok: bool,
    last_counted_at_utc: str,
) -> str:
    if sample_counted:
        return "counted_current_sample" if sample_ok else "counted_current_blocked_sample"
    current = parse_dt(generated_at_utc)
    next_eligible = parse_dt(next_sample_eligible_at(last_counted_at_utc))
    if current is not None and next_eligible is not None and current < next_eligible:
        return "waiting_next_sample_window"
    return "duplicate_or_unchanged_sample"


def build_payload(
    *,
    worklist_json: Path = WORKLIST_JSON,
    state_json: Path = STATE_JSON,
    source_conflict_json: Path = SOURCE_CONFLICT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    worklist = read_json(worklist_json)
    conflict_map = conflict_classification_by_icao(source_conflict_json)
    previous_state = read_json(state_json)
    previous_by_icao = previous_state.get("by_icao") if isinstance(previous_state.get("by_icao"), Mapping) else {}
    generated = generated_at_utc or now_utc()
    output_rows: list[dict[str, Any]] = []
    state_rows: dict[str, Any] = {}
    for row in rows(worklist):
        icao = str(row.get("icao") or "").upper()
        if not icao:
            continue
        lane = str(row.get("repair_lane") or "")
        ok, blockers = sample_pass(row, conflict_map)
        prev = previous_by_icao.get(icao) if isinstance(previous_by_icao.get(icao), Mapping) else {}
        prev_lane = str(prev.get("repair_lane") or "")
        prev_pass = int(prev.get("consecutive_pass") or 0)
        prev_fail = int(prev.get("consecutive_fail") or 0)
        count_new_sample = should_count_new_sample(
            generated_at_utc=generated,
            previous_row=prev,
            lane=lane,
            sample_ok=ok,
        )
        if count_new_sample:
            consecutive_pass = prev_pass + 1 if ok and prev_lane == lane else 1 if ok else 0
            consecutive_fail = prev_fail + 1 if (not ok and prev_lane == lane) else 1 if not ok else 0
            last_counted_at = generated
        else:
            consecutive_pass = prev_pass
            consecutive_fail = prev_fail
            last_counted_at = str(prev.get("last_counted_at_utc") or prev.get("last_seen_at_utc") or generated)
        required = REQUIRED_SAMPLES_BY_LANE.get(lane, 3)
        status = repair_status(lane, consecutive_pass, ok)
        sample_grade = runtime_grade(row)
        grade_note = ""
        raw_grade = str(row.get("runtime_source_grade") or "").upper()
        effective_grade = str(row.get("effective_brain_grade") or "").upper()
        if sample_grade and sample_grade != raw_grade:
            if effective_grade and effective_grade == sample_grade:
                grade_note = "effective_brain_grade_used_for_sample_gate"
            else:
                grade_note = "advisory_runtime_grade_normalized_for_sample_gate"
        out = {
            "icao": icao,
            "city": row.get("city"),
            "repair_lane": lane,
            "priority": row.get("priority"),
            "sample_ok": ok,
            "sample_counted": count_new_sample,
            "duplicate_sample_suppressed": not count_new_sample,
            "last_counted_at_utc": last_counted_at,
            "next_sample_eligible_at_utc": next_sample_eligible_at(last_counted_at),
            "sample_window_state": sample_window_state(
                generated_at_utc=generated,
                sample_counted=count_new_sample,
                sample_ok=ok,
                last_counted_at_utc=last_counted_at,
            ),
            "sample_blockers": blockers,
            "consecutive_pass": consecutive_pass,
            "consecutive_fail": consecutive_fail,
            "required_clean_samples": required,
            "repair_status": status,
            "runtime_source_grade": row.get("runtime_source_grade"),
            "sample_runtime_grade": sample_grade,
            "runtime_grade_policy_note": grade_note or None,
            "effective_brain_grade": row.get("effective_brain_grade"),
            "source_conflict_class": row.get("source_conflict_class"),
            "brain_gate_recommendation": row.get("brain_gate_recommendation"),
            "passport_source_grade": row.get("passport_source_grade"),
            "fastest_obs_age_min": row.get("fastest_obs_age_min"),
            "city_qc_age_min": row.get("city_qc_age_min"),
            "money_policy": row.get("money_policy"),
            "next_action": "promote to normal watch review" if status == "repair_ready_to_clear_to_watch" else row.get("next_action"),
        }
        output_rows.append(out)
        state_rows[icao] = {
            "repair_lane": lane,
            "consecutive_pass": consecutive_pass,
            "consecutive_fail": consecutive_fail,
            "last_sample_ok": ok,
            "last_counted_at_utc": last_counted_at,
            "last_seen_at_utc": generated,
        }
    output_rows.sort(key=lambda item: (str(item.get("repair_status")), str(item.get("priority")), str(item.get("icao"))))
    by_status = Counter(str(row.get("repair_status")) for row in output_rows)
    by_lane = Counter(str(row.get("repair_lane")) for row in output_rows)
    ready = [row.get("icao") for row in output_rows if str(row.get("repair_status")) in {"repair_ready_to_clear_to_watch", "evidence_ready_for_review"}]
    nearly_clear = [
        row.get("icao")
        for row in output_rows
        if row.get("repair_status") == "collecting_clean_samples"
        and int(row.get("required_clean_samples") or 0) > 0
        and int(row.get("consecutive_pass") or 0) >= max(1, int(row.get("required_clean_samples") or 0) - 1)
    ]
    blocked_focus = [
        {
            "icao": row.get("icao"),
            "repair_lane": row.get("repair_lane"),
            "sample_blockers": row.get("sample_blockers") or [],
            "next_action": row.get("next_action"),
        }
        for row in output_rows
        if row.get("repair_status") == "still_blocked"
    ][:3]
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "source_runtime_repair_progress",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(output_rows),
            "by_repair_status": dict(by_status),
            "by_repair_lane": dict(by_lane),
            "ready_for_review_icaos": ready,
            "nearly_clear_icaos": nearly_clear,
            "still_blocked_icaos": [row.get("icao") for row in output_rows if row.get("repair_status") == "still_blocked"],
            "collecting_clean_samples_icaos": [row.get("icao") for row in output_rows if row.get("repair_status") == "collecting_clean_samples"],
            "blocked_focus": blocked_focus,
        },
        "rows": output_rows,
        "state": {"by_icao": state_rows},
            "source_paths": {
            "worklist_json": str(worklist_json),
            "state_json": str(state_json),
            "source_conflict_json": str(source_conflict_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Source Runtime Repair Progress",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only progress tracker**. No orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- By status: `{s.get('by_repair_status')}`",
        f"- Ready for review: `{s.get('ready_for_review_icaos')}`",
        f"- Nearly clear: `{s.get('nearly_clear_icaos')}`",
        "",
        "| ICAO | City | Lane | Status | Clean samples | Runtime | Obs age | Blockers | Next action |",
        "|---:|---|---|---|---:|---|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| `{icao}` | {city} | {lane} | {status} | {passed}/{required} | {runtime} | {obs} | {blockers} | {action} |".format(
                icao=row.get("icao"),
                city=row.get("city"),
                lane=row.get("repair_lane"),
                status=row.get("repair_status"),
                passed=row.get("consecutive_pass"),
                required=row.get("required_clean_samples"),
                runtime=(
                    f"{row.get('sample_runtime_grade')}"
                    if row.get("sample_runtime_grade") == row.get("runtime_source_grade") or not row.get("runtime_source_grade")
                    else f"{row.get('sample_runtime_grade')} (raw {row.get('runtime_source_grade')})"
                ),
                obs=row.get("fastest_obs_age_min"),
                blockers=";".join(row.get("sample_blockers") or []),
                action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    fields = [
        "icao",
        "city",
        "repair_lane",
        "priority",
        "repair_status",
        "sample_ok",
        "sample_counted",
        "duplicate_sample_suppressed",
        "last_counted_at_utc",
        "next_sample_eligible_at_utc",
        "consecutive_pass",
        "consecutive_fail",
        "required_clean_samples",
        "runtime_source_grade",
        "sample_runtime_grade",
        "runtime_grade_policy_note",
        "passport_source_grade",
        "fastest_obs_age_min",
        "city_qc_age_min",
        "next_action",
        "sample_blockers",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow({field: row.get(field) if field != "sample_blockers" else ";".join(row.get("sample_blockers") or []) for field in fields})


def run_source_runtime_repair_progress(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    state_json: Path = STATE_JSON,
) -> dict[str, Any]:
    payload = build_payload(state_json=state_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps({k: v for k, v in payload.items() if k != "state"}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    state_json.write_text(json.dumps(payload["state"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    payload = run_source_runtime_repair_progress()
    s = payload["summary"]
    print(
        "source_runtime_repair_progress "
        f"rows={s['rows']} status={s['by_repair_status']} ready={s['ready_for_review_icaos']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
