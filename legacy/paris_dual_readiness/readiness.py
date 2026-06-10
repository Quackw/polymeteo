"""Readiness matrix helpers for Paris dual-readiness reports."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Sequence

from legacy.paris_dual_readiness.io_format import load_csv_rows


def build_readiness_matrix(
    *,
    quality: Dict[str, Any],
    tmax_daily: Sequence[Dict[str, Any]],
    tmax_settlement: Sequence[Dict[str, Any]],
    tmax_model: Sequence[Dict[str, Any]],
    tmin_rows: Sequence[Dict[str, Any]],
    tmin_model: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    tmax_closed = [row for row in tmax_settlement if row.get("status") == "closed_resolved_bucket"]
    tmax_lfpb_matches = [row for row in tmax_closed if row.get("match_lfpb") == "yes"]
    tmax_lfpg_matches = [row for row in tmax_closed if row.get("match_lfpg") == "yes"]
    tmax_source_matches = [row for row in tmax_closed if row.get("match_settlement_source") == "yes"]
    tmax_sources = sorted(
        {str(row.get("settlement_station_from_notes") or "") for row in tmax_settlement if row.get("settlement_station_from_notes")}
    )
    tmin_verified = settlement_verified_count(Path("reports/analysis/paris_tmin_settlement_verification.csv"))
    return [
        {
            "market": "Paris Tmin",
            "station": "LFPB",
            "archive_status": "READY",
            "archive_rows": len(tmin_rows),
            "settlement_status": "TRADING-PILOT",
            "settlement_evidence": f"{tmin_verified}/10 closed matches",
            "model_status": "PARTIAL" if tmin_model else "PENDING",
            "market_bias_status": "LOW_SAMPLE",
            "readiness": "TRADING-PILOT",
            "blocker": "Need 7-10 closed settlement matches and at least 10 closed odds events.",
        },
        {
            "market": "Paris Tmax",
            "station": "source-switched: LFPG then LFPB",
            "archive_status": "READY" if len(tmax_daily) > 1000 and float(quality.get("hourly_coverage_rate") or 0) > 0.95 else "PARTIAL",
            "archive_rows": len(tmax_daily),
            "settlement_status": "SOURCE_SWITCH_DETECTED_CONFIRMED_BY_NOTES" if tmax_sources else "PENDING_RESOLUTION_NOTE_AUDIT",
            "settlement_evidence": f"source-aligned {len(tmax_source_matches)}/{len(tmax_closed)}; LFPG {len(tmax_lfpg_matches)}/{len(tmax_closed)}; LFPB {len(tmax_lfpb_matches)}/{len(tmax_closed)}",
            "model_status": "PARTIAL" if tmax_model else "PENDING",
            "market_bias_status": "NOT_BUILT",
            "readiness": "SHADOW",
            "blocker": "Handle station-switch contract explicitly and collect CLOB odds history.",
        },
    ]


def settlement_verified_count(path: Path) -> int:
    return sum(1 for row in load_csv_rows(path) if row.get("match") == "yes" and str(row.get("status", "")).startswith("closed"))
