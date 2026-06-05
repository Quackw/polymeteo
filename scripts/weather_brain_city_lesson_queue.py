#!/usr/bin/env python3
"""City-specific lesson queue for the weather brain.

This board is model-quality only. It turns recurring city bucket gaps into
explicit lessons for the core brain. It may use market movement as hindsight
evidence that a bucket mattered, but never as the decision source for the brain:

temperature = heating path = time of day.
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
DECISION_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
GAP_REPAIR_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
LADDER_JSON = ANALYSIS_DIR / "bucket_ladder_health_board.json"
WEATHER_IMPACT_JSON = ANALYSIS_DIR / "weather_variable_impact_board.json"
HEATING_PATH_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
RULEBOOK_JSON = ANALYSIS_DIR / "weather_brain_rulebook.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_city_lesson_queue.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_city_lesson_queue.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_city_lesson_queue.csv"

CORE_LAW = "temperature=heating_path=time_of_day"


CITY_LESSON_PROFILES: dict[str, dict[str, Any]] = {
    "ZUUU": {
        "city": "Chengdu / Shuangliu",
        "priority": "P1",
        "lesson_lane": "time_heating_early_detection",
        "focus_bucket": 32,
        "historical_gap_buckets_by_date": {
            "2026-05-30": [30, 31, 32],
            "2026-06-01": [32],
        },
        "observed_pattern": "32C became the useful bucket, but the brain was late or missing because surface/source vision was not clean.",
        "repair_rule": (
            "For Chengdu, when the physical heating path can still migrate toward 32C, keep 32C as an early "
            "primary/runner-up hypothesis before peak lock instead of waiting for the final after-fact state."
        ),
        "next_repair": "add_city_time_heating_lesson_for_32c",
    },
    "OEJN": {
        "city": "Jeddah",
        "priority": "P1",
        "lesson_lane": "runner_up_heating_rule",
        "focus_bucket": 37,
        "runner_up_focus_buckets": [38],
        "historical_gap_buckets_by_date": {
            "2026-05-30": [34, 35, 36],
            "2026-06-01": [34],
            "2026-06-02": [33, 35],
            "2026-06-03": [34, 36],
        },
        "observed_pattern": "Jeddah needs a 37C primary vs 38C runner-up rule under dry-air heating.",
        "repair_rule": (
            "For Jeddah, dry-air heating keeps the upper neighbor alive. Treat 37C and 38C as a joint "
            "hypothesis until time-of-day heating proves peak lock or required rate makes 38C implausible."
        ),
        "next_repair": "add_dry_air_runner_up_heating_rule",
    },
    "WMKK": {
        "city": "Kuala Lumpur",
        "priority": "P1",
        "lesson_lane": "tropical_humidity_heating_rule",
        "focus_bucket": 34,
        "historical_gap_buckets_by_date": {
            "2026-05-30": [33, 34],
            "2026-06-01": [33, 36],
            "2026-06-02": [34],
        },
        "observed_pattern": "Humid tropical regime repeatedly leaves 34C relevant; humidity alone should not push the head away from the central bucket.",
        "repair_rule": (
            "For Kuala Lumpur, humidity suppression must be balanced against baseline temperature, calm wind, "
            "cloud breaks, and remaining heating time. Do not demote 34C only because humidity is high."
        ),
        "next_repair": "add_tropical_humidity_bucket_rule",
    },
    "NZWN": {
        "city": "Wellington",
        "priority": "P2",
        "lesson_lane": "historical_market_gap_pattern",
        "focus_bucket": 16,
        "historical_gap_buckets_by_date": {
            "2026-05-30": [15, 16],
            "2026-06-02": [18],
            "2026-06-03": [16],
        },
        "observed_pattern": "Wellington has repeating neighbor bucket gaps around 15/16/18C.",
        "repair_rule": (
            "For Wellington, keep a historical memory of 15/16/18C neighbor gaps and require earlier local-window "
            "checks before the day becomes peak_locked context only."
        ),
        "next_repair": "add_wellington_historical_neighbor_memory",
    },
    "KLGA": {
        "city": "NYC / LaGuardia",
        "priority": "P2",
        "lesson_lane": "us_timing_history_pattern",
        "focus_bucket": 80,
        "historical_gap_buckets_by_date": {
            "2026-05-29": [76, 78],
            "2026-05-30": [68, 70],
            "2026-06-01": [70, 72],
            "2026-06-02": [74, 76],
            "2026-06-03": [80, 82],
        },
        "observed_pattern": "LaGuardia has repeating US local-timing bucket gaps across 68-82F.",
        "repair_rule": (
            "For LaGuardia, seed the daily brain with US local heating windows and recent bucket-gap history; "
            "do not wait for the global cycle to discover the bucket after the move."
        ),
        "next_repair": "add_us_local_timing_bucket_memory",
    },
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
        if icao:
            out[icao] = row
    return out


def rulebook_rule_ids(payload: Mapping[str, Any]) -> set[str]:
    return {str(row.get("rule_id") or "") for row in rows(payload) if row.get("rule_id")}


def listify(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def runner_bucket_values(value: Any) -> list[int]:
    out: list[int] = []
    for item in listify(value):
        if isinstance(item, Mapping):
            raw = item.get("bucket")
        else:
            raw = item
        try:
            out.append(int(round(float(str(raw).replace(",", ".")))))
        except (TypeError, ValueError):
            continue
    return out


def unique_ints(values: Sequence[Any]) -> list[int]:
    out: list[int] = []
    seen: set[int] = set()
    for value in values:
        try:
            parsed = int(round(float(str(value).replace(",", "."))))
        except (TypeError, ValueError):
            continue
        if parsed not in seen:
            seen.add(parsed)
            out.append(parsed)
    return out


def flatten_gap_buckets(profile: Mapping[str, Any], ladder: Mapping[str, Any], gap: Mapping[str, Any]) -> list[int]:
    buckets: list[Any] = []
    for date_buckets in (profile.get("historical_gap_buckets_by_date") or {}).values():
        buckets.extend(listify(date_buckets))
    buckets.extend(listify(ladder.get("market_gap_buckets")))
    buckets.extend(listify(gap.get("market_gap_buckets")))
    return unique_ints(buckets)


def derive_issue(profile: Mapping[str, Any], decision: Mapping[str, Any], ladder: Mapping[str, Any], gap: Mapping[str, Any]) -> str:
    lane = str(profile.get("lesson_lane") or "")
    brain_verdict = str(decision.get("brain_verdict") or gap.get("brain_verdict") or "")
    ladder_action = str(ladder.get("action") or "")
    gap_list = {str(item) for item in listify(gap.get("brain_gaps"))}

    if lane == "time_heating_early_detection":
        if brain_verdict in {"brain_missing_bucket", "brain_late_context"}:
            return "head_saw_bucket_too_late_or_not_at_all"
        return "head_needs_earlier_time_heating_watch"
    if lane == "runner_up_heating_rule":
        if "source_blocks_brain" in gap_list or "source" in ladder_action:
            return "source_trust_blocks_runner_up_learning"
        return "primary_runner_up_not_separated_by_heating_time"
    if lane == "tropical_humidity_heating_rule":
        if ladder.get("surface_status") == "surface_missing":
            return "tropical_bucket_surface_missing"
        return "humidity_rule_not_explained_in_bucket_choice"
    if lane == "us_timing_history_pattern":
        return "us_local_heating_window_memory_needed"
    return "historical_neighbor_bucket_memory_needed"


def lesson_row(
    icao: str,
    profile: Mapping[str, Any],
    decision: Mapping[str, Any],
    ladder: Mapping[str, Any],
    weather: Mapping[str, Any],
    heat: Mapping[str, Any],
    gap: Mapping[str, Any],
    integrated_rule_ids: set[str] | None = None,
) -> dict[str, Any]:
    city = decision.get("city") or ladder.get("city") or gap.get("city") or profile.get("city")
    local_date = (
        decision.get("local_date")
        or ladder.get("local_date")
        or gap.get("local_date")
        or weather.get("local_date")
        or heat.get("local_date")
    )
    runner_buckets = runner_bucket_values(decision.get("runner_up_buckets") or gap.get("runner_up_buckets"))
    if profile.get("runner_up_focus_buckets"):
        runner_buckets = unique_ints([*runner_buckets, *listify(profile.get("runner_up_focus_buckets"))])
    focus_bucket = profile.get("focus_bucket")
    primary_bucket = decision.get("primary_bucket") or gap.get("primary_bucket") or focus_bucket
    gap_buckets = flatten_gap_buckets(profile, ladder, gap)
    evidence_buckets = unique_ints([focus_bucket, *runner_buckets, *gap_buckets])
    issue = derive_issue(profile, decision, ladder, gap)
    lesson_id = f"{icao}|{profile.get('lesson_lane')}|{focus_bucket}"
    expected_rule_id = f"city_{icao.lower()}_{profile.get('lesson_lane')}"
    rulebook_integrated = expected_rule_id in (integrated_rule_ids or set())
    priority = "P2" if rulebook_integrated else profile.get("priority")

    return {
        "lesson_id": lesson_id,
        "priority": priority,
        "icao": icao,
        "city": city,
        "local_date": local_date,
        "lesson_lane": profile.get("lesson_lane"),
        "active_repair_learning": priority == "P1",
        "historical_lesson_queue": priority == "P2" and not rulebook_integrated,
        "rulebook_integrated": rulebook_integrated,
        "expected_rule_id": expected_rule_id,
        "primary_bucket": primary_bucket,
        "focus_bucket": focus_bucket,
        "runner_up_buckets": runner_buckets,
        "historical_gap_buckets": gap_buckets,
        "historical_gap_buckets_by_date": profile.get("historical_gap_buckets_by_date") or {},
        "evidence_buckets": evidence_buckets,
        "brain_verdict": decision.get("brain_verdict") or gap.get("brain_verdict"),
        "confidence": decision.get("confidence") or gap.get("confidence"),
        "bucket_risk": decision.get("bucket_risk") or gap.get("bucket_risk"),
        "source_trust": decision.get("source_trust") or gap.get("source_trust"),
        "heating_path": decision.get("heating_path") or heat.get("heating_path") or ladder.get("heating_path"),
        "temperature_phase": heat.get("temperature_phase"),
        "current_temp_c": heat.get("current_temp_c") or weather.get("current_temp_c"),
        "day_max_c": heat.get("day_max_c"),
        "hours_to_peak": heat.get("hours_to_peak") or weather.get("hours_to_peak"),
        "weather_impact": weather.get("weather_impact"),
        "weather_trust_verdict": weather.get("weather_trust_verdict"),
        "early_signal_verdict": heat.get("early_signal_verdict") or weather.get("early_signal_verdict"),
        "ladder_action": ladder.get("action"),
        "surface_status": ladder.get("surface_status") or gap.get("surface_status"),
        "quote_status": ladder.get("quote_status") or gap.get("quote_status"),
        "evidence_status": ladder.get("evidence_status"),
        "source_status": ladder.get("source_status"),
        "brain_issue": issue,
        "observed_pattern": profile.get("observed_pattern"),
        "repair_rule": profile.get("repair_rule"),
        "next_repair": profile.get("next_repair"),
        "core_law": CORE_LAW,
        "model_quality_only": True,
        "market_evidence_used_for_lesson": True,
        "market_inputs_used_for_core_decision": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
    }


def build_payload(
    *,
    decision_json: Path = DECISION_JSON,
    gap_repair_json: Path = GAP_REPAIR_JSON,
    ladder_json: Path = LADDER_JSON,
    weather_impact_json: Path = WEATHER_IMPACT_JSON,
    heating_path_json: Path = HEATING_PATH_JSON,
    rulebook_json: Path = RULEBOOK_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    decisions = latest_by_icao(read_json(decision_json))
    gaps = latest_by_icao(read_json(gap_repair_json))
    ladders = latest_by_icao(read_json(ladder_json))
    weather = latest_by_icao(read_json(weather_impact_json))
    heat = latest_by_icao(read_json(heating_path_json))
    integrated_rules = rulebook_rule_ids(read_json(rulebook_json))

    out_rows: list[dict[str, Any]] = []
    for icao, profile in CITY_LESSON_PROFILES.items():
        out_rows.append(
            lesson_row(
                icao,
                profile,
                decisions.get(icao, {}),
                ladders.get(icao, {}),
                weather.get(icao, {}),
                heat.get(icao, {}),
                gaps.get(icao, {}),
                integrated_rules,
            )
        )

    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    out_rows.sort(key=lambda row: (priority_order.get(str(row.get("priority")), 9), str(row.get("icao"))))
    by_priority = Counter(str(row.get("priority")) for row in out_rows)
    by_lane = Counter(str(row.get("lesson_lane")) for row in out_rows)

    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_city_lesson_queue",
        "read_only": True,
        "model_quality_only": True,
        "market_evidence_used_for_lesson": True,
        "market_inputs_used_for_core_decision": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "core_law": CORE_LAW,
        "summary": {
            "rows": len(out_rows),
            "active_repair_learning": [row["icao"] for row in out_rows if row.get("active_repair_learning")],
            "historical_lesson_queue": [row["icao"] for row in out_rows if row.get("historical_lesson_queue")],
            "rulebook_integrated": [row["icao"] for row in out_rows if row.get("rulebook_integrated")],
            "by_priority": dict(by_priority),
            "by_lesson_lane": dict(by_lane),
            "next_repairs": [
                {"icao": row.get("icao"), "next_repair": row.get("next_repair"), "priority": row.get("priority")}
                for row in out_rows
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "decision_json": str(decision_json),
            "gap_repair_json": str(gap_repair_json),
            "ladder_json": str(ladder_json),
            "weather_impact_json": str(weather_impact_json),
            "heating_path_json": str(heating_path_json),
            "rulebook_json": str(rulebook_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain City Lesson Queue",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **weather brain quality only**. Market moves are hindsight evidence for lessons, not core decisions.",
        "",
        f"Core law: **{payload.get('core_law')}**",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Active repair-learning: `{summary.get('active_repair_learning')}`",
        f"- Historical lesson queue: `{summary.get('historical_lesson_queue')}`",
        f"- By lane: `{summary.get('by_lesson_lane')}`",
        "",
        "| Priority | ICAO | Lane | Focus | Runner-up | Issue | Next repair |",
        "|---|---:|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {priority} | `{icao}` | {lane} | {focus} | {runner} | {issue} | {repair} |".format(
                priority=row.get("priority"),
                icao=row.get("icao"),
                lane=row.get("lesson_lane"),
                focus=row.get("focus_bucket"),
                runner=", ".join(str(item) for item in row.get("runner_up_buckets") or []),
                issue=row.get("brain_issue"),
                repair=row.get("next_repair"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "lesson_id",
    "priority",
    "icao",
    "city",
    "local_date",
    "lesson_lane",
    "active_repair_learning",
    "historical_lesson_queue",
    "primary_bucket",
    "focus_bucket",
    "runner_up_buckets",
    "historical_gap_buckets",
    "brain_verdict",
    "confidence",
    "bucket_risk",
    "source_trust",
    "heating_path",
    "temperature_phase",
    "current_temp_c",
    "day_max_c",
    "hours_to_peak",
    "weather_impact",
    "weather_trust_verdict",
    "early_signal_verdict",
    "ladder_action",
    "surface_status",
    "quote_status",
    "evidence_status",
    "source_status",
    "brain_issue",
    "observed_pattern",
    "repair_rule",
    "next_repair",
    "core_law",
    "market_evidence_used_for_lesson",
    "market_inputs_used_for_core_decision",
    "orders_sent",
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
            flat["runner_up_buckets"] = ";".join(str(item) for item in row.get("runner_up_buckets") or [])
            flat["historical_gap_buckets"] = ";".join(str(item) for item in row.get("historical_gap_buckets") or [])
            writer.writerow(flat)


def run_weather_brain_city_lesson_queue() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_city_lesson_queue()
    summary = payload["summary"]
    print(
        "weather_brain_city_lesson_queue "
        f"rows={summary['rows']} active={summary['active_repair_learning']} "
        f"historical={summary['historical_lesson_queue']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
