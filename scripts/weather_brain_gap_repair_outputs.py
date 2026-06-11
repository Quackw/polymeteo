"""Output helpers for weather brain gap repair board.

Pure rendering/writing only. They do not classify model gaps, read market or
strategy inputs, publish Telegram messages, place orders, or alter live/risk
state.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Mapping, Sequence


CSV_FIELDS = [
    "priority",
    "repair_score",
    "icao",
    "city",
    "local_date",
    "brain_verdict",
    "primary_bucket",
    "runner_up_buckets",
    "runner_gap",
    "confidence",
    "core_confidence",
    "heating_path",
    "source_trust",
    "source_clearance_verdict",
    "bucket_risk",
    "surface_concentration",
    "surface_width",
    "surface_runner_gap",
    "surface_entropy",
    "truth_audit_verdict",
    "truth_bucket",
    "bucket_error",
    "ladder_action",
    "surface_status",
    "quote_status",
    "market_gap_buckets",
    "weather_trust_verdict",
    "weather_impact",
    "weather_impact_score",
    "cloud_signal",
    "moisture_signal",
    "wind_signal",
    "precip_signal",
    "brain_gaps",
    "primary_repair",
    "repair_actions",
    "why_this_bucket",
]


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Gap Repair Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **model-quality repair only**. No prices, strategy boards, PnL, execution state, or orders.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By priority: `{summary.get('by_priority')}`",
        f"- By gap: `{summary.get('by_brain_gap')}`",
        "",
        "| Priority | ICAO | Verdict | Primary | Confidence | Gaps | Repair |",
        "|---|---:|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {priority} | `{icao}` | {verdict} | {primary} | {confidence} | {gaps} | {repair} |".format(
                priority=row.get("priority"),
                icao=row.get("icao"),
                verdict=row.get("brain_verdict"),
                primary=row.get("primary_bucket"),
                confidence=row.get("confidence"),
                gaps=", ".join(str(item) for item in row.get("brain_gaps") or []),
                repair=row.get("primary_repair"),
            )
        )
    return "\n".join(lines) + "\n"


def write_outputs(
    payload: Mapping[str, Any],
    *,
    output_json: Path,
    output_md: Path,
    output_csv: Path,
    csv_fields: Sequence[str] = CSV_FIELDS,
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
            flat["runner_up_buckets"] = json.dumps(row.get("runner_up_buckets") or [], ensure_ascii=False)
            flat["market_gap_buckets"] = ";".join(str(item) for item in row.get("market_gap_buckets") or [])
            flat["brain_gaps"] = ";".join(str(item) for item in row.get("brain_gaps") or [])
            flat["repair_actions"] = ";".join(str(item) for item in row.get("repair_actions") or [])
            writer.writerow(flat)
