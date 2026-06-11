#!/usr/bin/env python3
"""Output helpers for the weather brain decision board."""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any, Mapping


CSV_FIELDS = [
    "icao",
    "city",
    "local_date",
    "market_unit",
    "brain_verdict",
    "primary_bucket",
    "primary_bucket_role",
    "runner_up_buckets",
    "confidence",
    "heating_path",
    "source_trust",
    "source_clearance_verdict",
    "bucket_risk",
    "bucket_risk_notes",
    "why_this_bucket",
    "what_would_change_my_mind",
    "timing_watch_state",
    "timing_watch_reasons",
    "timing_watch_is_signal",
    "timing_watch_paper_lane",
    "city_profile",
    "city_profile_confidence",
    "city_profile_reasons",
    "rulebook_applied",
    "applicable_rule_ids",
    "rulebook_focus_buckets",
    "rulebook_city_lanes",
    "rulebook_reasoning_rules",
    "rulebook_adjustment_notes",
    "probability_method",
    "probability_summary",
    "bucket_roles",
    "best_probability",
    "surface_concentration",
    "surface_width",
    "surface_runner_gap",
    "surface_entropy",
    "core_confidence",
    "weather_trust_verdict",
    "temperature_core_verdict",
]


def _safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Decision Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **weather-first brain only**. No market prices, strategy boards, PnL, or execution state are used.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By verdict: `{summary.get('by_brain_verdict')}`",
        f"- By risk: `{summary.get('by_bucket_risk')}`",
        "",
        "| Verdict | ICAO | Primary | Runners | Confidence | Path | Trust | Risk | Why |",
        "|---|---:|---:|---|---:|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        runners = ", ".join(f"{item.get('bucket')}:{_safe_float(item.get('probability'), 0.0) or 0.0:.1%}" for item in row.get("runner_up_buckets") or [])
        lines.append(
            "| {verdict} | `{icao}` | {primary} | {runners} | {confidence} | {path} | {trust} | {risk} | {why} |".format(
                verdict=row.get("brain_verdict"),
                icao=row.get("icao"),
                primary=row.get("primary_bucket"),
                runners=runners,
                confidence=row.get("confidence"),
                path=row.get("heating_path"),
                trust=row.get("source_trust"),
                risk=row.get("bucket_risk"),
                why=row.get("why_this_bucket"),
            )
        )
    return "\n".join(lines) + "\n"


def write_outputs(
    payload: Mapping[str, Any],
    *,
    output_json: Path,
    output_md: Path,
    output_csv: Path,
    csv_fields: list[str] = CSV_FIELDS,
) -> None:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=csv_fields, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            flat = dict(row)
            flat["primary_bucket_role"] = json.dumps(row.get("primary_bucket_role") or {}, ensure_ascii=False)
            flat["runner_up_buckets"] = json.dumps(row.get("runner_up_buckets") or [], ensure_ascii=False)
            flat["bucket_roles"] = json.dumps(row.get("bucket_roles") or {}, ensure_ascii=False)
            flat["bucket_risk_notes"] = ";".join(str(item) for item in row.get("bucket_risk_notes") or [])
            flat["what_would_change_my_mind"] = ";".join(str(item) for item in row.get("what_would_change_my_mind") or [])
            flat["timing_watch_reasons"] = ";".join(str(item) for item in row.get("timing_watch_reasons") or [])
            flat["city_profile"] = json.dumps(row.get("city_profile") or {}, ensure_ascii=False)
            flat["city_profile_reasons"] = ";".join(str(item) for item in row.get("city_profile_reasons") or [])
            flat["applicable_rule_ids"] = ";".join(str(item) for item in row.get("applicable_rule_ids") or [])
            flat["rulebook_focus_buckets"] = ";".join(str(item) for item in row.get("rulebook_focus_buckets") or [])
            flat["rulebook_city_lanes"] = ";".join(str(item) for item in row.get("rulebook_city_lanes") or [])
            flat["rulebook_reasoning_rules"] = ";".join(str(item) for item in row.get("rulebook_reasoning_rules") or [])
            flat["rulebook_adjustment_notes"] = ";".join(str(item) for item in row.get("rulebook_adjustment_notes") or [])
            writer.writerow(flat)
