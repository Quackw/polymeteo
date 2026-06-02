#!/usr/bin/env python3
"""P0 source/settlement repair drilldown.

Read-only. Explains why the three P0 cities stay below C/watch, which exact
settlement source/station Polymarket maps to, and what clears each city from P0.
It never changes live flags, limits, or orders.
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


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
SOURCE_PASSPORT_JSON = ANALYSIS_DIR / "source_passport_backfill.json"
SOURCE_RESPONSE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
SOURCE_CONFLICT_JSON = ANALYSIS_DIR / "source_conflict_sensitivity_audit.json"
HARD_SOURCE_JSON = ANALYSIS_DIR / "thermal_core_hard_source_drilldown.json"
D_GROUP_JSON = ANALYSIS_DIR / "d_group_repair_worklist.json"
PASSPORT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"

OUTPUT_JSON = ANALYSIS_DIR / "p0_source_settlement_repair_drilldown.json"
OUTPUT_MD = ANALYSIS_DIR / "p0_source_settlement_repair_drilldown.md"
OUTPUT_CSV = ANALYSIS_DIR / "p0_source_settlement_repair_drilldown.csv"

P0_ICAOS = ("RKPK", "SBGR", "ZHHH")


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
    raw = payload.get("rows")
    return [row for row in raw if isinstance(row, Mapping)] if isinstance(raw, list) else []


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or row.get("ICAO") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def split_flags(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    return [part for part in str(value or "").split("|") if part]


def source_truth(row: Mapping[str, Any] | None) -> str:
    if not row:
        return "unknown"
    family = str(row.get("settlement_source_family") or "unknown")
    station = str(row.get("settlement_station") or row.get("configured_station") or row.get("icao") or "unknown")
    primary = str(row.get("primary_fact_source") or row.get("fastest_obs_source") or "unknown")
    return f"{family}:{station} via {primary}"


def conflict_reason(
    *,
    response: Mapping[str, Any],
    conflict: Mapping[str, Any],
    hard: Mapping[str, Any],
) -> str:
    blockers = set(split_flags(conflict.get("blockers")) + split_flags(hard.get("hard_blockers")))
    if "obs_not_fresh_enough_for_advisory" in blockers or "stale_metar" in split_flags(response.get("source_flags")):
        return "runtime actual is stale/weak, so settlement passport is OK but today's fact stream is not clean enough"
    if "taf_conflict" in blockers and "forecast_above_daymax_after_peak" in blockers:
        return "TAF/model ceiling is still above observed post-peak day max, so the runtime treats the upper bucket as source-conflicted"
    if "taf_conflict" in blockers:
        return "TAF/nowcast mapping conflicts with actual stream; needs repeated clean station mapping cycles"
    if "source_grade_not_AB" in blockers:
        return "runtime source grade is below A/B even though settlement passport is mapped"
    return "hard-source drilldown still marks this city; clear the exact blocker before money"


def exit_condition(
    *,
    source: Mapping[str, Any],
    response: Mapping[str, Any],
    hard: Mapping[str, Any],
) -> str:
    lane = str(hard.get("repair_lane") or "")
    base = [
        "source_passport stays B/contract_ok/match",
        "city disappears from thermal_core_hard_source_drilldown hard_source_icaos",
        "city_passport rating becomes C/watch",
    ]
    if lane == "taf_ceiling_after_peak":
        base.insert(1, "TAF/model ceiling no longer contradicts observed post-peak day max for repeated cycles")
    elif lane == "taf_grade_pressure":
        base.insert(1, "fresh actual returns and runtime source grade recovers to A/B")
        base.insert(2, "TAF conflict clears or is downgraded to advisory-watch")
    if response.get("actual_bucket_scanned") is not True:
        base.insert(1, "actual bucket is scanned in current market topology")
    return "; ".join(base)


def recommended_probe(icao: str, hard: Mapping[str, Any]) -> str:
    lane = str(hard.get("repair_lane") or "")
    if icao == "RKPK":
        return "refresh Busan WU/KMA actual + compare TAF ceiling after local peak"
    if icao == "SBGR":
        return "refresh São Paulo actual feed first; stale METAR/grade D is the main repair"
    if icao == "ZHHH":
        return "refresh Wuhan official/WU actual + compare TAF/model ceiling after local peak"
    return f"rerun source_response_integrity_audit and hard-source drilldown for {lane or 'manual_source_review'}"


def build_payload(
    *,
    source_passport_json: Path = SOURCE_PASSPORT_JSON,
    source_response_json: Path = SOURCE_RESPONSE_JSON,
    source_conflict_json: Path = SOURCE_CONFLICT_JSON,
    hard_source_json: Path = HARD_SOURCE_JSON,
    d_group_json: Path = D_GROUP_JSON,
    passport_json: Path = PASSPORT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    source_map = by_icao(read_json(source_passport_json))
    response_map = by_icao(read_json(source_response_json))
    conflict_map = by_icao(read_json(source_conflict_json))
    hard_map = by_icao(read_json(hard_source_json))
    d_group_map = by_icao(read_json(d_group_json))
    passport_map = by_icao(read_json(passport_json))

    out_rows: list[dict[str, Any]] = []
    for icao in P0_ICAOS:
        source = source_map.get(icao, {})
        response = response_map.get(icao, {})
        conflict = conflict_map.get(icao, {})
        hard = hard_map.get(icao, {})
        d_group = d_group_map.get(icao, {})
        passport = passport_map.get(icao, {})
        in_p0 = bool(hard)
        settlement_ok = (
            source.get("source_grade") in {"A", "B"}
            and source.get("source_status") == "contract_ok"
            and source.get("settlement_match_status") in {"match", "", None}
        )
        runtime_grade = response.get("source_grade") or hard.get("source_grade")
        row = {
            "icao": icao,
            "city": source.get("city") or response.get("city") or hard.get("city") or passport.get("city") or icao,
            "p0_active": in_p0,
            "settlement_source_exact": source_truth(source),
            "settlement_source_family": source.get("settlement_source_family"),
            "settlement_station": source.get("settlement_station"),
            "primary_fact_source": source.get("primary_fact_source"),
            "settlement_match_status": source.get("settlement_match_status"),
            "settlement_passport_grade": source.get("source_grade"),
            "settlement_passport_status": source.get("source_status"),
            "settlement_mapping_ok": settlement_ok,
            "runtime_source_grade": runtime_grade,
            "runtime_source_status": response.get("status"),
            "fastest_obs_source": response.get("fastest_obs_source"),
            "fastest_obs_age_min": response.get("fastest_obs_age_min"),
            "actual_bucket": response.get("actual_bucket") or hard.get("actual_bucket"),
            "actual_bucket_scanned": response.get("actual_bucket_scanned") if "actual_bucket_scanned" in response else hard.get("actual_bucket_scanned"),
            "day_max": response.get("day_max_c") or hard.get("day_max_c"),
            "day_state": response.get("day_state"),
            "topology_status": response.get("topology_status") or hard.get("topology_status"),
            "open_child_market_count": response.get("open_child_market_count") or hard.get("open_child_market_count"),
            "conflict_classification": conflict.get("classification") or hard.get("source_conflict_classification"),
            "hard_blockers": hard.get("hard_blockers") or conflict.get("blockers"),
            "source_flags": response.get("source_flags") or hard.get("source_flags"),
            "repair_lane": hard.get("repair_lane") or d_group.get("repair_lane"),
            "repair_priority": "P0",
            "why_conflict": conflict_reason(response=response, conflict=conflict, hard=hard),
            "exit_condition_from_p0": exit_condition(source=source, response=response, hard=hard),
            "recommended_probe": recommended_probe(icao, hard),
            "money_policy": "money/live blocked until p0_active is false",
            "watch_policy_after_repair": "promote only to C/watch first; money requires separate evidence ladder",
        }
        out_rows.append(row)

    summary = {
        "rows": len(out_rows),
        "p0_icaos": [row["icao"] for row in out_rows if row.get("p0_active")],
        "p0_active": sum(1 for row in out_rows if row.get("p0_active")),
        "settlement_mapping_ok": sum(1 for row in out_rows if row.get("settlement_mapping_ok")),
        "by_repair_lane": dict(Counter(str(row.get("repair_lane") or "unknown") for row in out_rows)),
        "live_allowed": 0,
        "next_action": "repair runtime source conflicts; settlement mapping itself is already identified",
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "p0_source_settlement_repair_drilldown",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "source_paths": {
            "source_passport_backfill": str(source_passport_json),
            "source_response_integrity_audit": str(source_response_json),
            "source_conflict_sensitivity_audit": str(source_conflict_json),
            "thermal_core_hard_source_drilldown": str(hard_source_json),
            "d_group_repair_worklist": str(d_group_json),
            "city_passport_matrix": str(passport_json),
        },
        "summary": summary,
        "rows": out_rows,
    }


CSV_FIELDS = [
    "icao",
    "city",
    "p0_active",
    "settlement_source_exact",
    "settlement_match_status",
    "settlement_passport_grade",
    "settlement_passport_status",
    "runtime_source_grade",
    "fastest_obs_age_min",
    "actual_bucket",
    "actual_bucket_scanned",
    "day_max",
    "conflict_classification",
    "hard_blockers",
    "repair_lane",
    "why_conflict",
    "exit_condition_from_p0",
    "recommended_probe",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, out_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in out_rows:
            writer.writerow(dict(row))


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# P0 Source Settlement Repair Drilldown",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only. No live flags, no order placement.",
        "",
        "## Summary",
        "",
        f"- P0 active: **{summary.get('p0_active')}** `{summary.get('p0_icaos')}`",
        f"- Settlement mapping OK: **{summary.get('settlement_mapping_ok')} / {summary.get('rows')}**",
        f"- Repair lanes: `{summary.get('by_repair_lane')}`",
        "- Live allowed from this report: **0**",
        "",
        "| City | Settlement source | Runtime conflict | Why P0 | Exit from P0 | Next probe |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('city')} `{row.get('icao')}` | {row.get('settlement_source_exact')} | "
            f"{row.get('hard_blockers')} | {row.get('why_conflict')} | "
            f"{row.get('exit_condition_from_p0')} | {row.get('recommended_probe')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_p0_source_settlement_repair_drilldown(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_p0_source_settlement_repair_drilldown()
    summary = payload.get("summary") or {}
    print(
        "p0_source_settlement_repair_drilldown "
        f"p0={summary.get('p0_active')} "
        f"settlement_ok={summary.get('settlement_mapping_ok')}/{summary.get('rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
