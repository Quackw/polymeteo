#!/usr/bin/env python3
"""Output helpers for weather-brain calibration/source scoring.

This module only renders Markdown/CSV/JSON artifacts. It does not compute
source scores, calibration quality, or candidate safety rules.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Mapping, Sequence


SOURCE_FIELDS = [
    "icao",
    "city",
    "source_name",
    "effective_grade",
    "source_conflict_class",
    "freshest_age_min",
    "reliability_score",
    "operational_status",
    "bootstrap_only",
    "issues",
    "source_flags",
]

CITY_FIELDS = [
    "icao",
    "city",
    "primary_source",
    "current_trust_level",
    "source_operational_status",
    "source_reliability_score",
    "calibration_quality",
    "calibration_rows",
    "mae",
    "bias",
    "usable_hit_rate",
    "telegram_candidate_risk",
    "telegram_risk_reasons",
    "main_issue",
    "confidence_policy",
    "candidate_safety_rule",
]


def render_markdown(payload: Mapping[str, Any]) -> str:
    ex = payload.get("executive_summary") if isinstance(payload.get("executive_summary"), Mapping) else {}
    cal = payload.get("forecast_calibration_report") if isinstance(payload.get("forecast_calibration_report"), Mapping) else {}
    overall = cal.get("overall") if isinstance(cal.get("overall"), Mapping) else {}
    rules = payload.get("rules") if isinstance(payload.get("rules"), Mapping) else {}
    lines = [
        "# Weather Brain Calibration + Source Scoring Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only: no core forecast changes, no trading logic changes, no Telegram sends, no live flags, no risk-limit changes.",
        "",
        "## Executive Summary",
        "",
        f"- Forecast scored rows: **{ex.get('forecast_scored_rows')}**",
        f"- Forecast calibration quality: **{ex.get('overall_calibration_quality')}**",
        f"- Source rows: **{ex.get('source_rows')}**",
        f"- Source statuses: `{ex.get('by_source_operational_status')}`",
        f"- City trust levels: `{ex.get('by_city_trust_level')}`",
        f"- Telegram risk: `{ex.get('by_telegram_candidate_risk')}`",
        f"- Missing / uncertainty: `{ex.get('missing_data_or_uncertainty')}`",
        "",
        "## Forecast Calibration Report",
        "",
        f"- MAE: **{overall.get('mae')}**",
        f"- RMSE: **{overall.get('rmse')}**",
        f"- Bias: **{overall.get('bias')}**",
        f"- Median abs error: **{overall.get('median_abs_error')}**",
        f"- Overforecast share: **{overall.get('overforecast_share')}**",
        f"- Underforecast share: **{overall.get('underforecast_share')}**",
        f"- Usable hit-rate: **{overall.get('usable_hit_rate')}**",
        "",
        "## Source Scoring Table",
        "",
        "| ICAO | Source | Score | Status | Grade | Conflict | Fresh age | Bootstrap |",
        "|---:|---|---:|---|---|---|---:|---|",
    ]
    for row in payload.get("source_scoring_table") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {icao} | {source} | {score} | {status} | {grade} | {conflict} | {age} | {boot} |".format(
                icao=row.get("icao"),
                source=row.get("source_name"),
                score=row.get("reliability_score"),
                status=row.get("operational_status"),
                grade=row.get("effective_grade"),
                conflict=row.get("source_conflict_class"),
                age=row.get("freshest_age_min"),
                boot=row.get("bootstrap_only"),
            )
        )
    lines.extend(
        [
            "",
            "## City Trust Matrix",
            "",
            "| ICAO | Trust | TG risk | Main issue | Confidence policy | Candidate safety |",
            "|---:|---|---|---|---|---|",
        ]
    )
    for row in payload.get("city_trust_matrix") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {icao} | {trust} | {risk} | {issue} | {policy} | {safety} |".format(
                icao=row.get("icao"),
                trust=row.get("current_trust_level"),
                risk=row.get("telegram_candidate_risk"),
                issue=row.get("main_issue"),
                policy=row.get("confidence_policy"),
                safety=row.get("candidate_safety_rule"),
            )
        )
    lines.extend(
        [
            "",
            "## Confidence Correction Rules",
            "",
            *[f"- {item}" for item in rules.get("confidence_correction_rules") or []],
            "",
            "## Candidate Safety Rules",
            "",
            *[f"- {item}" for item in rules.get("candidate_safety_rules") or []],
            "",
            "## Safe Rollout Plan",
            "",
        ]
    )
    for row in payload.get("safe_rollout_plan") or []:
        if isinstance(row, Mapping):
            lines.append(f"- **{row.get('phase')}**: allowed `{row.get('allowed')}`; blocked `{row.get('blocked')}`")
    return "\n".join(lines) + "\n"


def write_csv(path: Path, rows_out: Sequence[Mapping[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(fields), extrasaction="ignore")
        writer.writeheader()
        for row in rows_out:
            writer.writerow(dict(row))


def write_outputs(
    payload: Mapping[str, Any],
    *,
    output_json: Path,
    output_md: Path,
    output_csv: Path,
    output_city_csv: Path,
    output_source_csv: Path,
) -> None:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    source_rows = [row for row in payload.get("source_scoring_table") or [] if isinstance(row, Mapping)]
    city_rows = [row for row in payload.get("city_trust_matrix") or [] if isinstance(row, Mapping)]
    write_csv(output_source_csv, source_rows, SOURCE_FIELDS)
    write_csv(output_city_csv, city_rows, CITY_FIELDS)
    write_csv(output_csv, city_rows, CITY_FIELDS)
