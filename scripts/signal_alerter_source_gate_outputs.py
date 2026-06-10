"""Source-gate diagnostic output helpers for signal_alerter.

These helpers only render diagnostic text. They do not read runtime state, call
NOAA/WU, send Telegram messages, or change alert decisions.
"""

from __future__ import annotations

import json
from typing import Any, Mapping


def _format_diag_value(value: Any, suffix: str = "") -> str:
    if value in (None, "", "—"):
        return "—"
    return f"{value}{suffix}"


def render_source_gate_diagnostics(report: Mapping[str, Any]) -> str:
    lines = [
        "SOURCE GATE DIAGNOSTIC",
        f"day_state={report.get('day_state')}",
        f"checked={report.get('checked')} counts={json.dumps(report.get('counts') or {}, ensure_ascii=False, sort_keys=True)}",
        "",
        "| ICAO | City | Status | Reason | WU | WU basis | WU age | NOAA | Delta | QC delta | METAR age | QC status |",
        "|---|---|---:|---|---:|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in report.get("rows") or []:
        status = "BLOCK" if row.get("blocked") else "PASS"
        lines.append(
            "| {icao} | {city} | {status} | {reason} | {wu} | {wu_basis} | {wu_age} | {noaa} | {delta} | {qc_delta} | {metar_age} | {qc_status} |".format(
                icao=row.get("icao") or "—",
                city=row.get("city") or "—",
                status=status,
                reason=row.get("reason") or "—",
                wu=_format_diag_value(row.get("wu_temp_c"), "°C"),
                wu_basis=row.get("wu_basis") or "—",
                wu_age=_format_diag_value(row.get("wu_age_min"), "m"),
                noaa=_format_diag_value(row.get("noaa_temp_c"), "°C"),
                delta=_format_diag_value(row.get("delta_c"), "°C"),
                qc_delta=_format_diag_value(row.get("qc_delta_c"), "°C"),
                metar_age=_format_diag_value(row.get("metar_age_min"), "m"),
                qc_status=row.get("qc_status") or "—",
            )
        )
    return "\n".join(lines)
