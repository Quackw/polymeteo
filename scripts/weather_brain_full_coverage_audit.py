#!/usr/bin/env python3
"""Full coverage audit for the weather brain.

This is a model-quality audit, not a trading board. It looks across the brain,
repair, ladder, weather-variable, and heating-path boards to find classes of
misses that can make the model look at the wrong bucket, stale context, or an
incomplete evidence surface.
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
BRAIN_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
REPAIR_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
LADDER_JSON = ANALYSIS_DIR / "bucket_ladder_health_board.json"
WEATHER_JSON = ANALYSIS_DIR / "weather_variable_impact_board.json"
HEATING_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
TRUTH_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_full_coverage_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_full_coverage_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_full_coverage_audit.csv"


ACTIVE_VERDICTS = {
    "brain_primary_bucket_focus",
    "brain_primary_with_neighbor_watch",
    "brain_weather_watch",
    "brain_uncertain",
    "brain_bucket_vision_repair",
}
SINGLE_BUCKET_CLAIM_VERDICTS = {
    "brain_primary_bucket_focus",
    "brain_primary_with_neighbor_watch",
    "brain_weather_watch",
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


def latest_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        key = str(row.get("local_date") or row.get("detected_at_utc") or row.get("snapshot_hour_utc") or "")
        old = out.get(icao, {})
        old_key = str(old.get("local_date") or old.get("detected_at_utc") or old.get("snapshot_hour_utc") or "")
        if icao not in out or key >= old_key:
            out[icao] = row
    return out


def preferred_ladder_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            grouped.setdefault(icao, []).append(row)

    def score(row: Mapping[str, Any]) -> tuple[int, str]:
        action = str(row.get("action") or "")
        historical = action == "backfill_market_bucket_coverage_lesson"
        date = str(row.get("local_date") or row.get("latest_surface_date") or "")
        return (0 if historical else 1, date)

    return {icao: max(items, key=score) for icao, items in grouped.items()}


def safe_float(value: Any) -> float | None:
    if value in (None, "", "—", "n/a"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed


def runner_gap(row: Mapping[str, Any]) -> float | None:
    best = safe_float(row.get("best_probability"))
    runners = row.get("runner_up_buckets")
    if best is None or not isinstance(runners, list) or not runners or not isinstance(runners[0], Mapping):
        return None
    runner = safe_float(runners[0].get("probability"))
    return None if runner is None else round(best - runner, 6)


def primary_probability_issue(row: Mapping[str, Any]) -> str | None:
    gap = runner_gap(row)
    if gap is not None and gap < 0:
        return "primary_not_top_probability"
    return None


def add_issue(issues: list[str], repairs: list[str], issue: str, repair: str) -> None:
    issues.append(issue)
    repairs.append(repair)


def classify_row(
    *,
    brain: Mapping[str, Any],
    repair: Mapping[str, Any],
    ladder: Mapping[str, Any],
    weather: Mapping[str, Any],
    heat: Mapping[str, Any],
    truth: Mapping[str, Any],
) -> tuple[str, list[str], list[str], str]:
    issues: list[str] = []
    repairs: list[str] = []
    brain_verdict = str(brain.get("brain_verdict") or "")
    repair_priority = str(repair.get("priority") or "")
    heating_path = str(heat.get("heating_path") or brain.get("heating_path") or "")
    source_trust = str(brain.get("source_trust") or "")
    ladder_action = str(ladder.get("action") or repair.get("ladder_action") or "")
    weather_trust = str(weather.get("weather_trust_verdict") or brain.get("weather_trust_verdict") or "")
    weather_source = str(weather.get("weather_source") or "")
    ladder_source_status = str(ladder.get("source_status") or "")
    bucket_risk = str(brain.get("bucket_risk") or repair.get("bucket_risk") or "")
    brain_date = str(brain.get("local_date") or repair.get("local_date") or "")
    ladder_date = str(ladder.get("local_date") or "")
    stale_ladder = bool(brain_date and ladder_date and brain_date != ladder_date)
    gap = runner_gap(brain)
    primary_issue = primary_probability_issue(brain)
    late_context = heating_path == "peak_locked" or source_trust == "late_context_only" or weather_trust == "late_weather_context_only" or ladder_source_status == "source_late_context"
    active_source_block = brain_verdict == "brain_blocked_source" and not late_context
    active = (brain_verdict in ACTIVE_VERDICTS or active_source_block) and not late_context and not stale_ladder

    if primary_issue:
        add_issue(issues, repairs, primary_issue, "rebuild_brain_probability_surface_without_double_normalization")
    if stale_ladder:
        add_issue(issues, repairs, "stale_ladder_context_mixed_into_current_brain", "join_ladder_by_city_and_local_date_before_scoring")
    if ladder_action == "backfill_market_bucket_coverage_lesson":
        add_issue(issues, repairs, "historical_lesson_selected_as_current_context", "prefer_current_ladder_row_before_brain_scoring")
    if ladder_action == "repair_market_bucket_coverage" and not stale_ladder:
        add_issue(issues, repairs, "current_market_bucket_gap_not_routed_to_brain", "route_market_gap_bucket_into_weather_brain_lessons")
    if active and ladder_action in {"repair_quote_coverage", "repair_partial_quote_coverage", "repair_market_bucket_coverage"}:
        add_issue(issues, repairs, "active_bucket_vision_gap", "repair_current_bucket_ladder_or_quote_coverage")
    if active and str(ladder.get("surface_status") or repair.get("surface_status") or "") in {"surface_missing", "surface_narrow"}:
        add_issue(issues, repairs, "active_probability_surface_gap", "repair_probability_surface_before_bucket_verdict")
    if active_source_block:
        add_issue(issues, repairs, "active_source_blocks_brain", "repair_or_clear_source_before_model_judgment")
    if gap is not None and gap <= 0.08:
        if brain_verdict in (SINGLE_BUCKET_CLAIM_VERDICTS | {"brain_bucket_vision_repair"}):
            add_issue(issues, repairs, "runner_up_too_close_for_single_bucket_claim", "keep_primary_and_runner_up_as_joint_weather_hypothesis")
        else:
            add_issue(issues, repairs, "runner_up_close_but_brain_kept_uncertain", "keep_primary_and_runner_up_as_joint_weather_hypothesis")
    if bucket_risk == "broad_bucket_risk":
        if brain_verdict in SINGLE_BUCKET_CLAIM_VERDICTS:
            add_issue(issues, repairs, "surface_too_broad_for_confident_bucket", "lower_confidence_or_concentrate_probability_surface")
        else:
            add_issue(issues, repairs, "surface_broad_but_brain_kept_uncertain", "keep_uncertain_until_surface_concentrates")
    if weather_trust in {"insufficient_weather_variables", "weather_variables_incomplete"} and weather_source == "hourly_archive_date_gap":
        add_issue(issues, repairs, "weather_archive_date_gap_for_explanation", "backfill_or_refresh_hourly_weather_archive_for_brain_date")
    elif weather_trust in {"insufficient_weather_variables", "weather_variables_incomplete"}:
        add_issue(issues, repairs, "weather_variables_missing_for_explanation", "restore_weather_variable_inputs_or_mark_explanation_incomplete")
    if active and brain_verdict in (SINGLE_BUCKET_CLAIM_VERDICTS | {"brain_bucket_vision_repair"}) and weather_trust in {"weather_warns_against_bucket_chase", "fragile_heating_path_weather_risk"}:
        add_issue(issues, repairs, "active_weather_disagrees_with_bucket_reasoning", "reconcile_weather_variables_with_heating_path_before_bucket_claim")
    if weather_trust == "late_weather_context_only" and active:
        add_issue(issues, repairs, "active_brain_uses_late_weather_context", "separate_late_context_from_active_weather_reasoning")
    if brain_verdict == "brain_blocked_source" and heating_path == "peak_locked":
        add_issue(issues, repairs, "spent_source_block_not_active_decision", "keep_as_repair_tail_not_active_p0")
    if truth.get("audit_verdict") in {"wrong_bucket", "neighbor_miss"}:
        add_issue(issues, repairs, f"truth_miss_{truth.get('audit_verdict')}", "open_brain_lesson_for_bucket_selection")
    if repair_priority == "P0" and not active and ladder_action != "repair_market_bucket_coverage":
        add_issue(issues, repairs, "p0_not_active_context", "downgrade_or_route_to_repair_tail")

    if not issues:
        add_issue(issues, repairs, "no_full_coverage_gap_detected", "keep_collecting_truth")

    severity = "P0" if any(issue.startswith("active_") or issue.startswith("truth_miss") or issue == "current_market_bucket_gap_not_routed_to_brain" for issue in issues) else "P1"
    if issues == ["no_full_coverage_gap_detected"]:
        severity = "P2"
    if issues == ["surface_broad_but_brain_kept_uncertain"]:
        severity = "P2"
    if set(issues).issubset({"surface_broad_but_brain_kept_uncertain", "runner_up_close_but_brain_kept_uncertain"}):
        severity = "P2"
    if repair_priority == "P1" and any(
        issue not in {"surface_broad_but_brain_kept_uncertain", "no_full_coverage_gap_detected"} for issue in issues
    ):
        severity = "P1"
    if "p0_not_active_context" in issues:
        severity = "P1"
    return severity, sorted(set(issues)), sorted(set(repairs)), "active" if active else "spent_or_repair_tail"


def build_payload(
    *,
    brain_json: Path = BRAIN_JSON,
    repair_json: Path = REPAIR_JSON,
    ladder_json: Path = LADDER_JSON,
    weather_json: Path = WEATHER_JSON,
    heating_json: Path = HEATING_JSON,
    truth_json: Path = TRUTH_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    brain_map = latest_by_icao(read_json(brain_json))
    repair_map = latest_by_icao(read_json(repair_json))
    ladder_map = preferred_ladder_by_icao(read_json(ladder_json))
    weather_map = latest_by_icao(read_json(weather_json))
    heat_map = latest_by_icao(read_json(heating_json))
    truth_map = latest_by_icao(read_json(truth_json))
    all_icaos = sorted(set(brain_map) | set(repair_map) | set(ladder_map) | set(weather_map) | set(heat_map))

    out_rows: list[dict[str, Any]] = []
    for icao in all_icaos:
        brain = brain_map.get(icao, {})
        repair = repair_map.get(icao, {})
        ladder = ladder_map.get(icao, {})
        weather = weather_map.get(icao, {})
        heat = heat_map.get(icao, {})
        truth = truth_map.get(icao, {})
        severity, issues, repair_actions, context_state = classify_row(
            brain=brain,
            repair=repair,
            ladder=ladder,
            weather=weather,
            heat=heat,
            truth=truth,
        )
        out_rows.append(
            {
                "severity": severity,
                "icao": icao,
                "city": brain.get("city") or repair.get("city") or ladder.get("city"),
                "local_date": brain.get("local_date") or repair.get("local_date") or ladder.get("local_date"),
                "context_state": context_state,
                "brain_verdict": brain.get("brain_verdict"),
                "primary_bucket": brain.get("primary_bucket"),
                "best_probability": brain.get("best_probability"),
                "runner_gap": runner_gap(brain),
                "runner_up_buckets": brain.get("runner_up_buckets"),
                "bucket_risk": brain.get("bucket_risk"),
                "source_trust": brain.get("source_trust"),
                "weather_trust_verdict": weather.get("weather_trust_verdict") or brain.get("weather_trust_verdict"),
                "weather_source": weather.get("weather_source"),
                "heating_path": heat.get("heating_path") or brain.get("heating_path"),
                "ladder_action": ladder.get("action") or repair.get("ladder_action"),
                "surface_status": ladder.get("surface_status") or repair.get("surface_status"),
                "quote_status": ladder.get("quote_status") or repair.get("quote_status"),
                "repair_priority": repair.get("priority"),
                "truth_audit_verdict": truth.get("audit_verdict"),
                "coverage_issues": issues,
                "repair_actions": repair_actions,
                "model_quality_only": True,
                "market_inputs_used": False,
                "strategy_inputs_used": False,
                "orders_sent": 0,
            }
        )

    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    out_rows.sort(key=lambda row: (priority_order.get(str(row.get("severity")), 9), str(row.get("icao"))))
    by_severity = Counter(str(row.get("severity")) for row in out_rows)
    by_issue = Counter(issue for row in out_rows for issue in row.get("coverage_issues") or [])
    active_p0 = [str(row.get("icao")) for row in out_rows if row.get("severity") == "P0"]
    p1 = [str(row.get("icao")) for row in out_rows if row.get("severity") == "P1"]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_full_coverage_audit",
        "read_only": True,
        "model_quality_only": True,
        "market_inputs_used": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
        "summary": {
            "rows": len(out_rows),
            "by_severity": dict(by_severity),
            "by_issue": dict(by_issue),
            "active_p0_icaos": active_p0,
            "p1_icaos": p1,
            "top_issues": [
                {
                    "issue": issue,
                    "count": count,
                }
                for issue, count in by_issue.most_common(12)
            ],
        },
        "rows": out_rows,
    }


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    rows_out = list(payload.get("rows") or [])
    if rows_out:
        with OUTPUT_CSV.open("w", newline="", encoding="utf-8") as handle:
            fieldnames = list(rows_out[0].keys())
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows_out)
    lines = [
        "# Weather Brain Full Coverage Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "This is a model-quality audit only. It does not use trading, strategy, PnL, execution, or order inputs.",
        "",
        "## Summary",
        "",
        "```json",
        json.dumps(payload.get("summary", {}), ensure_ascii=False, indent=2),
        "```",
        "",
        "## Top Rows",
        "",
    ]
    for row in rows_out[:20]:
        lines.append(
            f"- `{row.get('severity')}` `{row.get('icao')}` {row.get('brain_verdict')} "
            f"issues={','.join(row.get('coverage_issues') or [])} repair={','.join(row.get('repair_actions') or [])}"
        )
    OUTPUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    payload = build_payload()
    write_outputs(payload)
    summary = payload.get("summary", {})
    print(
        "weather_brain_full_coverage_audit "
        f"rows={summary.get('rows')} severity={summary.get('by_severity')} "
        f"active_p0={summary.get('active_p0_icaos')}"
    )


if __name__ == "__main__":
    main()
