#!/usr/bin/env python3
"""Active P0 drilldown for weather-brain quality.

This board is deliberately model-quality only. It explains the current active
P0/P1 weather-brain repair cases in plain diagnostic lanes: source, bucket
vision, weather-variable disagreement, runner-up ambiguity, and surface gaps.
It does not read trading, strategy, PnL, execution, or order inputs.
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
GAP_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
FULL_JSON = ANALYSIS_DIR / "weather_brain_full_coverage_audit.json"
LADDER_JSON = ANALYSIS_DIR / "bucket_ladder_health_board.json"
WEATHER_JSON = ANALYSIS_DIR / "weather_variable_impact_board.json"
HEATING_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
PROBABILITY_JSON = ANALYSIS_DIR / "bucket_probability_core_board.json"
CORE_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
SOURCE_WORKLIST_JSON = ANALYSIS_DIR / "source_runtime_repair_worklist.json"
SOURCE_PROGRESS_JSON = ANALYSIS_DIR / "source_runtime_repair_progress.json"
SOURCE_CLEARANCE_JSON = ANALYSIS_DIR / "source_runtime_repair_clearance_review.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_active_p0_drilldown_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_active_p0_drilldown_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_active_p0_drilldown_board.csv"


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
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def by_icao_date(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or row.get("latest_surface_date") or "")
        if icao and local_date:
            out[(icao, local_date)] = row
    return out


def select_row(
    *,
    icao: str,
    local_date: str,
    row_map: Mapping[str, Mapping[str, Any]],
    date_map: Mapping[tuple[str, str], Mapping[str, Any]],
) -> Mapping[str, Any]:
    if local_date and (icao, local_date) in date_map:
        return date_map[(icao, local_date)]
    fallback = row_map.get(icao, {})
    fallback_date = str(fallback.get("local_date") or fallback.get("latest_surface_date") or "")
    if local_date and fallback_date and fallback_date != local_date:
        return {}
    return fallback


def preferred_ladder_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            grouped.setdefault(icao, []).append(row)

    def score(row: Mapping[str, Any]) -> tuple[int, str]:
        historical = str(row.get("action") or "") == "backfill_market_bucket_coverage_lesson"
        date = str(row.get("local_date") or row.get("latest_surface_date") or "")
        return (0 if historical else 1, date)

    return {icao: max(items, key=score) for icao, items in grouped.items()}


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def safe_float(value: Any) -> float | None:
    if value in (None, "", "—", "n/a"):
        return None
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def choose_lane(issues: list[str], gaps: list[str]) -> str:
    all_items = set(issues) | set(gaps)
    if "active_source_blocks_brain" in all_items or "source_blocks_brain" in all_items:
        return "source_blocks_brain"
    if "active_bucket_vision_gap" in all_items or "bucket_vision_incomplete" in all_items:
        return "bucket_vision_gap"
    if "active_weather_disagrees_with_bucket_reasoning" in all_items or "weather_variables_disagree_with_heating" in all_items:
        return "weather_reasoning_conflict"
    if "runner_up_too_close_for_single_bucket_claim" in all_items or "runner_up_too_close" in all_items:
        return "runner_up_ambiguity"
    if "surface_too_broad_for_confident_bucket" in all_items or "surface_too_broad" in all_items:
        return "surface_too_broad"
    if "weather_archive_date_gap_for_explanation" in all_items or "weather_archive_date_gap" in all_items:
        return "weather_archive_gap"
    return "quality_watch"


def explain_head_impact(lane: str) -> str:
    if lane == "source_blocks_brain":
        return "голова видит активный heating/bucket, но источник не дает доверять выводу"
    if lane == "bucket_vision_gap":
        return "голова выбрала bucket, но глаза не покрывают всю текущую bucket-ladder"
    if lane == "weather_reasoning_conflict":
        return "погодные переменные спорят с выбранным bucket или heating path"
    if lane == "runner_up_ambiguity":
        return "primary bucket слишком близок к runner-up, нельзя делать один жесткий вывод"
    if lane == "surface_too_broad":
        return "probability surface слишком широкая для уверенного bucket"
    if lane == "weather_archive_gap":
        return "погодное объяснение ограничено дыркой archive/date coverage"
    return "явного активного дефекта головы не найдено, нужен truth follow-up"


def choose_next_repair(lane: str, repairs: list[str]) -> str:
    if lane == "source_blocks_brain":
        for repair in repairs:
            if "source" in repair:
                return repair
    if lane == "bucket_vision_gap":
        for repair in repairs:
            if "primary_quote" in repair or "quote" in repair or "bucket" in repair or "ladder" in repair:
                return repair
    if lane == "weather_reasoning_conflict":
        for repair in repairs:
            if "weather" in repair or "heating" in repair:
                return repair
    if lane == "runner_up_ambiguity":
        for repair in repairs:
            if "runner" in repair or "primary" in repair or "neighbor" in repair:
                return repair
    return repairs[0] if repairs else "keep_collecting_truth"


def source_clearance_map(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return by_icao(payload)


def build_payload(
    *,
    brain_json: Path = BRAIN_JSON,
    gap_json: Path = GAP_JSON,
    full_json: Path = FULL_JSON,
    ladder_json: Path = LADDER_JSON,
    weather_json: Path = WEATHER_JSON,
    heating_json: Path = HEATING_JSON,
    probability_json: Path = PROBABILITY_JSON,
    core_json: Path = CORE_JSON,
    source_worklist_json: Path = SOURCE_WORKLIST_JSON,
    source_progress_json: Path = SOURCE_PROGRESS_JSON,
    source_clearance_json: Path = SOURCE_CLEARANCE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    brain_map = by_icao(read_json(brain_json))
    gap_map = by_icao(read_json(gap_json))
    full_map = by_icao(read_json(full_json))
    ladder_map = preferred_ladder_by_icao(read_json(ladder_json))
    weather_map = by_icao(read_json(weather_json))
    weather_date_map = by_icao_date(read_json(weather_json))
    heating_map = by_icao(read_json(heating_json))
    heating_date_map = by_icao_date(read_json(heating_json))
    probability_map = by_icao(read_json(probability_json))
    probability_date_map = by_icao_date(read_json(probability_json))
    core_map = by_icao(read_json(core_json))
    core_date_map = by_icao_date(read_json(core_json))
    source_worklist_map = by_icao(read_json(source_worklist_json))
    source_progress_map = by_icao(read_json(source_progress_json))
    source_clearance = source_clearance_map(read_json(source_clearance_json))
    full_summary = read_json(full_json).get("summary") or {}
    active_p0 = set(str(item).upper() for item in full_summary.get("active_p0_icaos") or [])
    p1 = set(str(item).upper() for item in full_summary.get("p1_icaos") or [])
    active_gap_targets = {
        icao
        for icao, row in gap_map.items()
        if str(row.get("priority") or "").upper() in {"P0", "P1"}
    }
    targets = sorted((active_p0 | p1).intersection(active_gap_targets))

    out_rows: list[dict[str, Any]] = []
    for icao in targets:
        brain = brain_map.get(icao, {})
        gap = gap_map.get(icao, {})
        full = full_map.get(icao, {})
        ladder = ladder_map.get(icao, {})
        local_date = str(brain.get("local_date") or gap.get("local_date") or ladder.get("local_date") or full.get("local_date") or "")
        weather = select_row(icao=icao, local_date=local_date, row_map=weather_map, date_map=weather_date_map)
        heating = select_row(icao=icao, local_date=local_date, row_map=heating_map, date_map=heating_date_map)
        probability = select_row(icao=icao, local_date=local_date, row_map=probability_map, date_map=probability_date_map)
        core = select_row(icao=icao, local_date=local_date, row_map=core_map, date_map=core_date_map)
        source_worklist = source_worklist_map.get(icao, {})
        source_progress = source_progress_map.get(icao, {})
        clearance = source_clearance.get(icao, {})
        issues = listify(full.get("coverage_issues"))
        gaps = listify(gap.get("brain_gaps"))
        lane = choose_lane(issues, gaps)
        severity = str(full.get("severity") or gap.get("priority") or "")
        repairs = listify(full.get("repair_actions")) or listify(gap.get("repair_actions"))
        missing_quote_buckets = ladder.get("missing_quote_buckets") if isinstance(ladder.get("missing_quote_buckets"), list) else []
        primary_bucket = brain.get("primary_bucket")
        if lane == "bucket_vision_gap" and missing_quote_buckets:
            quote_repair = (
                "repair_primary_quote_coverage"
                if primary_bucket in missing_quote_buckets
                else "repair_neighbor_quote_coverage"
            )
            repairs = [quote_repair] + [repair for repair in repairs if repair != quote_repair]
        clearance_verdict = str(clearance.get("clearance_verdict") or "")
        source_repair_registered = bool(source_worklist or source_progress or clearance)
        source_cleared = clearance_verdict in {"clear_to_watch", "clear_to_watch_with_evidence_note"}
        if lane == "source_blocks_brain" and not source_repair_registered:
            repairs = ["register_active_source_block_in_source_repair_worklist"] + repairs
        if lane == "source_blocks_brain" and clearance_verdict == "hold_repair":
            repairs = ["repair_or_clear_source_before_model_judgment"] + [
                repair for repair in repairs if repair != "repair_or_clear_source_before_model_judgment"
            ]
        if lane == "source_blocks_brain" and source_cleared:
            repairs = ["sync_brain_source_trust_with_clearance_review"] + [
                repair for repair in repairs if repair != "register_active_source_block_in_source_repair_worklist"
            ]
        out_rows.append(
            {
                "severity": severity,
                "icao": icao,
                "city": brain.get("city") or gap.get("city") or ladder.get("city") or core.get("city"),
                "local_date": local_date,
                "diagnostic_lane": lane,
                "head_impact": explain_head_impact(lane),
                "brain_verdict": brain.get("brain_verdict"),
                "primary_bucket": brain.get("primary_bucket"),
                "best_probability": brain.get("best_probability") or probability.get("best_probability"),
                "runner_gap": full.get("runner_gap") or gap.get("runner_gap"),
                "runner_up_buckets": brain.get("runner_up_buckets") or gap.get("runner_up_buckets"),
                "heating_path": heating.get("heating_path") or brain.get("heating_path"),
                "weather_trust_verdict": weather.get("weather_trust_verdict") or brain.get("weather_trust_verdict"),
                "weather_impact": weather.get("weather_impact"),
                "weather_impact_score": weather.get("weather_impact_score"),
                "weather_source": weather.get("weather_source"),
                "cloud_signal": weather.get("cloud_signal"),
                "moisture_signal": weather.get("moisture_signal"),
                "wind_signal": weather.get("wind_signal"),
                "source_trust": brain.get("source_trust"),
                "source_grade": core.get("source_grade"),
                "source_status": ladder.get("source_status"),
                "source_repair_registered": source_repair_registered,
                "source_clearance_verdict": clearance_verdict or None,
                "source_repair_lane": source_worklist.get("repair_lane") or source_progress.get("repair_lane"),
                "source_repair_status": source_worklist.get("repair_status") or source_progress.get("repair_status") or clearance.get("repair_status"),
                "ladder_action": ladder.get("action"),
                "quote_status": ladder.get("quote_status"),
                "surface_status": ladder.get("surface_status"),
                "missing_quote_buckets": missing_quote_buckets,
                "probability_summary": brain.get("probability_summary") or probability.get("probability_summary"),
                "coverage_issues": issues,
                "brain_gaps": gaps,
                "repair_actions": repairs,
                "next_repair": choose_next_repair(lane, repairs),
                "why_this_bucket": brain.get("why_this_bucket"),
                "what_would_change_my_mind": brain.get("what_would_change_my_mind"),
                "model_quality_only": True,
                "market_inputs_used": False,
                "strategy_inputs_used": False,
                "orders_sent": 0,
            }
        )

    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    out_rows.sort(key=lambda row: (priority_order.get(str(row.get("severity")), 9), str(row.get("diagnostic_lane")), str(row.get("icao"))))
    by_lane = Counter(str(row.get("diagnostic_lane")) for row in out_rows)
    by_severity = Counter(str(row.get("severity")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_active_p0_drilldown_board",
        "read_only": True,
        "model_quality_only": True,
        "market_inputs_used": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
        "summary": {
            "rows": len(out_rows),
            "by_severity": dict(by_severity),
            "by_diagnostic_lane": dict(by_lane),
            "active_p0_icaos": [row["icao"] for row in out_rows if row.get("severity") == "P0"],
            "p1_icaos": [row["icao"] for row in out_rows if row.get("severity") == "P1"],
            "top_repairs": [
                {
                    "icao": row.get("icao"),
                    "severity": row.get("severity"),
                    "lane": row.get("diagnostic_lane"),
                    "next_repair": row.get("next_repair"),
                }
                for row in out_rows[:10]
            ],
        },
        "rows": out_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    lines = [
        "# Weather Brain Active P0 Drilldown",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Model-quality only: no trading, strategy, PnL, execution, or order inputs.",
        "",
        "```json",
        json.dumps(payload.get("summary", {}), ensure_ascii=False, indent=2),
        "```",
        "",
        "| Severity | ICAO | Lane | Primary | Runner Gap | Head Impact | Next Repair |",
        "|---|---:|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {severity} | `{icao}` | {lane} | {primary} | {gap} | {impact} | {repair} |".format(
                severity=row.get("severity"),
                icao=row.get("icao"),
                lane=row.get("diagnostic_lane"),
                primary=row.get("primary_bucket"),
                gap=row.get("runner_gap"),
                impact=row.get("head_impact"),
                repair=row.get("next_repair"),
            )
        )
    return "\n".join(lines) + "\n"


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    rows_out = [row for row in payload.get("rows") or [] if isinstance(row, Mapping)]
    if rows_out:
        with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows_out[0].keys()), extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows_out)


def run_weather_brain_active_p0_drilldown_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_active_p0_drilldown_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
