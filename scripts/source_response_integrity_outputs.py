"""Output helpers for source response integrity audit.

These helpers format already-built payloads as CSV/Markdown only. They do not
read source inputs, change source policy, alter weather-brain gates, or touch
Telegram/live behavior.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Mapping


SOURCE_RESPONSE_CSV_FIELDS = [
    "status",
    "icao",
    "city",
    "canonical_date",
    "source_grade",
    "fastest_obs_source",
    "fastest_obs_age_min",
    "metar_age_min",
    "qc_metar_age_min",
    "metar_age_source",
    "wu_age_min",
    "pws_age_min",
    "wu_metar_delta_c",
    "pws_metar_delta_c",
    "source_consistency_score",
    "observation_trust_score",
    "pws_support_rate",
    "pws_metar_divergence_rate",
    "nearby_support_rate",
    "source_reliability_score",
    "source_reliability_sample_size",
    "city_qc_age_min",
    "day_max_c",
    "day_state",
    "temperature_phase",
    "thermal_movement",
    "actual_bucket",
    "actual_bucket_unit",
    "actual_bucket_c",
    "scanned_strikes",
    "actual_bucket_scanned",
    "topology_status",
    "open_child_market_count",
    "preview_verdict",
    "preview_blocking_gates",
    "source_role",
    "primary_observed_source",
    "settlement_reference_source",
    "source_conflict_class",
    "effective_brain_grade",
    "brain_gate_recommendation",
    "brain_gate_confidence_cap",
    "brain_gate_reason",
    "issues",
    "next_action",
]


def write_csv(path: Path, rows: list[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SOURCE_RESPONSE_CSV_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in SOURCE_RESPONSE_CSV_FIELDS})


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    rows = payload.get("rows") or []
    lines = [
        "# Source Response Integrity Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only audit: source quality, signal age, temperature movement, market topology, and scan coverage.",
        "",
        "## Summary",
        "",
        f"- Cities: **{summary.get('cities')}**",
        f"- Status counts: `{summary.get('status_counts')}`",
        f"- Runtime age: **{summary.get('runtime_age_min')} min** (`{summary.get('runtime_cycle_status')}`)",
        f"- Legacy root day_state conflicts: **{summary.get('legacy_state_conflicts')}**",
        f"- Actual bucket not scanned: **{summary.get('actual_bucket_not_scanned')}**",
        f"- Brain gates: `{summary.get('brain_gate_counts')}`",
        f"- Conflict classes: `{summary.get('source_conflict_class_counts')}`",
        f"- Issue counts: `{summary.get('issue_counts')}`",
        "",
        "## City Rows",
        "",
        "| Status | City | Source | Obs age | QC age | Move | Max | Conflict | Gate | Preview | Issues | Next action |",
        "|---|---|---|---:|---:|---|---:|---|---|---|---|---|",
    ]

    def sort_key(row: Mapping[str, Any]) -> tuple[int, str]:
        rank = {"critical": 0, "warning": 1, "ok": 2}.get(str(row.get("status")), 3)
        return (rank, str(row.get("icao") or ""))

    source_rows = [row for row in rows if isinstance(row, Mapping)]
    for row in sorted(source_rows, key=sort_key):
        lines.append(
            f"| `{row.get('status')}` | {row.get('city')} `{row.get('icao')}` | "
            f"{row.get('source_grade') or ''}/{row.get('fastest_obs_source') or ''} | "
            f"{row.get('fastest_obs_age_min') if row.get('fastest_obs_age_min') is not None else ''} | "
            f"{row.get('city_qc_age_min') if row.get('city_qc_age_min') is not None else ''} | "
            f"{row.get('thermal_movement') or row.get('day_state') or ''} | "
            f"{row.get('day_max_c') if row.get('day_max_c') is not None else ''} | "
            f"{row.get('source_conflict_class') or ''} | "
            f"{row.get('brain_gate_recommendation') or ''} | "
            f"{row.get('preview_verdict') or ''} | "
            f"{row.get('issues') or ''} | "
            f"{row.get('next_action') or ''} |"
        )
    return "\n".join(lines).rstrip() + "\n"
