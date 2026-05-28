#!/usr/bin/env python3
"""Focused source-conflict drilldown for HKO and ZGSZ.

Read-only. This separates hard mechanics failures from advisory source/model
noise for the two Asia cities that frequently appear as red source lights.
"""

from __future__ import annotations

import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
SOURCE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
SENSITIVITY_JSON = ANALYSIS_DIR / "source_conflict_sensitivity_audit.json"
PASSPORT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"
UPGRADE_JSON = ANALYSIS_DIR / "city_upgrade_path.json"
OUTPUT_JSON = ANALYSIS_DIR / "hko_zgsz_source_conflict_drilldown.json"
OUTPUT_MD = ANALYSIS_DIR / "hko_zgsz_source_conflict_drilldown.md"
OUTPUT_CSV = ANALYSIS_DIR / "hko_zgsz_source_conflict_drilldown.csv"
TARGETS = ("HKO", "ZGSZ")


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


def by_icao(payload: Any) -> dict[str, Mapping[str, Any]]:
    return {str(row.get("icao") or "").upper(): row for row in rows(payload)}


def split_flags(value: Any) -> set[str]:
    return {item for item in str(value or "").split("|") if item}


def classify_drilldown(source_row: Mapping[str, Any], sensitivity_row: Mapping[str, Any]) -> tuple[str, str, str]:
    issues = split_flags(source_row.get("issues"))
    flags = split_flags(source_row.get("source_flags"))
    classification = str(sensitivity_row.get("classification") or "")
    if "missing_market_topology" in issues or "actual_bucket_not_scanned" in issues:
        return (
            "mechanics_blocker",
            "actual bucket/topology is not clean enough to reason about source conflict",
            "repair topology and actual-bucket scan before strategy promotion",
        )
    if classification.startswith("advisory") or "taf_conflict_advisory" in issues or "nowcast_conflict_advisory" in issues:
        return (
            "advisory_source_noise",
            "observed fact and market scan are clean; conflict is forecast/TAF/model pressure",
            "keep shadow/watch; do not use this alone as live blocker once source audit downgrades it",
        )
    if "source_conflict" in issues or {"taf_conflict", "wu_metar_divergence", "pws_metar_divergence"} & flags:
        return (
            "hard_source_conflict",
            "source disagreement still contains hard divergence or insufficient freshness",
            "keep live blocked and collect direct source proof",
        )
    return ("no_hard_conflict", "no hard source conflict currently visible", "use normal city passport gates")


def build_payload(
    *,
    source_json: Path = SOURCE_JSON,
    sensitivity_json: Path = SENSITIVITY_JSON,
    passport_json: Path = PASSPORT_JSON,
    upgrade_json: Path = UPGRADE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    source_by_icao = by_icao(read_json(source_json, {}))
    sensitivity_by_icao = by_icao(read_json(sensitivity_json, {}))
    passport_by_icao = by_icao(read_json(passport_json, {}))
    upgrade_by_icao = by_icao(read_json(upgrade_json, {}))

    output_rows = []
    for icao in TARGETS:
        source_row = source_by_icao.get(icao, {})
        sensitivity_row = sensitivity_by_icao.get(icao, {})
        passport_row = passport_by_icao.get(icao, {})
        upgrade_row = upgrade_by_icao.get(icao, {})
        classification, reason, next_action = classify_drilldown(source_row, sensitivity_row)
        output_rows.append(
            {
                "icao": icao,
                "city": source_row.get("city") or passport_row.get("city") or icao,
                "classification": classification,
                "source_grade": source_row.get("source_grade"),
                "fastest_obs_source": source_row.get("fastest_obs_source"),
                "fastest_obs_age_min": source_row.get("fastest_obs_age_min"),
                "actual_bucket": source_row.get("actual_bucket"),
                "actual_bucket_scanned": source_row.get("actual_bucket_scanned"),
                "topology_status": source_row.get("topology_status"),
                "open_child_market_count": source_row.get("open_child_market_count"),
                "scanned_strikes": source_row.get("scanned_strikes"),
                "source_flags": source_row.get("source_flags") or "",
                "source_issues": source_row.get("issues") or "",
                "sensitivity_classification": sensitivity_row.get("classification") or "",
                "city_rating": passport_row.get("rating") or "",
                "city_readiness": passport_row.get("readiness") or "",
                "upgrade_action": upgrade_row.get("upgrade_action") or "",
                "reason": reason,
                "next_action": next_action,
            }
        )

    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "hko_zgsz_source_conflict_drilldown",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "source_paths": {
            "source_response_integrity_audit": str(source_json),
            "source_conflict_sensitivity_audit": str(sensitivity_json),
            "city_passport_matrix": str(passport_json),
            "city_upgrade_path": str(upgrade_json),
        },
        "summary": {
            "targets": len(output_rows),
            "mechanics_blockers": sum(1 for row in output_rows if row["classification"] == "mechanics_blocker"),
            "advisory_source_noise": sum(1 for row in output_rows if row["classification"] == "advisory_source_noise"),
            "hard_source_conflicts": sum(1 for row in output_rows if row["classification"] == "hard_source_conflict"),
        },
        "rows": output_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# HKO / ZGSZ Source Conflict Drilldown",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only focused drilldown. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Mechanics blockers: **{summary.get('mechanics_blockers')}**",
        f"- Advisory source noise: **{summary.get('advisory_source_noise')}**",
        f"- Hard source conflicts: **{summary.get('hard_source_conflicts')}**",
        "",
        "| ICAO | Classification | Grade | Obs | Bucket Scan | Topology | Rating | Reason | Next Action |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in payload.get("rows") or []:
        obs = f"{row.get('fastest_obs_source')}@{row.get('fastest_obs_age_min')}m"
        bucket = f"{row.get('actual_bucket')} scanned={row.get('actual_bucket_scanned')}"
        topology = f"{row.get('topology_status')} open={row.get('open_child_market_count')}"
        lines.append(
            f"| {row.get('icao')} | {row.get('classification')} | {row.get('source_grade')} | {obs} | "
            f"{bucket} | {topology} | {row.get('city_rating')} | {row.get('reason')} | {row.get('next_action')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


FIELDNAMES = [
    "icao",
    "city",
    "classification",
    "source_grade",
    "fastest_obs_source",
    "fastest_obs_age_min",
    "actual_bucket",
    "actual_bucket_scanned",
    "topology_status",
    "open_child_market_count",
    "scanned_strikes",
    "source_flags",
    "source_issues",
    "sensitivity_classification",
    "city_rating",
    "city_readiness",
    "upgrade_action",
    "reason",
    "next_action",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, output_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        for row in output_rows:
            writer.writerow(dict(row))


def run_hko_zgsz_source_conflict_drilldown(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_hko_zgsz_source_conflict_drilldown()
    summary = payload.get("summary") or {}
    print(
        "hko_zgsz_source_conflict_drilldown "
        f"mechanics={summary.get('mechanics_blockers')} "
        f"advisory={summary.get('advisory_source_noise')} "
        f"hard={summary.get('hard_source_conflicts')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
