#!/usr/bin/env python3
"""Output helpers for the weather-brain lesson engine.

This module only renders and writes lesson/rulebook artifacts. It does not
create lessons, rules, or model-repair priorities.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Mapping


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
    "market_gap_buckets",
    "pattern_key",
    "brain_rule",
    "repair_action",
    "timing_class",
    "late_detection_reason",
    "expected_early_signal",
    "timing_repair_action",
    "timing_learning_candidate",
    "why_this_bucket",
    "what_would_change_my_mind",
    "core_law",
]

RULEBOOK_FIELDS = [
    "rule_id",
    "priority",
    "rule_type",
    "rule",
    "trigger",
    "required_inputs",
    "core_action",
    "what_would_change_my_mind",
    "affected_icaos",
    "lesson_count",
    "example_lesson_ids",
    "core_law",
]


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


def render_rulebook_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Rulebook",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **core model rules only**. No prices, strategy boards, PnL, execution state, or orders.",
        "",
        f"Core law: **{payload.get('core_law')}**",
        "",
        f"- Rules: **{summary.get('rules')}**",
        f"- By type: `{summary.get('by_rule_type')}`",
        f"- Affected ICAOs: `{summary.get('affected_icaos')}`",
        "",
        "| Priority | Rule | Type | Affected | Core action |",
        "|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {priority} | `{rule_id}` | {rule_type} | {affected} | {action} |".format(
                priority=row.get("priority"),
                rule_id=row.get("rule_id"),
                rule_type=row.get("rule_type"),
                affected=", ".join(str(item) for item in row.get("affected_icaos") or []),
                action=row.get("core_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_outputs(payload: Mapping[str, Any], *, output_json: Path, output_md: Path, output_csv: Path) -> None:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            flat = dict(row)
            flat["runner_up_buckets"] = json.dumps(row.get("runner_up_buckets") or [], ensure_ascii=False)
            flat["gap_board_gaps"] = ";".join(str(item) for item in row.get("gap_board_gaps") or [])
            flat["market_gap_buckets"] = ";".join(str(item) for item in row.get("market_gap_buckets") or [])
            flat["what_would_change_my_mind"] = ";".join(str(item) for item in row.get("what_would_change_my_mind") or [])
            writer.writerow(flat)


def write_rulebook_outputs(
    payload: Mapping[str, Any],
    *,
    output_json: Path,
    output_md: Path,
    output_csv: Path,
) -> None:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_rulebook_markdown(payload), encoding="utf-8")
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=RULEBOOK_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            flat = dict(row)
            flat["required_inputs"] = ";".join(str(item) for item in row.get("required_inputs") or [])
            flat["affected_icaos"] = ";".join(str(item) for item in row.get("affected_icaos") or [])
            flat["example_lesson_ids"] = ";".join(str(item) for item in row.get("example_lesson_ids") or [])
            writer.writerow(flat)
