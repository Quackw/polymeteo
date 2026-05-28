#!/usr/bin/env python3
"""Classify source conflicts into hard blockers and over-sensitive advisories.

Read-only. This does not touch live flags or orders. The goal is to show
whether degraded cities are blocked by real source disagreement or by a
conservative nowcast/QC warning while actual temperature and market scans are
fresh and complete.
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
SOURCE_JSON = REPORT_DIR / "source_response_integrity_audit.json"
DEGRADED_JSON = REPORT_DIR / "degraded_city_live_unblock_audit.json"
OUTPUT_JSON = REPORT_DIR / "source_conflict_sensitivity_audit.json"
OUTPUT_CSV = REPORT_DIR / "source_conflict_sensitivity_audit.csv"
OUTPUT_MD = REPORT_DIR / "source_conflict_sensitivity_audit.md"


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


def split_flags(value: Any) -> set[str]:
    if isinstance(value, list):
        return {str(item) for item in value if str(item)}
    return {item for item in str(value or "").split("|") if item}


def rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def safe_float(value: Any) -> float | None:
    if value in (None, "", "n/a"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def grade(row: Mapping[str, Any]) -> str:
    return str(row.get("source_grade") or "").strip().upper()[:1]


def classify_conflict(row: Mapping[str, Any]) -> tuple[str, list[str], str]:
    issues = split_flags(row.get("issues"))
    flags = split_flags(row.get("source_flags"))
    blockers: list[str] = []
    obs_age = safe_float(row.get("fastest_obs_age_min"))
    actual_bucket_present = row.get("actual_bucket") not in (None, "")
    actual_bucket_scanned = row.get("actual_bucket_scanned") is not False
    scanned_strikes_present = bool(str(row.get("scanned_strikes") or "").strip())
    quote_rows_present = scanned_strikes_present or str(row.get("topology_status") or "") == "quote_rows_present" or int(
        row.get("open_child_market_count") or 0
    ) > 0

    if "source_conflict" in issues:
        if (
            "taf_conflict" in flags
            and "forecast_above_daymax_after_peak" not in flags
            and grade(row) in {"A", "B", "C"}
            and obs_age is not None
            and obs_age <= 20
        ):
            if actual_bucket_present and actual_bucket_scanned and scanned_strikes_present and quote_rows_present:
                if not ({"wu_metar_divergence", "pws_metar_divergence", "source_conflict"} & flags):
                    return (
                        "advisory_taf_mapping_conflict",
                        ["taf_with_fresh_actual_and_market_scan"],
                        "keep city shadow/watch; do not count as hard source while actual and quote scan are clean",
                    )
        if "nowcast_conflict" in flags and grade(row) in {"A", "B"} and obs_age is not None and obs_age <= 20:
            if actual_bucket_present and actual_bucket_scanned and scanned_strikes_present and quote_rows_present:
                soft_only = not (
                    {
                        "source_conflict",
                        "wu_metar_divergence",
                        "pws_metar_divergence",
                        "taf_conflict",
                        "forecast_above_daymax_after_peak",
                    }
                    & flags
                )
                if soft_only:
                    return (
                        "candidate_for_advisory_downgrade",
                        ["nowcast_only_with_fresh_actual_and_market_scan"],
                        "treat as shadow/advisory; keep live gate strict",
                    )
        if "taf_conflict" in flags:
            blockers.append("taf_conflict")
        if "forecast_above_daymax_after_peak" in flags:
            blockers.append("forecast_above_daymax_after_peak")
        if {"wu_metar_divergence", "pws_metar_divergence"} & flags:
            blockers.append("obs_source_divergence")
        if grade(row) not in {"A", "B"}:
            blockers.append("source_grade_not_AB")
        if obs_age is None or obs_age > 20:
            blockers.append("obs_not_fresh_enough_for_advisory")
        if not actual_bucket_present or not actual_bucket_scanned:
            blockers.append("actual_bucket_or_scan_not_clean")
        if not quote_rows_present:
            blockers.append("market_scan_not_clean")
        return ("hard_source_conflict", blockers or ["source_conflict"], "keep source-degraded/live-blocked")

    if "taf_conflict_advisory" in issues:
        return (
            "advisory_taf_mapping_conflict",
            ["taf_only_with_fresh_actual_and_market_scan"],
            "keep city shadow/watch; do not count as hard source while actual and quote scan are clean",
        )

    if "nowcast_conflict_advisory" in issues:
        return (
            "advisory_nowcast_conflict",
            ["nowcast_only_with_fresh_actual_and_market_scan"],
            "allow shadow accounting; do not promote live from this alone",
        )

    if "medium_source_grade_C" in issues:
        return ("grade_only_watch", ["medium_source_grade_C"], "improve source grade or collect class proof")
    return ("no_source_conflict", [], "no source-conflict action")


def build_payload(
    *,
    source_json: Path = SOURCE_JSON,
    degraded_json: Path = DEGRADED_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    source = read_json(source_json, {})
    degraded = read_json(degraded_json, {})
    degraded_by_icao = {str(row.get("icao") or "").upper(): row for row in rows(degraded)}
    out_rows: list[dict[str, Any]] = []
    for row in rows(source):
        issues = split_flags(row.get("issues"))
        if not ({"source_conflict", "taf_conflict_advisory", "nowcast_conflict_advisory", "medium_source_grade_C"} & issues):
            continue
        cls, blockers, next_action = classify_conflict(row)
        icao = str(row.get("icao") or "").upper()
        degraded_row = degraded_by_icao.get(icao, {})
        out_rows.append(
            {
                "classification": cls,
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
                "unblock_lane": degraded_row.get("promotion_lane") or "",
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
        "mode": "source_conflict_sensitivity_audit",
        "read_only": True,
        "source_paths": {
            "source_response_integrity_audit": str(source_json),
            "degraded_city_live_unblock_audit": str(degraded_json),
        },
        "summary": {
            "rows": len(out_rows),
            "classification_counts": dict(class_counts),
            "blocker_counts": dict(blocker_counts),
            "advisory_or_candidate_count": class_counts.get("advisory_nowcast_conflict", 0)
            + class_counts.get("advisory_taf_mapping_conflict", 0)
            + class_counts.get("candidate_for_advisory_downgrade", 0),
            "hard_source_conflict_count": class_counts.get("hard_source_conflict", 0),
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
        "# Source Conflict Sensitivity Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only audit: separates hard source conflicts from nowcast-only advisory cases.",
        "",
        "## Summary",
        "",
        f"- Classification counts: `{summary.get('classification_counts')}`",
        f"- Blocker counts: `{summary.get('blocker_counts')}`",
        f"- Advisory/candidate rows: **{summary.get('advisory_or_candidate_count')}**",
        f"- Hard source conflicts: **{summary.get('hard_source_conflict_count')}**",
        "",
        "## Rows",
        "",
        "| Class | City | Grade | Obs age | Actual | Topology | Lane | Blockers | Next action |",
        "|---|---|---:|---:|---:|---|---|---|---|",
    ]
    rank = {"hard_source_conflict": 0, "candidate_for_advisory_downgrade": 1, "advisory_nowcast_conflict": 2}
    for row in sorted(payload.get("rows") or [], key=lambda item: (rank.get(str(item.get("classification")), 9), str(item.get("icao")))):
        lines.append(
            f"| `{row.get('classification')}` | {row.get('city')} `{row.get('icao')}` | "
            f"{row.get('source_grade') or ''} | {row.get('fastest_obs_age_min') or ''} | "
            f"{row.get('actual_bucket') or ''} | {row.get('topology_status')}:{row.get('open_child_market_count')} | "
            f"{row.get('unblock_lane') or ''} | {row.get('blockers') or ''} | {row.get('next_action') or ''} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_source_conflict_sensitivity_audit(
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
    payload = run_source_conflict_sensitivity_audit()
    summary = payload["summary"]
    print(
        "source_conflict_sensitivity_audit "
        f"classes={summary.get('classification_counts')} "
        f"hard={summary.get('hard_source_conflict_count')} "
        f"advisory={summary.get('advisory_or_candidate_count')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
