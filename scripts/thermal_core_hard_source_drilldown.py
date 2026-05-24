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


def repair_action(blockers: Sequence[str], thermal_row: Mapping[str, Any]) -> str:
    blocker_set = {str(item) for item in blockers}
    if "taf_conflict" in blocker_set:
        if "forecast_above_daymax_after_peak" in blocker_set:
            return "compare TAF/model ceiling with observed day max; keep live-blocked until repeated cycles agree"
        return "check TAF/nowcast station mapping and keep only shadow until conflict clears"
    if "obs_source_divergence" in blocker_set:
        return "compare METAR/WU/PWS observations and quarantine bad source"
    if thermal_row.get("actual_bucket_scanned") is False:
        return "repair actual-bucket market scan before any promotion"
    return "keep live-blocked and collect source evidence"


def build_payload(
    *,
    source_response_json: Path = SOURCE_RESPONSE_JSON,
    source_conflict_json: Path = SOURCE_CONFLICT_JSON,
    source_grade_json: Path = SOURCE_GRADE_JSON,
    source_thermal_json: Path = SOURCE_THERMAL_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    source_response = read_json(source_response_json, {})
    source_conflict = read_json(source_conflict_json, {})
    source_grade = read_json(source_grade_json, {})
    source_thermal = read_json(source_thermal_json, {})

    source_by_icao = by_icao(source_response)
    grade_by_icao = by_icao(source_grade)
    thermal_by_icao = by_icao(source_thermal)
    hard_conflicts = [
        row for row in rows(source_conflict) if row.get("classification") == "hard_source_conflict"
    ]

    out_rows: list[dict[str, Any]] = []
    for conflict in hard_conflicts:
        icao = str(conflict.get("icao") or "").upper()
        source_row = source_by_icao.get(icao, {})
        grade_row = grade_by_icao.get(icao, {})
        thermal_row = thermal_by_icao.get(icao, {})
        blockers = sorted(set(split_flags(conflict.get("blockers")) + split_flags(grade_row.get("blockers"))))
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
                "operator_action": repair_action(blockers, thermal_row),
            }
        )

    blocker_counts: Counter[str] = Counter()
    for row in out_rows:
        blocker_counts.update(split_flags(row.get("hard_blockers")))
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
        },
        "summary": {
            "hard_source_city_count": len(out_rows),
            "hard_source_icaos": [row["icao"] for row in out_rows],
            "blocker_counts": dict(blocker_counts),
            "live_allowed": 0,
            "next_action": "repair source mapping/conflict or keep these cities out of live",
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
        "",
        "## Summary",
        "",
        f"- Hard source cities: **{summary.get('hard_source_city_count')}** `{summary.get('hard_source_icaos')}`",
        f"- Blockers: `{summary.get('blocker_counts')}`",
        "- Live allowed from this report: **0**",
        "",
        "| City | Grade | Obs age | Actual/scanned | Topology | Thermal | Blockers | Action |",
        "|---|---:|---:|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('city')} `{row.get('icao')}` | {row.get('source_grade') or ''} | "
            f"{row.get('fastest_obs_age_min') or ''} | {row.get('actual_bucket')}/"
            f"{row.get('actual_bucket_scanned')} | {row.get('topology_status')}:"
            f"{row.get('open_child_market_count') or ''} | {row.get('thermal_opportunity') or ''} | "
            f"{row.get('hard_blockers') or ''} | {row.get('operator_action') or ''} |"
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
