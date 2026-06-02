#!/usr/bin/env python3
"""Execution board for the weather-core quality plan.

This joins the five core-quality workstreams into one read-only control board:

1. current pre-signal candidates and forward evidence
2. probability calibration accumulation
3. weather-variable completeness/confirmation
4. core error repair loop
5. manual micro package readiness

It never enables live trading, changes limits, or sends orders.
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
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
PRE_SIGNAL_JOURNAL_JSON = ANALYSIS_DIR / "weather_core_pre_signal_evidence_journal.json"
PROBABILITY_CALIBRATION_JSON = ANALYSIS_DIR / "probability_calibration_board.json"
WEATHER_VARIABLE_JSON = ANALYSIS_DIR / "weather_variable_impact_board.json"
CORE_ERROR_JSON = ANALYSIS_DIR / "core_error_board.json"
MANUAL_PACKAGE_JSON = ANALYSIS_DIR / "weather_core_manual_micro_package.json"
MONEY_ACTION_JSON = ANALYSIS_DIR / "money_promotion_action_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "core_quality_execution_board.json"
OUTPUT_MD = ANALYSIS_DIR / "core_quality_execution_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "core_quality_execution_board.csv"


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


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return default


def top_current_pre_signals(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    candidates = [
        row
        for row in rows(payload)
        if str(row.get("verdict") or "") in {"pre_helicopter_rehearsal_candidate", "pre_helicopter_watch"}
    ]
    candidates.sort(key=lambda row: (str(row.get("priority") or "") != "urgent", -safe_int(row.get("score")), str(row.get("icao") or "")))
    return [
        {
            "icao": row.get("icao"),
            "strategy": row.get("strategy"),
            "side": row.get("side"),
            "bucket": row.get("bucket_c"),
            "price": row.get("current_price"),
            "score": row.get("score"),
            "priority": row.get("priority"),
            "verdict": row.get("verdict"),
        }
        for row in candidates[:8]
    ]


def stage_row(
    *,
    stage: str,
    status: str,
    metric: str,
    next_action: str,
    blockers: Sequence[str] | None = None,
    top_items: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "stage": stage,
        "status": status,
        "metric": metric,
        "next_action": next_action,
        "blockers": list(blockers or []),
        "top_items": [dict(item) for item in top_items or []],
        "money_allowed_by_this_report": False,
    }


def pre_signal_stage(pre_payload: Mapping[str, Any], journal_payload: Mapping[str, Any]) -> dict[str, Any]:
    pre_s = summary(pre_payload)
    journal_s = summary(journal_payload)
    rehearsal = safe_int(pre_s.get("pre_helicopter_rehearsal_candidates"))
    watch = safe_int(pre_s.get("pre_helicopter_watch"))
    forward_clean = safe_int(journal_s.get("forward_clean_evidence"))
    pending = safe_int(journal_s.get("pending_or_developing"))
    if forward_clean > 0:
        status = "forward_clean_evidence_exists"
        next_action = "build/review manual package; still no auto-live without explicit gate"
    elif rehearsal > 0:
        status = "current_rehearsal_watch"
        next_action = "track quote path until proven_pre_helicopter/died; do not trade yet"
    elif watch > 0:
        status = "watch_only"
        next_action = "keep watching; wait for urgent rehearsal and lift confirmation"
    else:
        status = "waiting_for_signal"
        next_action = "wait for fresh pre-helicopter detector candidates"
    return stage_row(
        stage="pre_signal_forward_quality",
        status=status,
        metric=f"rehearsal={rehearsal} watch={watch} forward_clean_evidence={forward_clean} pending_or_developing={pending}",
        next_action=next_action,
        blockers=[] if forward_clean else ["forward_clean_not_proven_yet"],
        top_items=top_current_pre_signals(pre_payload),
    )


def calibration_stage(payload: Mapping[str, Any]) -> dict[str, Any]:
    s = summary(payload)
    scored = safe_int(s.get("scored_observations"))
    current = safe_int(s.get("current_observations"))
    high_misses = safe_int(s.get("high_probability_misses"))
    if scored <= 0:
        status = "accumulating_truth"
        next_action = "keep collecting snapshots until truth buckets close"
        blockers = ["no_scored_probability_truth_yet"]
    elif high_misses > 0:
        status = "repair_high_probability_misses"
        next_action = "inspect high-probability misses and tune probability surface/weights"
        blockers = ["high_probability_misses_present"]
    else:
        status = "calibration_ok_so_far"
        next_action = "continue collecting; promote only after enough scored samples"
        blockers = []
    return stage_row(
        stage="probability_calibration",
        status=status,
        metric=f"current={current} scored={scored} high_probability_misses={high_misses}",
        next_action=next_action,
        blockers=blockers,
        top_items=s.get("top_repair_bins") or [],
    )


def weather_stage(payload: Mapping[str, Any]) -> dict[str, Any]:
    s = summary(payload)
    insufficient = list(s.get("insufficient_weather_icaos") or [])
    by_verdict = s.get("by_weather_trust_verdict") or s.get("by_trust_verdict") or {}
    if insufficient:
        status = "weather_variables_incomplete"
        next_action = "repair/collect cloud wind dewpoint precip variables for incomplete cities"
        blockers = [f"insufficient:{icao}" for icao in insufficient[:12]]
    else:
        status = "weather_variables_present"
        next_action = "use weather confirmation/suppression in bucket chase gates"
        blockers = []
    return stage_row(
        stage="weather_variable_weighting",
        status=status,
        metric=f"insufficient={len(insufficient)} verdicts={dict(by_verdict)}",
        next_action=next_action,
        blockers=blockers,
        top_items=[{"icao": icao, "issue": "insufficient_weather_variables"} for icao in insufficient[:8]],
    )


def core_repair_stage(payload: Mapping[str, Any]) -> dict[str, Any]:
    s = summary(payload)
    by_type = dict(s.get("by_error_type") or {})
    high = safe_int((s.get("by_severity") or {}).get("high"))
    repair_tasks = list(s.get("top_repair_tasks") or [])
    if high > 0:
        status = "repair_queue_active"
        next_action = "work top high-severity core errors before money escalation"
        blockers = [str(item.get("error_type")) for item in repair_tasks[:8] if isinstance(item, Mapping)]
    else:
        status = "no_high_core_repairs"
        next_action = "keep monitoring errors and calibration drift"
        blockers = []
    return stage_row(
        stage="core_repair_loop",
        status=status,
        metric=f"high={high} errors={by_type}",
        next_action=next_action,
        blockers=blockers,
        top_items=[item for item in repair_tasks[:8] if isinstance(item, Mapping)],
    )


def manual_micro_stage(manual_payload: Mapping[str, Any], action_payload: Mapping[str, Any]) -> dict[str, Any]:
    manual_s = summary(manual_payload)
    action_s = summary(action_payload)
    stake_ready = safe_int(manual_s.get("stake_ready_rows"))
    review_rows = safe_int(manual_s.get("review_only_rows"))
    manual_review = safe_int(action_s.get("manual_package_review"))
    if stake_ready > 0:
        status = "manual_micro_review_ready"
        next_action = "operator may review $1 package; report itself still sends no orders"
        blockers = []
    elif manual_review > 0 or review_rows > 0:
        status = "review_only_not_stake_ready"
        next_action = "wait for current forward_clean before any stake-ready package"
        blockers = ["stake_ready_rows=0"]
    else:
        status = "no_manual_package"
        next_action = "continue paper/rehearsal until ladder+forward gates align"
        blockers = ["manual_package_missing"]
    return stage_row(
        stage="manual_micro_package",
        status=status,
        metric=f"stake_ready={stake_ready} review_only={review_rows} action_manual_review={manual_review}",
        next_action=next_action,
        blockers=blockers,
        top_items=rows(manual_payload)[:5],
    )


def summarize(stages: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_status = Counter(str(row.get("status")) for row in stages)
    blockers = [blocker for row in stages for blocker in row.get("blockers") or []]
    hard_blockers = [
        blocker
        for blocker in blockers
        if blocker
        in {
            "forward_clean_not_proven_yet",
            "no_scored_probability_truth_yet",
            "stake_ready_rows=0",
            "manual_package_missing",
        }
        or str(blocker).startswith("insufficient:")
    ]
    return {
        "stages": len(stages),
        "by_status": dict(by_status),
        "hard_blockers": hard_blockers,
        "ready_for_manual_micro_review": any(row.get("status") == "manual_micro_review_ready" for row in stages),
        "forward_clean_ready": any(row.get("status") == "forward_clean_evidence_exists" for row in stages),
        "calibration_scored": not any(row.get("stage") == "probability_calibration" and row.get("status") == "accumulating_truth" for row in stages),
        "money_allowed_by_this_report": False,
        "next_best_actions": [row.get("next_action") for row in stages[:5]],
    }


def build_payload(
    *,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    pre_signal_journal_json: Path = PRE_SIGNAL_JOURNAL_JSON,
    probability_calibration_json: Path = PROBABILITY_CALIBRATION_JSON,
    weather_variable_json: Path = WEATHER_VARIABLE_JSON,
    core_error_json: Path = CORE_ERROR_JSON,
    manual_package_json: Path = MANUAL_PACKAGE_JSON,
    money_action_json: Path = MONEY_ACTION_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    pre = read_json(pre_helicopter_json)
    pre_journal = read_json(pre_signal_journal_json)
    calibration = read_json(probability_calibration_json)
    weather = read_json(weather_variable_json)
    core_error = read_json(core_error_json)
    manual = read_json(manual_package_json)
    action = read_json(money_action_json)
    stages = [
        pre_signal_stage(pre, pre_journal),
        calibration_stage(calibration),
        weather_stage(weather),
        core_repair_stage(core_error),
        manual_micro_stage(manual, action),
    ]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "core_quality_execution_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(stages),
        "rows": stages,
        "source_paths": {
            "pre_helicopter_json": str(pre_helicopter_json),
            "pre_signal_journal_json": str(pre_signal_journal_json),
            "probability_calibration_json": str(probability_calibration_json),
            "weather_variable_json": str(weather_variable_json),
            "core_error_json": str(core_error_json),
            "manual_package_json": str(manual_package_json),
            "money_action_json": str(money_action_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# Core Quality Execution Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only quality execution board**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Ready for manual micro review: **{s.get('ready_for_manual_micro_review')}**",
        f"- Forward clean ready: **{s.get('forward_clean_ready')}**",
        f"- Calibration scored: **{s.get('calibration_scored')}**",
        f"- Hard blockers: `{s.get('hard_blockers')}`",
        "",
        "| Stage | Status | Metric | Next action | Blockers |",
        "|---|---|---|---|---|",
    ]
    for row in rows(payload):
        lines.append(
            "| {stage} | {status} | {metric} | {next_action} | `{blockers}` |".format(
                stage=row.get("stage"),
                status=row.get("status"),
                metric=row.get("metric"),
                next_action=row.get("next_action"),
                blockers=row.get("blockers"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = ["stage", "status", "metric", "next_action", "blockers", "money_allowed_by_this_report"]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows(payload):
            flat = dict(row)
            flat["blockers"] = ";".join(str(item) for item in row.get("blockers") or [])
            writer.writerow(flat)


def run_core_quality_execution_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_core_quality_execution_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
