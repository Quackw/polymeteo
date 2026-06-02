#!/usr/bin/env python3
"""Drill down hard source-blocked cities for operator repair.

Read-only. This report explains the small set of cities that must stay out of
live because the source layer is genuinely conflicted, not merely conservative.
It never places orders and never changes live flags.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_paths import BASE_DIR  # noqa: E402

REPORT_DIR = BASE_DIR / "reports" / "analysis"
SOURCE_RESPONSE_JSON = REPORT_DIR / "source_response_integrity_audit.json"
SOURCE_CONFLICT_JSON = REPORT_DIR / "source_conflict_sensitivity_audit.json"
SOURCE_GRADE_JSON = REPORT_DIR / "source_grade_sensitivity_audit.json"
SOURCE_THERMAL_JSON = REPORT_DIR / "source_thermal_movement_audit.json"
SOURCE_PASSPORT_JSON = REPORT_DIR / "source_passport_backfill.json"

OUTPUT_JSON = REPORT_DIR / "thermal_core_hard_source_drilldown.json"
OUTPUT_CSV = REPORT_DIR / "thermal_core_hard_source_drilldown.csv"
OUTPUT_MD = REPORT_DIR / "thermal_core_hard_source_drilldown.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def split_flags(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    return [item for item in str(value or "").split("|") if item]


def by_icao(payload: Any) -> dict[str, Mapping[str, Any]]:
    output: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        if icao:
            output[icao] = row
    return output


def active_icaos_from_passport(payload: Any) -> set[str]:
    active: set[str] = set()
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        if icao:
            active.add(icao)
    return active


def settlement_mapping_ok(row: Mapping[str, Any] | None) -> bool:
    if not row:
        return False
    return (
        row.get("source_grade") in {"A", "B"}
        and row.get("source_status") == "contract_ok"
        and row.get("settlement_match_status") in {"match", "", None}
    )


def fact_and_market_clean(source_row: Mapping[str, Any], thermal_row: Mapping[str, Any]) -> bool:
    actual_bucket = source_row.get("actual_bucket") or thermal_row.get("actual_bucket")
    actual_scanned = source_row.get("actual_bucket_scanned")
    if actual_scanned is None:
        actual_scanned = thermal_row.get("actual_bucket_scanned")
    topology_status = str(source_row.get("topology_status") or "")
    open_count = source_row.get("open_child_market_count")
    try:
        open_count_int = int(open_count or 0)
    except (TypeError, ValueError):
        open_count_int = 0
    obs_age = source_row.get("fastest_obs_age_min")
    try:
        obs_fresh = obs_age is not None and float(obs_age) <= 20.0
    except (TypeError, ValueError):
        obs_fresh = False
    return (
        actual_bucket not in (None, "")
        and actual_scanned is not False
        and topology_status in {"quote_rows_present", "child_market_open", "available"}
        and open_count_int > 0
        and obs_fresh
    )


def repair_lane(
    blockers: Sequence[str],
    source_row: Mapping[str, Any],
    thermal_row: Mapping[str, Any],
) -> tuple[str, str, str]:
    blocker_set = {str(item) for item in blockers}
    clean_fact_market = fact_and_market_clean(source_row, thermal_row)
    if "obs_source_divergence" in blocker_set:
        return (
            "obs_divergence_quarantine",
            "P0",
            "clear only after METAR/WU/PWS agree or the bad observation source is quarantined",
        )
    if thermal_row.get("actual_bucket_scanned") is False or source_row.get("actual_bucket_scanned") is False:
        return (
            "actual_bucket_scan_repair",
            "P0",
            "clear only after actual bucket is present in quote scan for repeated cycles",
        )
    if "taf_conflict" in blocker_set and "forecast_above_daymax_after_peak" in blocker_set:
        return (
            "taf_ceiling_after_peak",
            "P1",
            "clear after TAF/model ceiling no longer contradicts observed post-peak day max for repeated cycles",
        )
    if "taf_conflict" in blocker_set:
        if clean_fact_market:
            return (
                "taf_mapping_watch",
                "P1",
                "clear after station mapping/TAF conflict disappears while actual and quote scan remain clean",
            )
        return (
            "taf_grade_pressure",
            "P1",
            "clear after TAF conflict clears and source grade recovers to A/B with fresh actual",
        )
    if "source_grade_not_AB" in blocker_set:
        return (
            "grade_recovery_watch",
            "P2",
            "clear after source grade returns to A/B or repeated clean C-grade cycles are explicitly promoted",
        )
    return (
        "manual_source_review",
        "P2",
        "clear only after source evidence is reviewed and blocker disappears",
    )


def repair_action(blockers: Sequence[str], source_row: Mapping[str, Any], thermal_row: Mapping[str, Any]) -> str:
    blocker_set = {str(item) for item in blockers}
    lane, priority, clearance = repair_lane(blockers, source_row, thermal_row)
    if "taf_conflict" in blocker_set:
        if "forecast_above_daymax_after_peak" in blocker_set:
            return f"{priority} {lane}: compare TAF/model ceiling with observed day max; {clearance}"
        return f"{priority} {lane}: check TAF/nowcast station mapping; keep city shadow-only; {clearance}"
    if "obs_source_divergence" in blocker_set:
        return f"{priority} {lane}: compare METAR/WU/PWS observations and quarantine bad source"
    if thermal_row.get("actual_bucket_scanned") is False:
        return f"{priority} {lane}: repair actual-bucket market scan before any promotion"
    return f"{priority} {lane}: keep city live-blocked and collect source evidence"


def build_payload(
    *,
    source_response_json: Path = SOURCE_RESPONSE_JSON,
    source_conflict_json: Path = SOURCE_CONFLICT_JSON,
    source_grade_json: Path = SOURCE_GRADE_JSON,
    source_thermal_json: Path = SOURCE_THERMAL_JSON,
    source_passport_json: Path = SOURCE_PASSPORT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    source_response = read_json(source_response_json, {})
    source_conflict = read_json(source_conflict_json, {})
    source_grade = read_json(source_grade_json, {})
    source_thermal = read_json(source_thermal_json, {})
    source_passport = read_json(source_passport_json, {})
    active_icaos = active_icaos_from_passport(source_passport)
    passport_by_icao = by_icao(source_passport)

    source_by_icao = by_icao(source_response)
    grade_by_icao = by_icao(source_grade)
    thermal_by_icao = by_icao(source_thermal)
    hard_conflicts = []
    for row in rows(source_conflict):
        icao = str(row.get("icao") or "").upper()
        if row.get("classification") != "hard_source_conflict":
            continue
        if active_icaos and icao not in active_icaos:
            continue
        hard_conflicts.append(row)

    out_rows: list[dict[str, Any]] = []
    settlement_downgraded: list[str] = []
    for conflict in hard_conflicts:
        icao = str(conflict.get("icao") or "").upper()
        source_row = source_by_icao.get(icao, {})
        grade_row = grade_by_icao.get(icao, {})
        thermal_row = thermal_by_icao.get(icao, {})
        blockers = sorted(set(split_flags(conflict.get("blockers")) + split_flags(grade_row.get("blockers"))))
        if settlement_mapping_ok(passport_by_icao.get(icao)):
            settlement_downgraded.append(icao)
            continue
        lane, priority, clearance_rule = repair_lane(blockers, source_row, thermal_row)
        out_rows.append(
            {
                "icao": icao,
                "city": conflict.get("city") or source_row.get("city") or icao,
                "source_grade": source_row.get("source_grade") or conflict.get("source_grade"),
                "fastest_obs_age_min": source_row.get("fastest_obs_age_min") or conflict.get("fastest_obs_age_min"),
                "actual_bucket": source_row.get("actual_bucket") or thermal_row.get("actual_bucket"),
                "actual_bucket_scanned": source_row.get("actual_bucket_scanned")
                if source_row.get("actual_bucket_scanned") is not None
                else thermal_row.get("actual_bucket_scanned"),
                "topology_status": source_row.get("topology_status") or conflict.get("topology_status"),
                "open_child_market_count": source_row.get("open_child_market_count")
                or conflict.get("open_child_market_count"),
                "source_flags": source_row.get("source_flags") or conflict.get("source_flags") or "",
                "issues": source_row.get("issues") or conflict.get("issues") or "",
                "hard_blockers": "|".join(blockers),
                "thermal_opportunity": thermal_row.get("opportunity_class") or "",
                "movement_status": thermal_row.get("movement_status") or "",
                "current_c": thermal_row.get("current_c"),
                "day_max_c": thermal_row.get("day_max_c"),
                "upper_yes_bucket": thermal_row.get("upper_yes_bucket"),
                "upper_yes_max": thermal_row.get("upper_yes_max"),
                "live_verdict": "live_blocked",
                "repair_lane": lane,
                "repair_priority": priority,
                "clearance_rule": clearance_rule,
                "trade_policy": "shadow_only_until_clear",
                "blocks_other_cities": False,
                "operator_action": repair_action(blockers, source_row, thermal_row),
            }
        )

    blocker_counts: Counter[str] = Counter()
    repair_lane_counts: Counter[str] = Counter()
    repair_priority_counts: Counter[str] = Counter()
    for row in out_rows:
        blocker_counts.update(split_flags(row.get("hard_blockers")))
        repair_lane_counts.update([str(row.get("repair_lane") or "unknown")])
        repair_priority_counts.update([str(row.get("repair_priority") or "unknown")])
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_hard_source_drilldown",
        "read_only": True,
        "source_paths": {
            "source_response_integrity_audit": str(source_response_json),
            "source_conflict_sensitivity_audit": str(source_conflict_json),
            "source_grade_sensitivity_audit": str(source_grade_json),
            "source_thermal_movement_audit": str(source_thermal_json),
            "source_passport_backfill": str(source_passport_json),
        },
        "summary": {
            "hard_source_city_count": len(out_rows),
            "hard_source_icaos": [row["icao"] for row in out_rows],
            "settlement_downgraded_to_watch_icaos": settlement_downgraded,
            "blocker_counts": dict(blocker_counts),
            "repair_lane_counts": dict(repair_lane_counts),
            "repair_priority_counts": dict(repair_priority_counts),
            "live_allowed": 0,
            "blocks_other_cities": False,
            "next_action": "repair only these hard-source cities; advisory cities continue through their own gates",
        },
        "rows": out_rows,
    }


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, audit_rows: Sequence[Mapping[str, Any]]) -> None:
    fields = [
        "icao",
        "city",
        "source_grade",
        "fastest_obs_age_min",
        "actual_bucket",
        "actual_bucket_scanned",
        "topology_status",
        "open_child_market_count",
        "source_flags",
        "issues",
        "hard_blockers",
        "thermal_opportunity",
        "movement_status",
        "current_c",
        "day_max_c",
        "upper_yes_bucket",
        "upper_yes_max",
        "live_verdict",
        "repair_lane",
        "repair_priority",
        "clearance_rule",
        "trade_policy",
        "blocks_other_cities",
        "operator_action",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in audit_rows:
            writer.writerow(dict(row))


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Hard Source Drilldown",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only drilldown. These cities stay out of live until source conflict clears.",
        "Hard-source blocks are city-scoped and do not freeze clean/advisory cities.",
        "",
        "## Summary",
        "",
        f"- Hard source cities: **{summary.get('hard_source_city_count')}** `{summary.get('hard_source_icaos')}`",
        f"- Blockers: `{summary.get('blocker_counts')}`",
        f"- Repair lanes: `{summary.get('repair_lane_counts')}`",
        f"- Blocks other cities: **{summary.get('blocks_other_cities')}**",
        "- Live allowed from this report: **0**",
        "",
        "| City | Grade | Obs age | Actual/scanned | Topology | Thermal | Blockers | Lane | Action |",
        "|---|---:|---:|---|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('city')} `{row.get('icao')}` | {row.get('source_grade') or ''} | "
            f"{row.get('fastest_obs_age_min') or ''} | {row.get('actual_bucket')}/"
            f"{row.get('actual_bucket_scanned')} | {row.get('topology_status')}:"
            f"{row.get('open_child_market_count') or ''} | {row.get('thermal_opportunity') or ''} | "
            f"{row.get('hard_blockers') or ''} | {row.get('repair_priority') or ''} "
            f"{row.get('repair_lane') or ''} | {row.get('operator_action') or ''} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_hard_source_drilldown(
    *,
    output_json: Path = OUTPUT_JSON,
    output_csv: Path = OUTPUT_CSV,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_thermal_core_hard_source_drilldown()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_hard_source_drilldown "
        f"hard={summary.get('hard_source_city_count')} "
        f"icaos={summary.get('hard_source_icaos')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
