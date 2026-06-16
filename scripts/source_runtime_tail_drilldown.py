#!/usr/bin/env python3
"""Focused drilldown for the remaining runtime-source tails.

The broad city layer is clean. This report keeps the remaining tail work
small and explicit:

- SBGR stale/weak actual stream
- advisory conflicts such as KMIA/RPLL/SAEZ
- source-C evidence cities such as FACT/OEJN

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
SOURCE_RESPONSE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
WORKLIST_JSON = ANALYSIS_DIR / "source_runtime_repair_worklist.json"
PROGRESS_JSON = ANALYSIS_DIR / "source_runtime_repair_progress.json"
CLEARANCE_JSON = ANALYSIS_DIR / "source_runtime_repair_clearance_review.json"
CITY_BOARD_JSON = ANALYSIS_DIR / "city_topic_closure_board.json"
SOURCE_RELIABILITY_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "source_runtime_tail_drilldown.json"
OUTPUT_MD = ANALYSIS_DIR / "source_runtime_tail_drilldown.md"
OUTPUT_CSV = ANALYSIS_DIR / "source_runtime_tail_drilldown.csv"

ROOT_CAUSE_PRIORITY = {
    "hard_advisory_conflict": 0,
    "runtime_source_conflict": 1,
    "advisory_validation": 2,
    "advisory_shadow_wait": 3,
    "nowcast_advisory_conflict": 4,
    "actual_stream_stale": 5,
    "advisory_qc_lag_obs_fresh": 6,
    "weak_runtime_grade": 7,
    "weak_runtime_source": 8,
    "source_c_needs_evidence": 9,
    "monitor": 10,
}

GENERIC_NEXT_ACTIONS = {
    "repair actual feed: fresh METAR/WU actual <20m, runtime grade A/B, then collect 3 clean cycles",
    "allow advisory-clean sampling; needs {gap} more clean cycles before watch clearance",
    "keep advisory validation; needs {gap} more clean cycles and no settlement-bucket disagreement",
    "keep advisory source replay in watch/shadow mode; needs {gap} more clean cycles before operator review while TG/live stay suppressed",
    "collect source-C closeout/evidence; needs {gap} more clean/evidence cycles before review",
    "repair source/runtime: lift runtime grade to A/B, remove weak_source_grade_D_live_block, then collect 3 clean cycles",
    "resolve source conflict against settlement actual; keep money blocked until conflict is advisory or gone",
    "resolve hard source conflict so it becomes advisory-only, then restart clean sample collection",
    "repair weak runtime source; require grade A/B and clean samples before watch clearance",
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


def merged_flags(*values: Any) -> set[str]:
    out: set[str] = set()
    for value in values:
        out |= split_flags(value)
    return out


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return default


def root_cause(
    source: Mapping[str, Any] | None,
    worklist: Mapping[str, Any] | None,
    progress: Mapping[str, Any] | None,
    source_reliability: Mapping[str, Any] | None,
) -> tuple[str, str]:
    lane = str((worklist or progress or {}).get("repair_lane") or "")
    issues = merged_flags((source or {}).get("issues"), (worklist or {}).get("issues"))
    flags = merged_flags((source or {}).get("source_flags"), (worklist or {}).get("source_flags"))
    sample_blockers = split_flags((progress or {}).get("sample_blockers"))
    flow_block_type = str((source_reliability or {}).get("current_flow_block_type") or "")
    current_lane_exposure_state = str((source_reliability or {}).get("current_lane_exposure_state") or "")
    active_lane_exposure = bool((source_reliability or {}).get("active_lane_exposure"))
    source_alert_scope = str((source_reliability or {}).get("source_alert_scope") or "")
    resolution_class = str((source_reliability or {}).get("resolution_class") or "")
    if "hard_conflict_not_advisory" in sample_blockers:
        return "hard_advisory_conflict", "source conflict is still hard, not advisory; clean samples cannot start"
    if lane == "stale_actual_repair":
        if "stale_metar" in flags or "shadow_source_repair_obs_signal_stale_over_45m" in issues:
            return "actual_stream_stale", "settlement mapping is fine, but live actual/METAR stream is stale or duplicated"
        return "actual_stream_repair", "actual stream must become fresh for several cycles"
    if lane == "weak_runtime_source_repair":
        if "weak_source_grade_D_live_block" in issues:
            return "weak_runtime_grade", "runtime source grade is D; compare settlement actual against METAR/WU and keep money blocked"
        if "source_conflict" in issues:
            return "runtime_source_conflict", "runtime fact source conflicts with settlement/nowcast; resolve conflict before clean sampling"
        if "stale_metar" in flags or "metar_duplicate" in flags:
            return "actual_stream_stale", "runtime actual stream is fresh enough by age, but METAR/duplicate quality flags keep grade weak"
        return "weak_runtime_source", "runtime source is still weak; require grade A/B before watch clearance"
    if lane == "advisory_conflict_validation":
        weather_brain_root = str((worklist or {}).get("weather_brain_root_cause") or "")
        obs_age = safe_float((worklist or {}).get("fastest_obs_age_min"))
        advisory_conflict = str((worklist or {}).get("source_conflict_class") or "")
        if (
            flow_block_type == "closeout_replay"
            and not active_lane_exposure
            and current_lane_exposure_state in {
                "strict_blocked_by_timing",
                "strict_blocked_by_gate_or_policy",
                "paper_blocked_by_signal_or_timing",
                "no_current_lane_exposure",
            }
            and (
                weather_brain_root == "post_peak_forecast_above_daymax_conflict"
                or "closeout_mode_active" in issues
            )
        ):
            return (
                "source_c_needs_evidence",
                "post-peak closeout replay is still pending; keep watch-only and finish evidence/closeout review before money promotion",
            )
        if (
            flow_block_type in {"source_context_replay", "timing_or_truth_wait"}
            and not active_lane_exposure
            and current_lane_exposure_state in {
                "strict_blocked_by_timing",
                "strict_blocked_by_gate_or_policy",
                "paper_blocked_by_signal_or_timing",
                "no_current_lane_exposure",
            }
        ):
            return (
                "advisory_shadow_wait",
                "advisory source replay is currently timing-masked/watch-only; keep TG/live suppressed and continue clean-sample collection without treating this as an active runtime repair push",
            )
        if (
            flow_block_type == "bootstrap_or_watch"
            and not active_lane_exposure
            and current_lane_exposure_state in {
                "strict_blocked_by_timing",
                "strict_blocked_by_gate_or_policy",
                "paper_blocked_by_signal_or_timing",
                "no_current_lane_exposure",
            }
            and weather_brain_root == "observed_source_preference_conflict"
            and advisory_conflict == "candidate_for_advisory_downgrade"
            and source_alert_scope == "watch_or_advisory_no_hard_source"
            and resolution_class == "source_preference_review_ready"
        ):
            return (
                "advisory_shadow_wait",
                "bootstrap/watch source preference review is currently timing-masked/watch-only; keep TG/live suppressed and continue clean-sample collection without treating this as an active runtime repair push",
            )
        fresh_source_preference_advisory = (
            weather_brain_root == "observed_source_preference_conflict"
            and advisory_conflict == "candidate_for_advisory_downgrade"
            and obs_age is not None
            and obs_age < 20.0
            and "obs_signal_stale_over_25m" not in issues
            and "obs_signal_stale_over_45m" not in issues
            and "runtime_not_fresh_enough" not in sample_blockers
        )
        if (
            not fresh_source_preference_advisory
            and (
                "runtime_not_fresh_enough" in sample_blockers
                or "obs_signal_stale_over_25m" in issues
                or "obs_signal_stale_over_45m" in issues
            )
        ):
            return (
                "actual_stream_stale",
                "advisory validation is currently blocked by stale runtime observations; restore freshness before judging whether the conflict stays advisory",
            )
        if "city_qc_stale_advisory_obs_fresh" in issues:
            return "advisory_qc_lag_obs_fresh", "obs is fresh; QC/advisory layer is lagging, so collect advisory-clean samples"
        if "nowcast_conflict_advisory" in issues:
            return "nowcast_advisory_conflict", "fresh obs conflicts with nowcast/model; validate it stays advisory only"
        return "advisory_validation", "validate advisory does not change settlement bucket"
    if lane == "source_c_evidence_upgrade":
        return "source_c_needs_evidence", "source is usable for watch, but needs closeout/evidence before money"
    return "monitor", "no active runtime tail"


def progress_gap(progress: Mapping[str, Any] | None) -> int:
    if not progress:
        return 0
    return max(0, safe_int(progress.get("required_clean_samples")) - safe_int(progress.get("consecutive_pass")))


def next_action(cause: str, progress: Mapping[str, Any] | None) -> str:
    gap = progress_gap(progress)
    if cause == "actual_stream_stale":
        return "repair actual feed: fresh METAR/WU actual <20m, runtime grade A/B, then collect 3 clean cycles"
    if cause == "advisory_qc_lag_obs_fresh":
        return f"allow advisory-clean sampling; needs {gap} more clean cycles before watch clearance"
    if cause == "advisory_validation":
        return f"keep advisory validation; needs {gap} more clean cycles and no settlement-bucket disagreement"
    if cause == "nowcast_advisory_conflict":
        return f"keep advisory validation; needs {gap} more clean cycles and no settlement-bucket disagreement"
    if cause == "advisory_shadow_wait":
        return (
            f"keep advisory source replay in watch/shadow mode; needs {gap} more clean cycles "
            "before operator review while TG/live stay suppressed"
        )
    if cause == "source_c_needs_evidence":
        return f"collect source-C closeout/evidence; needs {gap} more clean/evidence cycles before review"
    if cause == "weak_runtime_grade":
        return "repair source/runtime: lift runtime grade to A/B, remove weak_source_grade_D_live_block, then collect 3 clean cycles"
    if cause == "runtime_source_conflict":
        return "resolve source conflict against settlement actual; keep money blocked until conflict is advisory or gone"
    if cause == "hard_advisory_conflict":
        return "resolve hard source conflict so it becomes advisory-only, then restart clean sample collection"
    if cause == "weak_runtime_source":
        return "repair weak runtime source; require grade A/B and clean samples before watch clearance"
    return "normal monitoring"


def preferred_row_next_action(
    *,
    cause: str,
    progress: Mapping[str, Any] | None,
    worklist: Mapping[str, Any] | None,
) -> str:
    generic = next_action(cause, progress)
    progress_action = str((progress or {}).get("next_action") or "").strip()
    worklist_action = str((worklist or {}).get("next_action") or "").strip()
    if cause in {"source_c_needs_evidence", "advisory_shadow_wait"}:
        for candidate in (progress_action, worklist_action):
            if (
                candidate
                and candidate != generic
                and "keep collecting clean samples until required threshold" not in candidate
                and "promote to normal watch review" not in candidate
            ):
                return candidate
        return generic
    if progress_action and progress_action != generic:
        return progress_action
    if worklist_action and worklist_action != generic:
        return worklist_action
    return generic


def summary_next_action(
    *,
    priority_frontier: list[Mapping[str, Any]],
    advisory_shadow_icaos: list[str],
    source_c_evidence_icaos: list[str],
    clear_to_watch_icaos: list[str],
) -> str:
    if priority_frontier:
        head = priority_frontier[:3]
        head_icaos = ", ".join(str(row.get("icao") or "").strip().upper() for row in head if str(row.get("icao") or "").strip())
        head_causes = ", ".join(
            str(row.get("root_cause") or "").strip()
            for row in head
            if str(row.get("root_cause") or "").strip()
        )
        return (
            "prioritize active runtime repair frontier"
            f"{': ' + head_icaos if head_icaos else ''}"
            f"{' (' + head_causes + ')' if head_causes else ''}"
        )
    if advisory_shadow_icaos:
        preview = ", ".join(advisory_shadow_icaos[:5])
        return (
            "no active runtime repair push; keep advisory replay/watch-only tails collecting clean samples"
            f"{': ' + preview if preview else ''}"
        )
    if source_c_evidence_icaos:
        preview = ", ".join(source_c_evidence_icaos[:5])
        return (
            "no active runtime repair push; finish source-C evidence/closeout review"
            f"{': ' + preview if preview else ''}"
        )
    if clear_to_watch_icaos:
        preview = ", ".join(clear_to_watch_icaos[:5])
        return (
            "runtime tail is effectively cleared; keep one more board refresh before removing watch-only leftovers"
            f"{': ' + preview if preview else ''}"
        )
    return "no runtime tail action needed"


def cause_priority(cause: str) -> int:
    return ROOT_CAUSE_PRIORITY.get(str(cause or ""), 99)


def build_payload(
    *,
    source_response_json: Path = SOURCE_RESPONSE_JSON,
    worklist_json: Path = WORKLIST_JSON,
    progress_json: Path = PROGRESS_JSON,
    clearance_json: Path = CLEARANCE_JSON,
    city_board_json: Path = CITY_BOARD_JSON,
    source_reliability_json: Path = SOURCE_RELIABILITY_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    source_map = by_icao(read_json(source_response_json))
    worklist_map = by_icao(read_json(worklist_json))
    progress_map = by_icao(read_json(progress_json))
    clearance_map = by_icao(read_json(clearance_json))
    city_map = by_icao(read_json(city_board_json))
    source_reliability_map = by_icao(read_json(source_reliability_json))
    has_current_worklist = bool(worklist_map)
    icaos = sorted(set(worklist_map) | set(progress_map) | set(clearance_map))
    out_rows: list[dict[str, Any]] = []
    active_statuses = {
        "still_blocked",
        "collecting_clean_samples",
        "repair_ready_to_clear_to_watch",
        "evidence_ready_for_review",
    }
    for icao in icaos:
        if has_current_worklist and icao not in worklist_map:
            continue
        source = source_map.get(icao)
        worklist = worklist_map.get(icao)
        progress = progress_map.get(icao)
        clearance = clearance_map.get(icao)
        city = city_map.get(icao)
        source_reliability = source_reliability_map.get(icao)
        cause, explanation = root_cause(source, worklist, progress, source_reliability)
        verdict = str((clearance or {}).get("clearance_verdict") or "")
        repair_status = str((progress or {}).get("repair_status") or "")
        ready_to_clear = repair_status == "repair_ready_to_clear_to_watch"
        if ready_to_clear:
            cause = "monitor"
            explanation = "runtime advisory tail already satisfied clean-sample requirements; hold one more refresh for watch clearance handoff"
        if cause == "monitor" and verdict in {"", "clear_to_watch"} and repair_status not in active_statuses:
            continue
        row_next_action = (
            "remove from repair queue after one more board refresh; keep watch/shadow only"
            if ready_to_clear
            else preferred_row_next_action(cause=cause, progress=progress, worklist=worklist)
        )
        effective_clearance_verdict = (
            verdict
            if cause == "monitor" and verdict in {"clear_to_watch", "clear_to_watch_with_evidence_note"}
            else ""
        )
        out_rows.append(
            {
                "icao": icao,
                "city": (city or worklist or source or {}).get("city"),
                "repair_lane": (worklist or progress or {}).get("repair_lane"),
                "root_cause": cause,
                "explanation": explanation,
                "clearance_verdict": verdict,
                "effective_clearance_verdict": effective_clearance_verdict or None,
                "repair_status": repair_status or None,
                "consecutive_pass": (progress or {}).get("consecutive_pass"),
                "required_clean_samples": (progress or {}).get("required_clean_samples"),
                "remaining_clean_samples": progress_gap(progress),
                "runtime_source_grade": (worklist or source or {}).get("runtime_source_grade") or (source or {}).get("source_grade"),
                "sample_runtime_grade": (progress or {}).get("sample_runtime_grade"),
                "runtime_grade_policy_note": (progress or {}).get("runtime_grade_policy_note"),
                "fastest_obs_age_min": (worklist or source or {}).get("fastest_obs_age_min"),
                "city_qc_age_min": (worklist or source or {}).get("city_qc_age_min"),
                "source_flags": (source or {}).get("source_flags"),
                "issues": sorted(split_flags((source or {}).get("issues") or (worklist or {}).get("issues"))),
                "money_allowed_by_this_report": False,
                "next_action": row_next_action,
            }
        )
    out_rows.sort(
        key=lambda row: (
            str(row.get("effective_clearance_verdict") != "clear_to_watch"),
            cause_priority(str(row.get("root_cause") or "")),
            -safe_int(row.get("remaining_clean_samples")),
            str(row.get("icao")),
        )
    )
    by_cause = Counter(str(row.get("root_cause")) for row in out_rows)
    by_verdict = Counter(
        str(row.get("effective_clearance_verdict") or "none")
        for row in out_rows
    )
    actionable_rows = [row for row in out_rows if str(row.get("root_cause") or "") != "monitor"]
    active_repair_rows = [
        row
        for row in actionable_rows
        if str(row.get("root_cause") or "") not in {"advisory_shadow_wait", "source_c_needs_evidence"}
    ]
    priority_frontier = active_repair_rows[:5]
    priority_root_causes = []
    for row in actionable_rows:
        cause = str(row.get("root_cause") or "")
        if cause and cause not in priority_root_causes:
            priority_root_causes.append(cause)
    advisory_shadow_icaos = [
        row.get("icao") for row in out_rows if row.get("root_cause") == "advisory_shadow_wait"
    ]
    source_c_evidence_icaos = [
        row.get("icao") for row in out_rows if row.get("root_cause") == "source_c_needs_evidence"
    ]
    clear_to_watch_icaos = [
        row.get("icao") for row in out_rows if row.get("effective_clearance_verdict") == "clear_to_watch"
    ]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "source_runtime_tail_drilldown",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_root_cause": dict(by_cause),
            "by_clearance_verdict": dict(by_verdict),
            "clear_to_watch_icaos": clear_to_watch_icaos,
            "actual_stream_repair_icaos": [row.get("icao") for row in out_rows if row.get("root_cause") == "actual_stream_stale"],
            "weak_runtime_grade_icaos": [row.get("icao") for row in out_rows if row.get("root_cause") == "weak_runtime_grade"],
            "runtime_source_conflict_icaos": [row.get("icao") for row in out_rows if row.get("root_cause") == "runtime_source_conflict"],
            "hard_advisory_conflict_icaos": [row.get("icao") for row in out_rows if row.get("root_cause") == "hard_advisory_conflict"],
            "advisory_shadow_icaos": advisory_shadow_icaos,
            "advisory_validation_icaos": [row.get("icao") for row in out_rows if str(row.get("root_cause")).startswith("advisory") or row.get("root_cause") == "nowcast_advisory_conflict"],
            "source_c_evidence_icaos": source_c_evidence_icaos,
            "active_repair_icaos": [row.get("icao") for row in active_repair_rows],
            "priority_root_causes": priority_root_causes,
            "priority_frontier_icaos": [row.get("icao") for row in priority_frontier],
            "priority_frontier_details": [
                {
                    "icao": row.get("icao"),
                    "root_cause": row.get("root_cause"),
                    "repair_lane": row.get("repair_lane"),
                    "remaining_clean_samples": row.get("remaining_clean_samples"),
                    "runtime_source_grade": row.get("runtime_source_grade"),
                    "sample_runtime_grade": row.get("sample_runtime_grade"),
                }
                for row in priority_frontier
            ],
            "next_action": summary_next_action(
                priority_frontier=priority_frontier,
                advisory_shadow_icaos=advisory_shadow_icaos,
                source_c_evidence_icaos=source_c_evidence_icaos,
                clear_to_watch_icaos=clear_to_watch_icaos,
            ),
        },
        "rows": out_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Source Runtime Tail Drilldown",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only runtime tail drilldown**. No orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- By root cause: `{s.get('by_root_cause')}`",
        f"- Clear to watch: `{s.get('clear_to_watch_icaos')}`",
        f"- Actual stream repair: `{s.get('actual_stream_repair_icaos')}`",
        f"- Weak runtime grade: `{s.get('weak_runtime_grade_icaos')}`",
        f"- Runtime source conflict: `{s.get('runtime_source_conflict_icaos')}`",
        f"- Hard advisory conflict: `{s.get('hard_advisory_conflict_icaos')}`",
        f"- Advisory validation: `{s.get('advisory_validation_icaos')}`",
        f"- Source-C evidence: `{s.get('source_c_evidence_icaos')}`",
        f"- Priority root causes: `{s.get('priority_root_causes')}`",
        f"- Priority frontier: `{s.get('priority_frontier_icaos')}`",
        f"- Next action: **{s.get('next_action')}**",
        "",
        "| ICAO | City | Cause | Verdict | Samples left | Runtime | Obs age | QC age | Next action |",
        "|---:|---|---|---|---:|---|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| `{icao}` | {city} | {cause} | {verdict} | {left} | {grade} | {obs} | {qc} | {action} |".format(
                icao=row.get("icao"),
                city=row.get("city"),
                cause=row.get("root_cause"),
                verdict=row.get("clearance_verdict"),
                left=row.get("remaining_clean_samples"),
                grade=(
                    f"{row.get('sample_runtime_grade')}"
                    if row.get("sample_runtime_grade") == row.get("runtime_source_grade") or not row.get("runtime_source_grade")
                    else f"{row.get('sample_runtime_grade')} (raw {row.get('runtime_source_grade')})"
                ),
                obs=row.get("fastest_obs_age_min"),
                qc=row.get("city_qc_age_min"),
                action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    fields = [
        "icao",
        "city",
        "repair_lane",
        "root_cause",
        "clearance_verdict",
        "repair_status",
        "consecutive_pass",
        "required_clean_samples",
        "remaining_clean_samples",
        "runtime_source_grade",
        "sample_runtime_grade",
        "runtime_grade_policy_note",
        "fastest_obs_age_min",
        "city_qc_age_min",
        "source_flags",
        "next_action",
        "issues",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow({field: row.get(field) if field != "issues" else ";".join(row.get("issues") or []) for field in fields})


def run_source_runtime_tail_drilldown(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> int:
    payload = run_source_runtime_tail_drilldown()
    s = payload["summary"]
    print(
        "source_runtime_tail_drilldown "
        f"rows={s['rows']} causes={s['by_root_cause']} clear={s['clear_to_watch_icaos']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
