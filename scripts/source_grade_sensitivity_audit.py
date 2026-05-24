#!/usr/bin/env python3
"""Explain source grade C/D blockers without changing live behavior."""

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
SOURCE_JSON = REPORT_DIR / "source_response_integrity_audit.json"
DEGRADED_JSON = REPORT_DIR / "degraded_city_live_unblock_audit.json"
OUTPUT_JSON = REPORT_DIR / "source_grade_sensitivity_audit.json"
OUTPUT_CSV = REPORT_DIR / "source_grade_sensitivity_audit.csv"
OUTPUT_MD = REPORT_DIR / "source_grade_sensitivity_audit.md"

HARD_GRADE_FLAGS = {
    "source_conflict",
    "wu_metar_divergence",
    "pws_metar_divergence",
    "taf_conflict",
    "forecast_above_daymax_after_peak",
    "consensus_mixed",
    "consensus_local_hotspot",
    "consensus_local_cool_bias",
    "stale_metar",
    "metar_age_unknown",
}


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


def split_flags(value: Any) -> set[str]:
    if isinstance(value, list):
        return {str(item) for item in value if str(item)}
    return {item for item in str(value or "").split("|") if item}


def safe_float(value: Any) -> float | None:
    if value in (None, "", "n/a"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def fact_scan_clean(row: Mapping[str, Any]) -> bool:
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    if str(row.get("topology_status") or "") != "quote_rows_present" and int(row.get("open_child_market_count") or 0) <= 0:
        return False
    obs_age = safe_float(row.get("fastest_obs_age_min"))
    return obs_age is not None and obs_age <= 20.0


def classify_grade(row: Mapping[str, Any]) -> tuple[str, list[str], str]:
    grade = str(row.get("source_grade") or "").strip().upper()[:1]
    flags = split_flags(row.get("source_flags"))
    issues = split_flags(row.get("issues"))
    blockers: list[str] = []
    if grade in {"A", "B"}:
        return "grade_ok", [], "no grade action"
    if "medium_source_grade_C_advisory" in issues:
        return (
            "grade_c_advisory",
            ["model_or_closeout_grade_pressure"],
            "collect shadow evidence; do not treat as broken source",
        )
    if grade == "C" and fact_scan_clean(row) and not (HARD_GRADE_FLAGS & flags):
        return (
            "candidate_for_grade_advisory",
            ["fresh_actual_and_scan_but_grade_c"],
            "candidate to treat as advisory if repeated clean cycles confirm",
        )
    if grade == "C":
        if HARD_GRADE_FLAGS & flags:
            blockers.extend(sorted(HARD_GRADE_FLAGS & flags))
        if not fact_scan_clean(row):
            blockers.append("fact_or_market_scan_not_clean")
        return ("hard_grade_c", blockers or ["grade_c"], "keep source-grade blocker")
    return ("hard_grade_d_or_unknown", blockers or ["grade_not_ABC"], "keep live blocked")


def build_payload(
    *,
    source_json: Path = SOURCE_JSON,
    degraded_json: Path = DEGRADED_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    source = read_json(source_json, {})
    degraded = read_json(degraded_json, {})
    lane_by_icao = {str(row.get("icao") or "").upper(): row.get("promotion_lane") for row in rows(degraded)}
    out_rows: list[dict[str, Any]] = []
    for row in rows(source):
        grade = str(row.get("source_grade") or "").strip().upper()[:1]
        issues = split_flags(row.get("issues"))
        if grade in {"A", "B"} and "medium_source_grade_C_advisory" not in issues:
            continue
        classification, blockers, next_action = classify_grade(row)
        icao = str(row.get("icao") or "").upper()
        out_rows.append(
            {
                "classification": classification,
                "icao": icao,
                "city": row.get("city") or icao,
                "source_grade": row.get("source_grade"),
                "fastest_obs_age_min": row.get("fastest_obs_age_min"),
                "actual_bucket": row.get("actual_bucket"),
                "actual_bucket_scanned": row.get("actual_bucket_scanned"),
                "topology_status": row.get("topology_status"),
                "open_child_market_count": row.get("open_child_market_count"),
                "source_flags": row.get("source_flags") or "",
                "issues": row.get("issues") or "",
                "unblock_lane": lane_by_icao.get(icao) or "",
                "blockers": "|".join(blockers),
                "next_action": next_action,
            }
        )
    class_counts = Counter(row["classification"] for row in out_rows)
    blocker_counts: Counter[str] = Counter()
    for row in out_rows:
        blocker_counts.update(split_flags(row.get("blockers")))
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "source_grade_sensitivity_audit",
        "read_only": True,
        "source_paths": {
            "source_response_integrity_audit": str(source_json),
            "degraded_city_live_unblock_audit": str(degraded_json),
        },
        "summary": {
            "rows": len(out_rows),
            "classification_counts": dict(class_counts),
            "blocker_counts": dict(blocker_counts),
            "grade_advisory_or_candidate_count": class_counts.get("grade_c_advisory", 0)
            + class_counts.get("candidate_for_grade_advisory", 0),
            "hard_grade_count": class_counts.get("hard_grade_c", 0) + class_counts.get("hard_grade_d_or_unknown", 0),
        },
        "rows": out_rows,
    }


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, audit_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "classification",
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
        "unblock_lane",
        "blockers",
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
        "# Source Grade Sensitivity Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only audit: explains whether grade C/D is a real source blocker or conservative grade pressure.",
        "",
        "## Summary",
        "",
        f"- Classification counts: `{summary.get('classification_counts')}`",
        f"- Blocker counts: `{summary.get('blocker_counts')}`",
        f"- Grade advisory/candidate rows: **{summary.get('grade_advisory_or_candidate_count')}**",
        f"- Hard grade rows: **{summary.get('hard_grade_count')}**",
        "",
        "## Rows",
        "",
        "| Class | City | Grade | Obs age | Actual | Topology | Lane | Blockers | Next action |",
        "|---|---|---:|---:|---:|---|---|---|---|",
    ]
    rank = {"hard_grade_d_or_unknown": 0, "hard_grade_c": 1, "candidate_for_grade_advisory": 2, "grade_c_advisory": 3}
    for row in sorted(payload.get("rows") or [], key=lambda item: (rank.get(str(item.get("classification")), 9), str(item.get("icao")))):
        lines.append(
            f"| `{row.get('classification')}` | {row.get('city')} `{row.get('icao')}` | "
            f"{row.get('source_grade') or ''} | {row.get('fastest_obs_age_min') or ''} | "
            f"{row.get('actual_bucket') or ''} | {row.get('topology_status')}:{row.get('open_child_market_count')} | "
            f"{row.get('unblock_lane') or ''} | {row.get('blockers') or ''} | {row.get('next_action') or ''} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_source_grade_sensitivity_audit(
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
    payload = run_source_grade_sensitivity_audit()
    summary = payload["summary"]
    print(
        "source_grade_sensitivity_audit "
        f"classes={summary.get('classification_counts')} "
        f"hard={summary.get('hard_grade_count')} "
        f"advisory={summary.get('grade_advisory_or_candidate_count')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
