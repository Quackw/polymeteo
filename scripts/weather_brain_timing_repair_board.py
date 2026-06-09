#!/usr/bin/env python3
"""Timing repair board for weather-brain intraday bucket logic.

Read-only QA board. It turns replay P1 city-days into a concrete repair plan:
late context -> pre-peak runner watch, too early -> near-peak confirmation
gate, after fact -> precursor candidate or hindsight-only lesson.
"""

from __future__ import annotations

import csv
import json
import math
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
REPLAY_JSON = ANALYSIS_DIR / "weather_brain_intraday_replay.json"
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
TG_RESOLVE_JSON = ANALYSIS_DIR / "telegram_signal_vs_resolve_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_timing_repair_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_timing_repair_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_timing_repair_board.csv"

P1_STATUSES = {"late_context_learning", "too_early_learning", "after_fact_learning"}
WARMING_PATHS = {"preheat", "building", "accelerating"}
UPSIDE_PATHS = {"building", "accelerating"}
LATE_OR_BLOCKED_CORE = {"core_blocked_late", "core_blocked_source", "core_confidence_low", "core_watch_only"}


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


def safe_float(value: Any) -> float | None:
    if value in (None, "", "—", "n/a"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def safe_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def list_values(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def int_path(value: Any) -> list[int]:
    out: list[int] = []
    for item in list_values(value):
        parsed = safe_int(item)
        if parsed is not None:
            out.append(parsed)
    return out


def str_path(value: Any) -> list[str]:
    return [str(item) for item in list_values(value) if str(item)]


def has_any(path: list[str], candidates: set[str]) -> bool:
    return any(item in candidates for item in path)


def last_value(path: list[str]) -> str:
    return path[-1] if path else ""


def bucket_seen_before_focus(row: Mapping[str, Any]) -> bool:
    truth = safe_int(row.get("truth_bucket"))
    if truth is None:
        return False
    first_primary = safe_int(row.get("first_primary_bucket"))
    first_runner = safe_int(row.get("first_runner_bucket"))
    return truth in {first_primary, first_runner}


def bucket_seen_in_paths(row: Mapping[str, Any]) -> bool:
    truth = safe_int(row.get("truth_bucket"))
    if truth is None:
        return False
    paths = (
        int_path(row.get("primary_path"))
        + int_path(row.get("runner_path"))
        + int_path(row.get("probability_bucket_path"))
    )
    return truth in paths


def pre_peak_runner_watch(row: Mapping[str, Any]) -> dict[str, Any]:
    heating = str_path(row.get("heating_path"))
    core = str_path(row.get("core_confidence_path"))
    has_runner = safe_int(row.get("first_runner_bucket")) is not None or bool(int_path(row.get("runner_path")))
    warming = has_any(heating, WARMING_PATHS)
    focus_delay = safe_float(row.get("focus_delay_minutes"))
    focus_not_ready = focus_delay is None or focus_delay >= 120
    core_not_source_blocked = "core_blocked_source" not in core
    candidate = bool(has_runner and warming and focus_not_ready and core_not_source_blocked)
    return {
        "pre_peak_runner_watch_candidate": candidate,
        "pre_peak_runner_watch_status": "proposed_watch_not_signal" if candidate else "not_eligible",
        "pre_peak_runner_watch_reasons": [
            reason
            for ok, reason in (
                (has_runner, "runner_or_neighbor_bucket_visible"),
                (warming, "warming_path_active"),
                (focus_not_ready, "focus_not_ready_yet"),
                (core_not_source_blocked, "no_source_block_in_core_path"),
            )
            if ok
        ],
    }


def near_peak_confirmation(row: Mapping[str, Any]) -> dict[str, Any]:
    heating = str_path(row.get("heating_path"))
    core = str_path(row.get("core_confidence_path"))
    temp_near_max = "peak_locked" in heating or "stalling" in heating
    warming_slows = "stalling" in heating or ("peak_locked" in heating and not has_any(heating, UPSIDE_PATHS))
    neighbor_not_rising = False
    core_stable = bool(core) and last_value(core) not in LATE_OR_BLOCKED_CORE
    no_weather_upside = not has_any(heating, UPSIDE_PATHS)
    passed = temp_near_max and warming_slows and neighbor_not_rising and core_stable and no_weather_upside
    missing = [
        name
        for name, ok in (
            ("temp_near_max", temp_near_max),
            ("warming_slows", warming_slows),
            ("neighbor_not_rising", neighbor_not_rising),
            ("core_stable", core_stable),
            ("no_clear_weather_upside", no_weather_upside),
        )
        if not ok
    ]
    return {
        "near_peak_confirmation_passed": passed,
        "bucket_hold_state": "confirmed_bucket_hold_signal" if passed else "waiting_near_peak_confirmation",
        "near_peak_confirmation_missing": missing,
        "near_peak_confirmation_components": {
            "temp_near_max": temp_near_max,
            "warming_slows": warming_slows,
            "neighbor_not_rising": neighbor_not_rising,
            "core_stable": core_stable,
            "no_clear_weather_upside": no_weather_upside,
        },
    }


def after_fact_precursor(row: Mapping[str, Any]) -> dict[str, Any]:
    heating = str_path(row.get("heating_path"))
    early_bucket = bucket_seen_before_focus(row)
    path_bucket = bucket_seen_in_paths(row)
    warming = has_any(heating, WARMING_PATHS)
    candidate = bool((early_bucket or path_bucket) and warming)
    return {
        "after_fact_precursor_class": "real_pre_move_precursor_candidate" if candidate else "unpredictable_after_fact_lesson",
        "after_fact_precursor_reasons": [
            reason
            for ok, reason in (
                (early_bucket, "truth_bucket_was_primary_or_runner_before_focus"),
                (path_bucket, "truth_bucket_appeared_in_bucket_paths"),
                (warming, "warming_path_supported_possible_move"),
            )
            if ok
        ],
    }


def classify_repair(row: Mapping[str, Any]) -> dict[str, Any]:
    status = str(row.get("replay_status") or "")
    base = {
        "repair_type": status.replace("_learning", ""),
        "repair_priority": "P1",
        "paper_promotion_advice": "paper_only_after_replay_repair_and_settled_truth",
        "tg_promotion_advice": "keep_tg_strict_until_paper_hit_rate_and_tg_match_rate_improve",
    }
    if status == "late_context_learning":
        watch = pre_peak_runner_watch(row)
        return {
            **base,
            **watch,
            "repair_action": "add_pre_peak_runner_watch",
            "repair_proposal": "Create early watch when runner/neighbor bucket is visible, warming is active, weather is not source-blocked, and focus is not ready.",
            "replay_delta_bucket": "late_context_to_pre_peak_runner_watch" if watch["pre_peak_runner_watch_candidate"] else "late_context_unresolved",
            "paper_lane_after_repair": "watch_only_paper_candidate" if watch["pre_peak_runner_watch_candidate"] else "no_paper_promotion",
        }
    if status == "too_early_learning":
        confirm = near_peak_confirmation(row)
        return {
            **base,
            **confirm,
            "repair_action": "require_near_peak_confirmation_for_bucket_hold",
            "repair_proposal": "Bucket hold is a signal only after near-peak confirmation; before that it is waiting-state, not Telegram.",
            "replay_delta_bucket": "too_early_to_waiting_state" if not confirm["near_peak_confirmation_passed"] else "too_early_to_confirmed_hold",
            "paper_lane_after_repair": "block_until_near_peak_confirmation" if not confirm["near_peak_confirmation_passed"] else "paper_candidate_after_confirmation",
        }
    if status == "after_fact_learning":
        precursor = after_fact_precursor(row)
        has_precursor = precursor["after_fact_precursor_class"] == "real_pre_move_precursor_candidate"
        return {
            **base,
            **precursor,
            "repair_action": "split_after_fact_precursor_vs_hindsight",
            "repair_proposal": "Promote only cases with a pre-move bucket/weather precursor into replay repair; keep no-precursor cases as lessons.",
            "replay_delta_bucket": "after_fact_to_precursor_replay" if has_precursor else "after_fact_to_unpredictable_lesson",
            "paper_lane_after_repair": "precursor_replay_only" if has_precursor else "lesson_only_no_paper",
        }
    return {
        **base,
        "repair_action": "no_timing_repair",
        "repair_proposal": "No timing P1 repair required.",
        "replay_delta_bucket": "no_delta",
        "paper_lane_after_repair": "no_paper_promotion",
    }


def build_rows(replay_rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in replay_rows:
        if str(row.get("replay_status") or "") not in P1_STATUSES:
            continue
        repair = classify_repair(row)
        out.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "replay_status": row.get("replay_status"),
                "head_visibility_answer": row.get("head_visibility_answer"),
                "focus_delay_minutes": row.get("focus_delay_minutes"),
                "first_primary_bucket": row.get("first_primary_bucket"),
                "first_runner_bucket": row.get("first_runner_bucket"),
                "latest_primary_bucket": row.get("latest_primary_bucket"),
                "truth_bucket": row.get("truth_bucket"),
                "heating_path": row.get("heating_path"),
                "core_confidence_path": row.get("core_confidence_path"),
                "late_detection_reason": row.get("late_detection_reason"),
                "expected_early_signal": row.get("expected_early_signal"),
                "read_only": True,
                "model_quality_only": True,
                "orders_sent": 0,
                "telegram_sends": 0,
                "live_flags_changed": False,
                "risk_limits_changed": False,
                **repair,
            }
        )
    out.sort(key=lambda item: (str(item.get("repair_type")), str(item.get("icao")), str(item.get("local_date"))))
    return out


def replay_status_counts(replay_rows: list[Mapping[str, Any]]) -> Counter[str]:
    return Counter(str(row.get("replay_status") or "") for row in replay_rows)


def projected_replay_delta(repair_rows: list[Mapping[str, Any]], replay_rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    by_delta = Counter(str(row.get("replay_delta_bucket") or "") for row in repair_rows)
    by_replay_status = replay_status_counts(replay_rows)
    measured_watch = by_replay_status.get("pre_peak_runner_watch_replay", 0)
    measured_waiting_hold = by_replay_status.get("bucket_hold_waiting_near_peak_replay", 0)
    return {
        "measured_replay_delta": {
            "pre_peak_runner_watch_replay": measured_watch,
            "bucket_hold_waiting_near_peak_replay": measured_waiting_hold,
            "late_context_remaining": by_replay_status.get("late_context_learning", 0),
            "too_early_remaining": by_replay_status.get("too_early_learning", 0),
            "after_fact_remaining": by_replay_status.get("after_fact_learning", 0),
            "too_early": 0,
            "after_fact": 0,
            "note": (
                "Measured from intraday replay after repair gates. "
                "Zero pre_peak_runner_watch means current rows did not meet early-watch conditions."
            ),
        },
        "projected_replay_delta": {
            "late_context_to_pre_peak_runner_watch": by_delta.get("late_context_to_pre_peak_runner_watch", 0),
            "too_early_to_waiting_state": by_delta.get("too_early_to_waiting_state", 0),
            "after_fact_to_precursor_replay": by_delta.get("after_fact_to_precursor_replay", 0),
            "after_fact_to_unpredictable_lesson": by_delta.get("after_fact_to_unpredictable_lesson", 0),
        },
    }


def paper_advice(paper_summary: Mapping[str, Any], tg_summary: Mapping[str, Any]) -> dict[str, Any]:
    tg_rate = safe_float(tg_summary.get("card_match_rate_on_closed"))
    pending = safe_int(paper_summary.get("paper_pending_truth_rows_all")) or 0
    closed = safe_int(paper_summary.get("paper_closed_rows_all")) or 0
    advice = "do_not_promote_to_tg_or_live"
    reasons = []
    if pending > 0:
        reasons.append(f"paper_pending_truth:{pending}")
    if closed < 10:
        reasons.append(f"paper_closed_too_small:{closed}")
    if tg_rate is not None and tg_rate <= 0.4211:
        reasons.append(f"tg_match_rate_not_above_baseline:{tg_rate:.4f}")
    if not reasons:
        advice = "eligible_for_next_paper_review_gate"
    return {
        "paper_promotion_advice": advice,
        "paper_promotion_reasons": reasons,
        "tg_match_rate_baseline": 0.4211,
        "tg_match_rate_current": tg_rate,
    }


def final_verdict(summary_row: Mapping[str, Any]) -> str:
    if safe_int(summary_row.get("active_p1")) > 0:
        return "repair_required_before_paper_or_tg_expansion"
    if (safe_float(summary_row.get("tg_match_rate_current")) or 0.0) <= 0.4211:
        return "tg_strict_until_match_rate_improves"
    return "ready_for_next_paper_gate"


def build_payload(
    *,
    replay_json: Path = REPLAY_JSON,
    paper_json: Path = PAPER_JSON,
    tg_resolve_json: Path = TG_RESOLVE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    replay_payload = read_json(replay_json)
    paper_payload = read_json(paper_json)
    tg_payload = read_json(tg_resolve_json)
    replay_rows = rows(replay_payload)
    repair_rows = build_rows(replay_rows)
    by_type = Counter(str(row.get("repair_type") or "") for row in repair_rows)
    by_action = Counter(str(row.get("repair_action") or "") for row in repair_rows)
    by_paper_lane = Counter(str(row.get("paper_lane_after_repair") or "") for row in repair_rows)
    replay_delta = projected_replay_delta(repair_rows, replay_rows)
    advice = paper_advice(summary(paper_payload), summary(tg_payload))
    summary_row = {
        "rows": len(repair_rows),
        "active_p1": len(repair_rows),
        "by_repair_type": dict(by_type),
        "by_repair_action": dict(by_action),
        "by_paper_lane_after_repair": dict(by_paper_lane),
        "late_context_pre_peak_runner_watch_candidates": sum(1 for row in repair_rows if row.get("pre_peak_runner_watch_candidate")),
        "too_early_waiting_state_rows": sum(1 for row in repair_rows if row.get("bucket_hold_state") == "waiting_near_peak_confirmation"),
        "after_fact_precursor_candidates": sum(1 for row in repair_rows if row.get("after_fact_precursor_class") == "real_pre_move_precursor_candidate"),
        "after_fact_unpredictable_lessons": sum(1 for row in repair_rows if row.get("after_fact_precursor_class") == "unpredictable_after_fact_lesson"),
        "repair_order": [
            "timing_board",
            "late_context_pre_peak_runner_watch",
            "too_early_near_peak_confirmation",
            "after_fact_precursor_split",
            "intraday_replay",
            "paper",
            "tg_strict",
        ],
        **replay_delta,
        **advice,
    }
    summary_row["final_verdict"] = final_verdict(summary_row)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_timing_repair_board",
        "read_only": True,
        "model_quality_only": True,
        "orders_sent": 0,
        "telegram_sends": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": summary_row,
        "rows": repair_rows,
        "source_paths": {
            "replay_json": str(replay_json),
            "paper_json": str(paper_json),
            "tg_resolve_json": str(tg_resolve_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# Weather Brain Timing Repair Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only timing repair audit**. No Telegram sends, no orders, no live flags, no risk-limit changes.",
        "",
        f"- Final verdict: **{s.get('final_verdict')}**",
        f"- Active P1 rows: **{s.get('active_p1')}**",
        f"- By repair type: `{s.get('by_repair_type')}`",
        f"- By repair action: `{s.get('by_repair_action')}`",
        f"- Paper lanes after repair: `{s.get('by_paper_lane_after_repair')}`",
        f"- Late context watch candidates: **{s.get('late_context_pre_peak_runner_watch_candidates')}**",
        f"- Too early waiting-state rows: **{s.get('too_early_waiting_state_rows')}**",
        f"- After-fact precursor / lesson: **{s.get('after_fact_precursor_candidates')} / {s.get('after_fact_unpredictable_lessons')}**",
        f"- Measured replay delta: `{s.get('measured_replay_delta')}`",
        f"- Projected replay delta: `{s.get('projected_replay_delta')}`",
        f"- Paper promotion: **{s.get('paper_promotion_advice')}** `{s.get('paper_promotion_reasons')}`",
        "",
        "## Repair Order",
        "",
    ]
    for item in s.get("repair_order") or []:
        lines.append(f"- `{item}`")
    lines.extend(
        [
            "",
            "## Repair Rows",
            "",
            "| Type | ICAO | Date | Delay | Repair | Proposal | Paper lane |",
            "|---|---:|---:|---:|---|---|---|",
        ]
    )
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {kind} | `{icao}` | {date} | {delay} | {action} | {proposal} | {paper} |".format(
                kind=row.get("repair_type"),
                icao=row.get("icao"),
                date=row.get("local_date"),
                delay=row.get("focus_delay_minutes"),
                action=row.get("repair_action"),
                proposal=row.get("repair_proposal"),
                paper=row.get("paper_lane_after_repair"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "repair_type",
    "icao",
    "city",
    "local_date",
    "replay_status",
    "focus_delay_minutes",
    "first_primary_bucket",
    "first_runner_bucket",
    "latest_primary_bucket",
    "truth_bucket",
    "repair_action",
    "repair_proposal",
    "pre_peak_runner_watch_candidate",
    "bucket_hold_state",
    "after_fact_precursor_class",
    "replay_delta_bucket",
    "paper_lane_after_repair",
    "tg_promotion_advice",
]


def compact(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return value


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow({field: compact(row.get(field)) for field in CSV_FIELDS})


def run_weather_brain_timing_repair_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_timing_repair_board()
    s = payload["summary"]
    print(
        "weather_brain_timing_repair_board "
        f"p1={s['active_p1']} verdict={s['final_verdict']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
