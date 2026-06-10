"""Policy artifact and settlement context helpers for source drilldown.

Pure helpers only: no file IO, no source policy changes, no Telegram/live/risk
side effects.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Mapping


def _listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    text = str(value or "").strip()
    if not text:
        return []
    return [part.strip() for part in text.replace(";", "|").split("|") if part.strip()]


def _rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def policy_artifact_detail(
    *,
    icao: str,
    positioning_icaos: set[str],
    city_status_icaos: set[str],
    readiness_rows: list[Mapping[str, Any]],
    maturity_icaos: set[str],
) -> dict[str, Any]:
    gaps: list[str] = []
    if icao not in positioning_icaos:
        gaps.append("current_positioning_matrix")
    if icao not in city_status_icaos:
        gaps.append("city_status_matrix")
    if not readiness_rows:
        gaps.append("confidence_activation_readiness")
    if icao not in maturity_icaos:
        gaps.append("city_promotion_or_maturity")
    return {
        "policy_artifact_state": "policy_artifacts_complete" if not gaps else "policy_artifact_gap",
        "policy_artifact_gaps": gaps,
    }


def settlement_status_for_icao(settlement_payload: Mapping[str, Any], icao: str) -> tuple[str, list[str]]:
    normalized_icao = str(icao or "").upper()
    relevant = [row for row in _rows(settlement_payload) if str(row.get("icao") or "").upper() == normalized_icao]
    if not relevant:
        return "missing_settlement_audit", []
    statuses = Counter(str(row.get("source_match_status") or "unknown") for row in relevant)
    issues = sorted({issue for row in relevant for issue in _listify(row.get("issues"))})
    if statuses.get("mismatch"):
        return "settlement_mismatch", issues
    if statuses.get("event_missing"):
        return "settlement_event_missing", issues
    if statuses.get("needs_manual_review"):
        return "settlement_needs_review", issues
    if statuses.get("match") == len(relevant):
        return "settlement_match", issues
    return "settlement_mixed", issues
