#!/usr/bin/env python3
"""Audit forecast-above-daymax-after-peak rows as either risk or NO edge.

Read-only. This does not place orders or change live flags. It explains whether
`forecast_above_daymax_after_peak` is a genuine source blocker or a post-peak
upper-NO edge candidate that should pass through the normal corridor/price gates.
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
CORRIDOR_JSON = REPORT_DIR / "thermal_core_live_corridor.json"
DEGRADED_JSON = REPORT_DIR / "degraded_city_live_unblock_audit.json"
OUTPUT_JSON = REPORT_DIR / "forecast_above_daymax_edge_audit.json"
OUTPUT_CSV = REPORT_DIR / "forecast_above_daymax_edge_audit.csv"
OUTPUT_MD = REPORT_DIR / "forecast_above_daymax_edge_audit.md"

HARD_FLAGS = {"taf_conflict", "wu_metar_divergence", "pws_metar_divergence", "stale_metar", "metar_age_unknown"}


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


def classify_row(row: Mapping[str, Any], corridor_rows: Sequence[Mapping[str, Any]], degraded_row: Mapping[str, Any]) -> dict[str, Any]:
    flags = split_flags(row.get("source_flags"))
    issues = split_flags(row.get("issues"))
    hard_blockers = sorted(HARD_FLAGS & flags)
    actual_clean = (
        row.get("actual_bucket") not in (None, "")
        and row.get("actual_bucket_scanned") is not False
        and bool(str(row.get("scanned_strikes") or "").strip())
        and (str(row.get("topology_status") or "") == "quote_rows_present" or int(row.get("open_child_market_count") or 0) > 0)
        and (safe_float(row.get("fastest_obs_age_min")) is not None and safe_float(row.get("fastest_obs_age_min")) <= 20.0)
    )
    post_peak_edge = "forecast_above_daymax_post_peak_edge" in issues
    post_peak_no_rows = [
        c
        for c in corridor_rows
        if str(c.get("thermal_core_label") or c.get("label") or "") == "post_peak_upper_NO"
        and str(c.get("side") or "").upper() == "NO"
    ]
    live_pass_rows = [
        c for c in post_peak_no_rows if str(c.get("thermal_core_corridor_decision") or "") == "pass_live_corridor"
    ]
    shadow_rows = [
        c for c in post_peak_no_rows if str(c.get("thermal_core_corridor_decision") or "") == "pass_shadow_corridor"
    ]
    if post_peak_edge and not hard_blockers and actual_clean:
        classification = "post_peak_upper_no_edge_candidate"
        next_action = "route through post_peak_upper_NO corridor; live only if price/window/source gates pass"
    else:
        classification = "hard_forecast_above_source_risk"
        next_action = "keep source-degraded until hard forecast/source blockers clear"
    if live_pass_rows:
        classification = "live_corridor_ready"
        next_action = "auto-bot may act only through existing live safeguards"

    return {
        "classification": classification,
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city") or row.get("icao"),
        "source_grade": row.get("source_grade"),
        "fastest_obs_age_min": row.get("fastest_obs_age_min"),
        "actual_bucket": row.get("actual_bucket"),
        "actual_bucket_scanned": row.get("actual_bucket_scanned"),
        "day_max_c": row.get("day_max_c"),
        "topology_status": row.get("topology_status"),
        "open_child_market_count": row.get("open_child_market_count"),
        "source_flags": row.get("source_flags") or "",
        "issues": row.get("issues") or "",
        "unblock_lane": degraded_row.get("promotion_lane") or "",
        "post_peak_no_rows": len(post_peak_no_rows),
        "shadow_rows": len(shadow_rows),
        "live_pass_rows": len(live_pass_rows),
        "hard_blockers": "|".join(hard_blockers),
        "actual_clean": actual_clean,
        "next_action": next_action,
    }


def build_payload(
    *,
    source_json: Path = SOURCE_JSON,
    corridor_json: Path = CORRIDOR_JSON,
    degraded_json: Path = DEGRADED_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    source = read_json(source_json, {})
    corridor = read_json(corridor_json, {})
    degraded = read_json(degraded_json, {})
    corridor_by_icao: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows(corridor):
        icao = str(row.get("icao") or "").upper()
        if icao:
            corridor_by_icao.setdefault(icao, []).append(row)
    degraded_by_icao = {str(row.get("icao") or "").upper(): row for row in rows(degraded)}
    out_rows = []
    for row in rows(source):
        if "forecast_above_daymax_after_peak" not in split_flags(row.get("source_flags")):
            continue
        icao = str(row.get("icao") or "").upper()
        out_rows.append(classify_row(row, corridor_by_icao.get(icao, []), degraded_by_icao.get(icao, {})))
    class_counts = Counter(row["classification"] for row in out_rows)
    blocker_counts: Counter[str] = Counter()
    for row in out_rows:
        blocker_counts.update(split_flags(row.get("hard_blockers")))
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "forecast_above_daymax_edge_audit",
        "read_only": True,
        "source_paths": {
            "source_response_integrity_audit": str(source_json),
            "thermal_core_live_corridor": str(corridor_json),
            "degraded_city_live_unblock_audit": str(degraded_json),
        },
        "summary": {
            "rows": len(out_rows),
            "classification_counts": dict(class_counts),
            "hard_blocker_counts": dict(blocker_counts),
            "edge_candidate_count": class_counts.get("post_peak_upper_no_edge_candidate", 0),
            "hard_risk_count": class_counts.get("hard_forecast_above_source_risk", 0),
            "live_corridor_ready_count": class_counts.get("live_corridor_ready", 0),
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
        "day_max_c",
        "topology_status",
        "open_child_market_count",
        "unblock_lane",
        "post_peak_no_rows",
        "shadow_rows",
        "live_pass_rows",
        "hard_blockers",
        "actual_clean",
        "next_action",
        "source_flags",
        "issues",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in audit_rows:
            writer.writerow(dict(row))


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Forecast Above Daymax Edge Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only audit: separates post-peak upper-NO edge from hard forecast/source risk.",
        "",
        "## Summary",
        "",
        f"- Classification counts: `{summary.get('classification_counts')}`",
        f"- Hard blocker counts: `{summary.get('hard_blocker_counts')}`",
        f"- Edge candidates: **{summary.get('edge_candidate_count')}**",
        f"- Hard risks: **{summary.get('hard_risk_count')}**",
        f"- Live corridor ready: **{summary.get('live_corridor_ready_count')}**",
        "",
        "## Rows",
        "",
        "| Class | City | Grade | Obs age | Actual | Post-peak NO | Shadow | Live | Hard blockers | Next action |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    rank = {"live_corridor_ready": 0, "post_peak_upper_no_edge_candidate": 1, "hard_forecast_above_source_risk": 2}
    for row in sorted(payload.get("rows") or [], key=lambda item: (rank.get(str(item.get("classification")), 9), str(item.get("icao")))):
        lines.append(
            f"| `{row.get('classification')}` | {row.get('city')} `{row.get('icao')}` | "
            f"{row.get('source_grade') or ''} | {row.get('fastest_obs_age_min') or ''} | {row.get('actual_bucket') or ''} | "
            f"{row.get('post_peak_no_rows')} | {row.get('shadow_rows')} | {row.get('live_pass_rows')} | "
            f"{row.get('hard_blockers') or ''} | {row.get('next_action') or ''} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_forecast_above_daymax_edge_audit(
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
    payload = run_forecast_above_daymax_edge_audit()
    summary = payload["summary"]
    print(
        "forecast_above_daymax_edge_audit "
        f"classes={summary.get('classification_counts')} "
        f"edge={summary.get('edge_candidate_count')} "
        f"hard={summary.get('hard_risk_count')} "
        f"live_ready={summary.get('live_corridor_ready_count')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
