#!/usr/bin/env python3
"""Audit post-peak temporal safety across all currently tracked cities.

Read-only. This catches Dallas-like mistakes where an early local high is
misread as a spent day before the normal heating window is over.
"""

from __future__ import annotations

import json
import os
import sys
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from core.project_thermal_core import (  # noqa: E402
    DAY_STATE_JSON,
    DRY_RUN_FEATURE_LOG_JSONL,
    build_thermal_core_snapshot_from_rows,
    infer_market_unit,
    read_jsonl,
)
from scripts.thermal_core_candidate_generator import current_market_local_date  # noqa: E402
from scripts.thermal_core_live_corridor import post_peak_temporal_blockers  # noqa: E402


OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "post_peak_temporal_safety_audit.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "post_peak_temporal_safety_audit.md"
SOURCE_BACKFILL_JSON = BASE_DIR / "reports" / "analysis" / "source_passport_backfill.json"
DEFAULT_MAX_FEATURE_ROWS = 25000


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def active_market_icaos(source_backfill_json: Path = SOURCE_BACKFILL_JSON) -> set[str]:
    payload = read_json(source_backfill_json, {})
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    return {
        str(row.get("icao") or "").strip().upper()
        for row in rows
        if isinstance(row, Mapping) and row.get("icao") and row.get("polymarket_city") is not False
    }


def read_recent_jsonl(path: Path, *, max_rows: int = DEFAULT_MAX_FEATURE_ROWS) -> list[Dict[str, Any]]:
    if max_rows <= 0:
        return read_jsonl(path)
    if not path.exists():
        return []
    recent: deque[Dict[str, Any]] = deque(maxlen=max_rows)
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                recent.append(row)
    return list(recent)


def group_current_rows(rows: Sequence[Mapping[str, Any]], *, current: datetime) -> Dict[tuple[str, str], list[Mapping[str, Any]]]:
    grouped: Dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("target_local_date") or row.get("local_date") or "").strip()
        if not icao or not local_date:
            continue
        today = current_market_local_date(icao, current=current)
        if today and local_date != today:
            continue
        grouped.setdefault((icao, local_date), []).append(row)
    return grouped


def build_rows(
    *,
    feature_rows: Sequence[Mapping[str, Any]],
    day_state_json: Path = DAY_STATE_JSON,
    source_backfill_json: Path = SOURCE_BACKFILL_JSON,
    current: datetime | None = None,
) -> list[Dict[str, Any]]:
    current_dt = current or datetime.now(timezone.utc)
    active_icaos = active_market_icaos(source_backfill_json)
    output: list[Dict[str, Any]] = []
    for (icao, local_date), rows in sorted(group_current_rows(feature_rows, current=current_dt).items()):
        if active_icaos and icao not in active_icaos:
            continue
        snapshot = build_thermal_core_snapshot_from_rows(
            icao=icao,
            local_date=local_date,
            rows=rows,
            day_state_json=day_state_json,
            now=current_dt,
        )
        unit = infer_market_unit(icao)
        audit_row = {
            "icao": icao,
            "local_date": local_date,
            "market_unit": unit,
            "thermal_core_class": snapshot.get("thermal_core_class"),
            "thermal_core_last_local": snapshot.get("thermal_core_last_local"),
            "thermal_core_peak_hour": snapshot.get("thermal_core_peak_hour"),
            "thermal_core_post_peak_stall_h": snapshot.get("thermal_core_post_peak_stall_h"),
        }
        blockers = post_peak_temporal_blockers(audit_row)
        output.append(
            {
                **audit_row,
                "thermal_core_points": snapshot.get("thermal_core_points"),
                "thermal_core_actual_temp_age_min": snapshot.get("thermal_core_actual_temp_age_min"),
                "thermal_core_freshness_status": snapshot.get("thermal_core_freshness_status"),
                "post_peak_temporal_safe": not blockers,
                "post_peak_temporal_blockers": blockers,
            }
        )
    return output


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    early_blocks = [
        row
        for row in rows
        if any(str(item).startswith("post_peak_too_early_local") for item in row.get("post_peak_temporal_blockers") or [])
    ]
    return {
        "cities": len(rows),
        "post_peak_temporal_safe": sum(1 for row in rows if row.get("post_peak_temporal_safe")),
        "blocked": sum(1 for row in rows if not row.get("post_peak_temporal_safe")),
        "early_local_blocks": len(early_blocks),
        "us_f_cities": sum(1 for row in rows if str(row.get("market_unit")) == "F" or str(row.get("icao") or "").startswith("K")),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Post-Peak Temporal Safety Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Cities checked: **{summary.get('cities')}**",
        f"- Temporal-safe for post-peak NO: **{summary.get('post_peak_temporal_safe')}**",
        f"- Blocked: **{summary.get('blocked')}**",
        f"- Early-local blocks: **{summary.get('early_local_blocks')}**",
        f"- US/F cities: **{summary.get('us_f_cities')}**",
        "",
        "| Safe | City | Date | Unit | Last local | Peak hour | Stall h | Class | Blockers |",
        "|---|---|---|---|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('post_peak_temporal_safe')} | {row.get('icao')} | {row.get('local_date')} | "
            f"{row.get('market_unit')} | {row.get('thermal_core_last_local')} | {row.get('thermal_core_peak_hour')} | "
            f"{row.get('thermal_core_post_peak_stall_h')} | {row.get('thermal_core_class')} | "
            f"{'; '.join(row.get('post_peak_temporal_blockers') or [])} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def build_payload(
    *,
    feature_log_jsonl: Path = DRY_RUN_FEATURE_LOG_JSONL,
    day_state_json: Path = DAY_STATE_JSON,
    source_backfill_json: Path = SOURCE_BACKFILL_JSON,
    current: datetime | None = None,
    max_feature_rows: int = DEFAULT_MAX_FEATURE_ROWS,
) -> Dict[str, Any]:
    rows = build_rows(
        feature_rows=read_recent_jsonl(feature_log_jsonl, max_rows=max_feature_rows),
        day_state_json=day_state_json,
        source_backfill_json=source_backfill_json,
        current=current,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "mode": "post_peak_temporal_safety_audit",
        "source_paths": {
            "feature_log": str(feature_log_jsonl),
            "day_state": str(day_state_json),
            "source_passport_backfill": str(source_backfill_json),
            "max_feature_rows": max_feature_rows,
        },
        "summary": summarize(rows),
        "rows": rows,
    }


def run_post_peak_temporal_safety_audit(
    *,
    feature_log_jsonl: Path = DRY_RUN_FEATURE_LOG_JSONL,
    day_state_json: Path = DAY_STATE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    max_rows = int(os.getenv("POLYMETEO_POST_PEAK_TEMPORAL_MAX_FEATURE_ROWS", str(DEFAULT_MAX_FEATURE_ROWS)))
    payload = build_payload(feature_log_jsonl=feature_log_jsonl, day_state_json=day_state_json, max_feature_rows=max_rows)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_post_peak_temporal_safety_audit()
    summary = payload.get("summary") or {}
    print(
        "post_peak_temporal_safety_audit "
        f"cities={summary.get('cities')} "
        f"safe={summary.get('post_peak_temporal_safe')} "
        f"early_blocks={summary.get('early_local_blocks')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
