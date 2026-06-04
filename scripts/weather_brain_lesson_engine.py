#!/usr/bin/env python3
"""Lesson engine for the weather brain.

This report turns truth-audit hits and misses into model lessons. It is
weather/core QA only: no prices, strategy boards, execution state, PnL, or
order journals are read.

Core rule enforced here:
temperature = heating path = time of day.

The brain should choose a bucket from the physical day first: current/expected
temperature, remaining heating time, peak state, source trust, and weather
variables. Other systems can read this output later, but they must not drive it.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
TRUTH_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
GAP_REPAIR_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
WEATHER_IMPACT_JSON = ANALYSIS_DIR / "weather_variable_impact_board.json"
HEATING_PATH_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_lesson_engine.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_lesson_engine.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_lesson_engine.csv"

MISS_VERDICTS = {"neighbor_miss", "wrong_bucket"}
CLAIM_VERDICTS = {"exact_hit", "runner_up_hit", "neighbor_miss", "wrong_bucket"}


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


def by_icao_date(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        if icao and local_date:
            out[(icao, local_date)] = row
    return out


def latest_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def runner_bucket_values(value: Any) -> list[int]:
    out: list[int] = []
    if not isinstance(value, list):
        return out
    for item in value:
        if not isinstance(item, Mapping):
            continue
        parsed = safe_float(item.get("bucket"))
        if parsed is not None:
            out.append(int(round(parsed)))
    return out


def pattern_key(row: Mapping[str, Any], weather: Mapping[str, Any], heat: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("heating_path") or heat.get("heating_path") or "unknown_heating"),
            str(row.get("source_trust") or "unknown_source"),
            str(row.get("bucket_risk") or "unknown_bucket_risk"),
            str(weather.get("weather_trust_verdict") or "unknown_weather_variables"),
        ]
    )


def time_heating_problem(row: Mapping[str, Any], weather: Mapping[str, Any], heat: Mapping[str, Any]) -> bool:
    heating_path = str(row.get("heating_path") or heat.get("heating_path") or "")
    brain_verdict = str(row.get("brain_verdict") or "")
    audit_verdict = str(row.get("audit_verdict") or "")
    heat_blockers = set(listify(heat.get("blockers")))
    hours_to_peak = safe_float(heat.get("hours_to_peak") or weather.get("hours_to_peak"))
    warm_60 = safe_float(heat.get("warm_rate_60m_c_h") or weather.get("warm_rate_60m_c_h"))
    required_rate = safe_float(heat.get("required_rate_to_next_bucket"))
    distance = safe_float(heat.get("distance_to_next_bucket") or weather.get("distance_to_next_bucket"))

    if "after_peak_or_closeout" in heat_blockers and audit_verdict in MISS_VERDICTS:
        return True
    if brain_verdict == "brain_late_context" and heating_path == "peak_locked":
        return True
    if audit_verdict in MISS_VERDICTS and heating_path in {"accelerating", "fragile", "peak_locked"}:
        return True
    if hours_to_peak is None and audit_verdict in MISS_VERDICTS:
        return True
    if required_rate is not None and warm_60 is not None and distance is not None and required_rate > warm_60 * 1.35:
        return True
    return False


def diagnose_layer(
    row: Mapping[str, Any],
    gap: Mapping[str, Any],
    weather: Mapping[str, Any],
    heat: Mapping[str, Any],
) -> str:
    audit_verdict = str(row.get("audit_verdict") or "")
    source_trust = str(row.get("source_trust") or "")
    brain_gaps = set(listify(gap.get("brain_gaps")))
    weather_trust = str(weather.get("weather_trust_verdict") or "")

    if source_trust == "source_repair_required" or "source_blocks_brain" in brain_gaps:
        return "source_trust"
    if audit_verdict == "pending_truth":
        return "truth_pending"
    if audit_verdict == "context_only_not_claimed":
        return "context_not_claimed"
    if time_heating_problem(row, weather, heat):
        return "time_heating_bucket_alignment"
    if weather_trust in {"weather_warns_against_bucket_chase", "fragile_heating_path_weather_risk", "insufficient_weather_variables"}:
        return "weather_variable_reasoning"
    if "bucket_vision_incomplete" in brain_gaps or "probability_surface_weak" in brain_gaps:
        return "bucket_vision_or_surface"
    if audit_verdict == "runner_up_hit":
        return "primary_vs_runner_up_selection"
    if audit_verdict == "exact_hit":
        return "reinforce_weather_reasoning"
    if audit_verdict in MISS_VERDICTS:
        return "bucket_selection"
    return "observe_more_truth"


def lesson_type_for(audit_verdict: str, layer: str) -> str:
    if audit_verdict == "exact_hit":
        return "reinforce_primary_bucket_reasoning"
    if audit_verdict == "runner_up_hit":
        return "promote_runner_up_hypothesis"
    if audit_verdict == "neighbor_miss" and layer == "time_heating_bucket_alignment":
        return "repair_time_heating_neighbor_selection"
    if audit_verdict == "wrong_bucket" and layer == "time_heating_bucket_alignment":
        return "repair_time_heating_bucket_alignment"
    if layer == "source_trust":
        return "repair_source_before_bucket_lesson"
    if layer == "weather_variable_reasoning":
        return "repair_weather_variable_bucket_reasoning"
    if layer == "bucket_vision_or_surface":
        return "repair_bucket_surface_coverage"
    if audit_verdict in MISS_VERDICTS:
        return "repair_primary_bucket_selection"
    if audit_verdict == "context_only_not_claimed":
        return "context_only_no_claim"
    if audit_verdict == "pending_truth":
        return "wait_for_truth_before_lesson"
    return "collect_more_brain_truth"


def priority_for(audit_verdict: str, layer: str, confidence: float | None) -> str:
    if audit_verdict == "wrong_bucket":
        return "P0"
    if audit_verdict == "neighbor_miss":
        return "P0" if layer == "time_heating_bucket_alignment" and (confidence or 0) >= 65 else "P1"
    if audit_verdict == "runner_up_hit":
        return "P1"
    if layer in {"source_trust", "bucket_vision_or_surface", "weather_variable_reasoning"}:
        return "P1"
    return "P2"


def brain_rule_for(row: Mapping[str, Any], layer: str, lesson_type: str) -> str:
    primary = row.get("primary_bucket")
    truth = row.get("truth_bucket")
    runners = runner_bucket_values(row.get("runner_up_buckets"))
    heating = row.get("heating_path")

    if layer == "time_heating_bucket_alignment":
        return (
            "Before choosing a primary bucket, verify time-of-day heating: current temperature, warm rate, "
            "hours left to peak, and peak/spent state must all support the bucket. "
            f"Do not lock `{primary}` when the heating path says the day can still migrate toward `{truth}`."
        )
    if lesson_type == "promote_runner_up_hypothesis":
        return (
            f"Truth landed in runner-up {truth}. Keep primary `{primary}` and runner-ups `{runners}` as one "
            "explicit hypothesis set when heating/time evidence has not separated them."
        )
    if lesson_type == "reinforce_primary_bucket_reasoning":
        return f"Pattern worked: heating `{heating}` and source/weather context supported primary `{primary}`; preserve this rule."
    if layer == "source_trust":
        return "Do not learn a bucket rule from this row until source/runtime trust is repaired or explicitly cleared."
    if layer == "weather_variable_reasoning":
        return "Bucket choice must explain cloud, wind, moisture, precipitation, and observed heating impact before becoming primary."
    if layer == "bucket_vision_or_surface":
        return "Do not claim a primary bucket until surface and quote/coverage vision include the local neighbor ladder."
    if lesson_type == "context_only_no_claim":
        return "No bucket lesson: the brain did not make an active weather claim, so this row is context only."
    if lesson_type == "wait_for_truth_before_lesson":
        return "Wait for settled truth before changing core rules."
    return f"Repair primary bucket selection: primary `{primary}` missed truth `{truth}`; inspect heating/time and runner-up explanation first."


def repair_action_for(layer: str, lesson_type: str) -> str:
    if layer == "time_heating_bucket_alignment":
        return "add_or_tighten_time_heating_bucket_gate"
    if layer == "primary_vs_runner_up_selection":
        return "tighten_primary_vs_runner_up_weather_separation"
    if layer == "source_trust":
        return "repair_source_runtime_before_learning_bucket_rule"
    if layer == "weather_variable_reasoning":
        return "add_weather_variable_explanation_to_bucket_verdict"
    if layer == "bucket_vision_or_surface":
        return "repair_bucket_surface_and_neighbor_coverage"
    if lesson_type == "reinforce_primary_bucket_reasoning":
        return "keep_rule_and_collect_more_truth"
    if lesson_type == "context_only_no_claim":
        return "do_not_train_from_context_only_row"
    if lesson_type == "wait_for_truth_before_lesson":
        return "wait_for_truth"
    return "open_core_bucket_reasoning_repair"


def lesson_row(
    row: Mapping[str, Any],
    gap: Mapping[str, Any],
    weather: Mapping[str, Any],
    heat: Mapping[str, Any],
) -> dict[str, Any]:
    audit_verdict = str(row.get("audit_verdict") or "unknown")
    confidence = safe_float(row.get("confidence"), 0.0)
    layer = diagnose_layer(row, gap, weather, heat)
    lesson_type = lesson_type_for(audit_verdict, layer)
    priority = priority_for(audit_verdict, layer, confidence)
    icao = str(row.get("icao") or "").upper()
    local_date = str(row.get("local_date") or "")
    primary = row.get("primary_bucket")
    truth = row.get("truth_bucket")
    lesson_id = "|".join([icao, local_date, audit_verdict, str(primary), str(truth), lesson_type])
    return {
        "lesson_id": lesson_id,
        "priority": priority,
        "icao": icao,
        "city": row.get("city"),
        "local_date": local_date,
        "audit_verdict": audit_verdict,
        "lesson_type": lesson_type,
        "diagnosis_layer": layer,
        "primary_bucket": primary,
        "runner_up_buckets": row.get("runner_up_buckets") or [],
        "truth_bucket": truth,
        "bucket_error": row.get("bucket_error"),
        "confidence": row.get("confidence"),
        "brain_verdict": row.get("brain_verdict"),
        "heating_path": row.get("heating_path") or heat.get("heating_path"),
        "current_temp_c": heat.get("current_temp_c") or weather.get("current_temp_c"),
        "day_max_c": heat.get("day_max_c"),
        "hours_to_peak": heat.get("hours_to_peak") or weather.get("hours_to_peak"),
        "warm_rate_60m_c_h": heat.get("warm_rate_60m_c_h") or weather.get("warm_rate_60m_c_h"),
        "required_rate_to_next_bucket": heat.get("required_rate_to_next_bucket"),
        "temperature_phase": heat.get("temperature_phase"),
        "source_trust": row.get("source_trust"),
        "bucket_risk": row.get("bucket_risk"),
        "weather_trust_verdict": weather.get("weather_trust_verdict"),
        "weather_impact": weather.get("weather_impact"),
        "gap_board_priority": gap.get("priority"),
        "gap_board_gaps": gap.get("brain_gaps") or [],
        "pattern_key": pattern_key(row, weather, heat),
        "brain_rule": brain_rule_for(row, layer, lesson_type),
        "repair_action": repair_action_for(layer, lesson_type),
        "why_this_bucket": row.get("why_this_bucket"),
        "what_would_change_my_mind": row.get("what_would_change_my_mind") or [],
        "core_law": "temperature=heating_path=time_of_day",
        "model_quality_only": True,
        "market_inputs_used": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
    }


def group_lessons(lesson_rows: Sequence[Mapping[str, Any]], field: str) -> list[dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in lesson_rows:
        grouped[str(row.get(field) or "unknown")].append(row)
    out: list[dict[str, Any]] = []
    for key, values in grouped.items():
        by_priority = Counter(str(row.get("priority")) for row in values)
        by_type = Counter(str(row.get("lesson_type")) for row in values)
        out.append(
            {
                field: key,
                "rows": len(values),
                "by_priority": dict(by_priority),
                "by_lesson_type": dict(by_type),
                "top_rule": values[0].get("brain_rule"),
                "top_repair": values[0].get("repair_action"),
            }
        )
    return sorted(out, key=lambda item: (-int(item["rows"]), str(item.get(field))))


def active_repairs(lesson_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str, str]] = set()
    out: list[dict[str, Any]] = []
    for row in lesson_rows:
        if row.get("priority") not in {"P0", "P1"}:
            continue
        key = (
            str(row.get("icao") or ""),
            str(row.get("local_date") or ""),
            str(row.get("lesson_type") or ""),
            str(row.get("repair_action") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "priority": row.get("priority"),
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "lesson_type": row.get("lesson_type"),
                "diagnosis_layer": row.get("diagnosis_layer"),
                "repair_action": row.get("repair_action"),
            }
        )
    return out


def build_payload(
    *,
    truth_audit_json: Path = TRUTH_AUDIT_JSON,
    gap_repair_json: Path = GAP_REPAIR_JSON,
    weather_impact_json: Path = WEATHER_IMPACT_JSON,
    heating_path_json: Path = HEATING_PATH_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    truth_payload = read_json(truth_audit_json)
    gap_by_key = by_icao_date(read_json(gap_repair_json))
    weather_by_key = by_icao_date(read_json(weather_impact_json))
    heat_by_key = by_icao_date(read_json(heating_path_json))
    weather_latest = latest_by_icao(read_json(weather_impact_json))
    heat_latest = latest_by_icao(read_json(heating_path_json))

    out_rows: list[dict[str, Any]] = []
    for truth_row in rows(truth_payload):
        icao = str(truth_row.get("icao") or "").upper()
        local_date = str(truth_row.get("local_date") or "")
        if not icao or not local_date:
            continue
        key = (icao, local_date)
        gap = gap_by_key.get(key, {})
        weather = weather_by_key.get(key, weather_latest.get(icao, {}))
        heat = heat_by_key.get(key, heat_latest.get(icao, {}))
        out_rows.append(lesson_row(truth_row, gap, weather, heat))

    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    out_rows.sort(
        key=lambda row: (
            priority_order.get(str(row.get("priority")), 9),
            str(row.get("diagnosis_layer")),
            str(row.get("icao")),
            str(row.get("local_date")),
        )
    )
    claimed = [row for row in out_rows if row.get("audit_verdict") in CLAIM_VERDICTS]
    misses = [row for row in out_rows if row.get("audit_verdict") in MISS_VERDICTS]
    by_priority = Counter(str(row.get("priority")) for row in out_rows)
    by_type = Counter(str(row.get("lesson_type")) for row in out_rows)
    by_layer = Counter(str(row.get("diagnosis_layer")) for row in out_rows)
    repairs = active_repairs(out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_lesson_engine",
        "read_only": True,
        "model_quality_only": True,
        "market_inputs_used": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
        "core_law": "temperature=heating_path=time_of_day",
        "summary": {
            "rows": len(out_rows),
            "claimed_rows": len(claimed),
            "miss_rows": len(misses),
            "by_priority": dict(by_priority),
            "by_lesson_type": dict(by_type),
            "by_diagnosis_layer": dict(by_layer),
            "active_repairs": repairs[:20],
            "active_repair_icaos": sorted({str(row.get("icao")) for row in repairs}),
        },
        "by_icao": group_lessons(out_rows, "icao"),
        "by_pattern": group_lessons(out_rows, "pattern_key"),
        "rows": out_rows,
        "source_paths": {
            "truth_audit_json": str(truth_audit_json),
            "gap_repair_json": str(gap_repair_json),
            "weather_impact_json": str(weather_impact_json),
            "heating_path_json": str(heating_path_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Lesson Engine",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **weather/core lessons only**. No prices, strategy boards, PnL, execution state, or orders.",
        "",
        f"Core law: **{payload.get('core_law')}**",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Claimed rows: **{summary.get('claimed_rows')}**",
        f"- Miss rows: **{summary.get('miss_rows')}**",
        f"- By priority: `{summary.get('by_priority')}`",
        f"- By lesson type: `{summary.get('by_lesson_type')}`",
        f"- By diagnosis layer: `{summary.get('by_diagnosis_layer')}`",
        "",
        "| Priority | ICAO | Date | Verdict | Primary | Truth | Layer | Lesson | Repair |",
        "|---|---:|---:|---|---:|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {priority} | `{icao}` | {date} | {verdict} | {primary} | {truth} | {layer} | {lesson} | {repair} |".format(
                priority=row.get("priority"),
                icao=row.get("icao"),
                date=row.get("local_date"),
                verdict=row.get("audit_verdict"),
                primary=row.get("primary_bucket"),
                truth=row.get("truth_bucket"),
                layer=row.get("diagnosis_layer"),
                lesson=row.get("lesson_type"),
                repair=row.get("repair_action"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "lesson_id",
    "priority",
    "icao",
    "city",
    "local_date",
    "audit_verdict",
    "lesson_type",
    "diagnosis_layer",
    "primary_bucket",
    "runner_up_buckets",
    "truth_bucket",
    "bucket_error",
    "confidence",
    "brain_verdict",
    "heating_path",
    "current_temp_c",
    "day_max_c",
    "hours_to_peak",
    "warm_rate_60m_c_h",
    "required_rate_to_next_bucket",
    "temperature_phase",
    "source_trust",
    "bucket_risk",
    "weather_trust_verdict",
    "weather_impact",
    "gap_board_priority",
    "gap_board_gaps",
    "pattern_key",
    "brain_rule",
    "repair_action",
    "why_this_bucket",
    "what_would_change_my_mind",
    "core_law",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            flat = dict(row)
            flat["runner_up_buckets"] = json.dumps(row.get("runner_up_buckets") or [], ensure_ascii=False)
            flat["gap_board_gaps"] = ";".join(str(item) for item in row.get("gap_board_gaps") or [])
            flat["what_would_change_my_mind"] = ";".join(str(item) for item in row.get("what_would_change_my_mind") or [])
            writer.writerow(flat)


def run_weather_brain_lesson_engine() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_lesson_engine()
    summary = payload["summary"]
    print(
        "weather_brain_lesson_engine "
        f"rows={summary['rows']} priorities={summary['by_priority']} "
        f"layers={summary['by_diagnosis_layer']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
