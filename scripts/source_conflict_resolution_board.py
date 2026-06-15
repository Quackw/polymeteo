#!/usr/bin/env python3
"""Normalize source-conflict rows for the weather brain.

This board is the single place that says whether a live source disagreement is
hard, advisory, or just a note, and which source role applies to the city.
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
from scripts.source_brain_policy import (  # noqa: E402
    SOURCE_CONFLICT_POLICY_JSON,
    SETTLEMENT_ADAPTER_REGISTRY_JSON,
    SOURCE_REGISTRY_JSON,
    brain_gate_recommendation,
    effective_brain_grade,
    normalized_conflict_class,
    settlement_registry_entry,
    source_registry_entry,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
SOURCE_RESPONSE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
SOURCE_RELIABILITY_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "source_conflict_resolution_board.json"
OUTPUT_MD = ANALYSIS_DIR / "source_conflict_resolution_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "source_conflict_resolution_board.csv"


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


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        if icao:
            out[icao] = row
    return out


def review_ready_override(drilldown: Mapping[str, Any] | None) -> tuple[str, str, str, int, str] | None:
    if not isinstance(drilldown, Mapping):
        return None
    if bool(drilldown.get("active_lane_exposure")):
        return None
    if str(drilldown.get("resolution_class") or "") != "source_preference_review_ready":
        return None
    root_cause = str(drilldown.get("root_cause") or "")
    if root_cause == "taf_conflict":
        return "advisory_taf_mapping_conflict", "C", "advisory_watch", 58, "source_preference_review_ready"
    if root_cause == "nowcast_conflict":
        return "advisory_nowcast_conflict", "C", "advisory_watch", 58, "source_preference_review_ready"
    return "candidate_for_advisory_downgrade", "C", "advisory_watch", 58, "source_preference_review_ready"


def drilldown_first(drilldown: Mapping[str, Any] | None, row: Mapping[str, Any], key: str) -> Any:
    if isinstance(drilldown, Mapping) and drilldown.get(key) not in (None, ""):
        return drilldown.get(key)
    return row.get(key)


def build_payload(
    *,
    source_response_json: Path = SOURCE_RESPONSE_JSON,
    source_reliability_json: Path = SOURCE_RELIABILITY_JSON,
    source_registry_json: Path = SOURCE_REGISTRY_JSON,
    source_policy_json: Path = SOURCE_CONFLICT_POLICY_JSON,
    settlement_adapter_json: Path = SETTLEMENT_ADAPTER_REGISTRY_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    out_rows: list[dict[str, Any]] = []
    source_reliability_map = by_icao(read_json(source_reliability_json))
    for row in rows(read_json(source_response_json)):
        icao = str(row.get("icao") or "").upper()
        if not icao:
            continue
        registry = source_registry_entry(icao, source_registry_json)
        settlement = settlement_registry_entry(icao, settlement_adapter_json)
        drilldown = source_reliability_map.get(icao)
        conflict_class = str(row.get("source_conflict_class") or "")
        if not conflict_class:
            conflict_class = normalized_conflict_class(row.get("issues"))
        grade = str(row.get("effective_brain_grade") or "").upper()
        if grade not in {"A", "B", "C", "D", "F"}:
            grade = effective_brain_grade(
                raw_source_grade=row.get("source_grade"),
                issues=row.get("issues"),
                policy_json=source_policy_json,
            )
        gate = str(row.get("brain_gate_recommendation") or "")
        cap = row.get("brain_gate_confidence_cap")
        reason = str(row.get("brain_gate_reason") or "")
        if not gate:
            gate, cap, reason = brain_gate_recommendation(
                effective_grade=grade,
                conflict_class=conflict_class,
                issues=row.get("issues"),
                policy_json=source_policy_json,
            )
        override = review_ready_override(drilldown)
        if override is not None:
            conflict_class, grade, gate, confidence_cap, reason = override
        else:
            confidence_cap = int(cap) if isinstance(cap, (int, float)) else None
        out_rows.append(
            {
                "icao": icao,
                "city": row.get("city") or icao,
                "source_role": registry.get("source_role"),
                "primary_observed_source": registry.get("primary_observed_source"),
                "backup_observed_sources": registry.get("backup_observed_sources") or [],
                "settlement_reference_source": registry.get("settlement_reference_source"),
                "settlement_station_hint": registry.get("settlement_station_hint"),
                "bucket_rounding_mode": registry.get("bucket_rounding_mode"),
                "expected_peak_window_local": registry.get("expected_peak_window_local"),
                "known_failure_modes": registry.get("known_failure_modes") or [],
                "settlement_detached": bool(registry.get("settlement_detached", True)),
                "brain_truth_domain": registry.get("brain_truth_domain"),
                "settlement_rounding_rule": settlement.get("rounding_rule"),
                "settlement_day_window": settlement.get("official_day_window"),
                "settlement_note": settlement.get("settlement_note"),
                "raw_source_grade": row.get("source_grade"),
                "effective_brain_grade": grade,
                "conflict_class": conflict_class,
                "brain_gate_recommendation": gate,
                "brain_gate_confidence_cap": confidence_cap,
                "brain_gate_reason": reason,
                "status": row.get("status"),
                "issues": row.get("issues"),
                "source_flags": row.get("source_flags"),
                "actual_bucket": drilldown_first(drilldown, row, "actual_bucket"),
                "actual_bucket_c": drilldown_first(drilldown, row, "actual_bucket_c"),
                "actual_bucket_unit": drilldown_first(drilldown, row, "actual_bucket_unit"),
                "actual_bucket_scanned": drilldown_first(drilldown, row, "actual_bucket_scanned"),
                "day_max_c": drilldown_first(drilldown, row, "day_max_c"),
                "day_max_time_local": drilldown_first(drilldown, row, "day_max_time_local"),
                "metar_observed_temp_c": drilldown_first(drilldown, row, "metar_observed_temp_c"),
                "pws_observed_temp_c": drilldown_first(drilldown, row, "pws_observed_temp_c"),
                "freshest_age_min": drilldown_first(drilldown, row, "freshest_age_min"),
                "scanned_strikes": row.get("scanned_strikes"),
                "topology_status": row.get("topology_status"),
                "preview_verdict": row.get("preview_verdict"),
                "next_action": row.get("next_action"),
            }
        )

    out_rows.sort(key=lambda item: (str(item.get("brain_gate_recommendation")), str(item.get("icao"))))
    by_gate = Counter(str(row.get("brain_gate_recommendation")) for row in out_rows)
    by_conflict = Counter(str(row.get("conflict_class")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "source_conflict_resolution_board",
        "read_only": True,
        "summary": {
            "rows": len(out_rows),
            "by_brain_gate_recommendation": dict(by_gate),
            "by_conflict_class": dict(by_conflict),
            "source_repair_required_icaos": [
                row.get("icao") for row in out_rows if row.get("brain_gate_recommendation") == "source_repair_required"
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "source_response_json": str(source_response_json),
            "source_reliability_json": str(source_reliability_json),
            "source_registry_json": str(source_registry_json),
            "source_policy_json": str(source_policy_json),
            "settlement_adapter_json": str(settlement_adapter_json),
        },
    }


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, audit_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "icao",
        "city",
        "source_role",
        "primary_observed_source",
        "settlement_reference_source",
        "raw_source_grade",
        "effective_brain_grade",
        "conflict_class",
        "brain_gate_recommendation",
        "brain_gate_confidence_cap",
        "brain_gate_reason",
        "issues",
        "source_flags",
        "next_action",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in audit_rows:
            writer.writerow(dict(row))


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Source Conflict Resolution Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only normalization board for source roles, conflict classes, and brain gates.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By gate: `{summary.get('by_brain_gate_recommendation')}`",
        f"- By conflict class: `{summary.get('by_conflict_class')}`",
        "",
        "| ICAO | Role | Fact source | Settlement | Grade | Conflict | Gate | Reason |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {icao} | {role} | {fact} | {settlement} | {raw}->{effective} | {conflict} | {gate} | {reason} |".format(
                icao=row.get("icao"),
                role=row.get("source_role"),
                fact=row.get("primary_observed_source"),
                settlement=row.get("settlement_reference_source"),
                raw=row.get("raw_source_grade"),
                effective=row.get("effective_brain_grade"),
                conflict=row.get("conflict_class"),
                gate=row.get("brain_gate_recommendation"),
                reason=row.get("brain_gate_reason"),
            )
        )
    return "\n".join(lines).rstrip() + "\n"


def run_source_conflict_resolution_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_csv: Path = OUTPUT_CSV,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    write_csv(output_csv, payload["rows"])
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_source_conflict_resolution_board()
    summary = payload["summary"]
    print(
        "source_conflict_resolution_board "
        f"rows={summary['rows']} "
        f"by_gate={summary['by_brain_gate_recommendation']} "
        f"by_conflict={summary['by_conflict_class']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
