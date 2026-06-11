"""Read-only source-gate runtime/report helpers for signal_alerter.

These helpers assemble source-gate diagnostic summaries from already loaded
day-state payloads. They do not send Telegram messages, write runtime state, or
change alert publication logic.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, Mapping, Optional, Sequence

from scripts.signal_alerter_source_gate_diagnostics import (
    source_block_breakdown,
    source_gate_counts,
    source_gate_diagnostic_row,
    station_missing_source_gate_row,
)


def build_source_block_breakdown(
    source_blocks: Iterable[Mapping[str, Any]],
    *,
    safe_float: Callable[[Any], Optional[float]],
) -> Dict[str, int]:
    return source_block_breakdown(source_blocks, safe_float=safe_float)


def build_source_gate_report(
    day_state: Mapping[str, Any],
    *,
    icaos: Optional[Sequence[str]],
    default_icaos: Sequence[str],
    noaa_timeout_sec: float,
    fetch_noaa_temp: Callable[..., Mapping[str, Any]],
    safe_float: Callable[[Any], Optional[float]],
    source_qc: Callable[[Mapping[str, Any]], Mapping[str, Any]],
    wu_temp_candidate: Callable[[Mapping[str, Any]], tuple[Optional[float], str]],
    city_label: Callable[[str], str],
    source_disagreement_threshold_c: float,
) -> Dict[str, Any]:
    resolved_icaos = list(
        icaos
        or sorted(k for k in day_state if isinstance(day_state.get(k), Mapping))
        or list(default_icaos)
    )
    rows = []
    for icao in resolved_icaos:
        station_payload = day_state.get(icao)
        if isinstance(station_payload, Mapping):
            rows.append(
                source_gate_diagnostic_row(
                    icao,
                    station_payload,
                    fetch_noaa_temp=fetch_noaa_temp,
                    noaa_timeout_sec=noaa_timeout_sec,
                    safe_float=safe_float,
                    source_qc=source_qc,
                    wu_temp_candidate=wu_temp_candidate,
                    city_label=city_label,
                    source_disagreement_threshold_c=source_disagreement_threshold_c,
                )
            )
        else:
            rows.append(station_missing_source_gate_row(icao, city_label))

    return {
        "checked": len(rows),
        "counts": source_gate_counts(rows),
        "rows": rows,
    }
