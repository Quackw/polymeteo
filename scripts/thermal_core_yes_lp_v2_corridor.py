#!/usr/bin/env python3
"""Gate YES-LP v2 shadow entries before they reach the isolated ledger.

This is a paper-only research corridor.  It does not place orders, does not
touch live flags, and does not write to the legacy YES-LP ledger.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from scripts.thermal_core_yes_lp_v2_shadow_lab import (  # noqa: E402
    RESEARCH_BAND_VERDICTS,
    SOURCE_ENTRY_PERMISSIONS,
    price_band,
    research_band_map,
    row_entry_band,
    rows_from_payload,
    safe_float,
)


REPORT_DIR = BASE_DIR / "reports" / "analysis"
SIMULATOR_JSON = REPORT_DIR / "thermal_core_yes_lp_repricing_simulator.json"
SUBTYPE_AUDIT_JSON = REPORT_DIR / "thermal_core_yes_lp_subtype_audit.json"
V2_PLANS_JSONL = data_file("thermal_core_yes_lp_v2_shadow_lab_plans.jsonl")
OUTPUT_JSON = REPORT_DIR / "thermal_core_yes_lp_v2_corridor.json"
OUTPUT_MD = REPORT_DIR / "thermal_core_yes_lp_v2_corridor.md"
OUTPUT_CSV = REPORT_DIR / "thermal_core_yes_lp_v2_corridor.csv"

ALLOWED_LADDER_HOT_BANDS = {0.45, 0.50}
PAUSED_STRATEGIES = {"yes_lp_printed_bucket_market_lag_repricing"}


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


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def token_for(row: Mapping[str, Any]) -> str:
    return str(row.get("yes_token_id") or row.get("token_id") or row.get("condition_id") or "").strip()


def source_plan_key(row: Mapping[str, Any]) -> str:
    return str(row.get("plan_key") or row.get("source_plan_key") or "")


def dedupe_key(row: Mapping[str, Any]) -> tuple[str, str, str, str]:
    bucket = safe_float(row.get("bucket_c"))
    bucket_key = "" if bucket is None else str(int(round(bucket)))
    return (
        str(row.get("local_date") or ""),
        str(row.get("icao") or "").upper(),
        bucket_key,
        token_for(row),
    )


def existing_v2_keys(rows: Iterable[Mapping[str, Any]]) -> set[tuple[str, str, str, str]]:
    keys: set[tuple[str, str, str, str]] = set()
    for row in rows:
        key = dedupe_key(row)
        if key[0] and key[1] and key[2]:
            keys.add(key)
    return keys


def classify_corridor_row(
    row: Mapping[str, Any],
    *,
    band: Optional[Mapping[str, Any]],
    v2_keys: set[tuple[str, str, str, str]],
) -> tuple[str, str, list[str]]:
    blockers: list[str] = []
    strategy = str(row.get("strategy") or "")
    band_value = row_entry_band(row)
    source_permission = str(row.get("permission") or "")

    if band is None:
        blockers.append("not_research_candidate_band")
    if source_permission == "deduped_cross_lane":
        blockers.append("source_cross_lane_duplicate")
    elif source_permission not in SOURCE_ENTRY_PERMISSIONS:
        blockers.append(f"source_permission_not_allowed:{source_permission or 'missing'}")
    if safe_float(row.get("entry_price")) is None:
        blockers.append("entry_quote_missing")
    if strategy in PAUSED_STRATEGIES:
        blockers.append("paused_negative_v2_pnl")
    if strategy != "yes_lp_ladder_hot_repricing":
        blockers.append("strategy_not_enabled_for_v2_corridor")
    elif band_value not in ALLOWED_LADDER_HOT_BANDS:
        blockers.append(f"ladder_hot_band_not_enabled:{band_value}")
    key = dedupe_key(row)
    if key in v2_keys:
        blockers.append("duplicate_existing_v2_plan")

    if blockers:
        return "block_v2_shadow", "; ".join(blockers), blockers
    return "pass_v2_shadow", "ladder_hot candidate band passed v2 research corridor", []


def build_corridor_row(
    row: Mapping[str, Any],
    *,
    band: Optional[Mapping[str, Any]],
    v2_keys: set[tuple[str, str, str, str]],
    generated_at_utc: str,
) -> dict[str, Any]:
    decision, reason, blockers = classify_corridor_row(row, band=band, v2_keys=v2_keys)
    return {
        "schema_version": 1,
        "timestamp_utc": generated_at_utc,
        "source_plan_key": source_plan_key(row),
        "v2_corridor_decision": decision,
        "v2_corridor_reason": reason,
        "v2_corridor_blockers": blockers,
        "paper_only": True,
        "orders_placed": False,
        "live_flags_changed": False,
        "legacy_yes_lp_ledger_touched": False,
        "strategy": row.get("strategy"),
        "promotion_class": row.get("promotion_class"),
        "source_yes_lp_permission": row.get("permission"),
        "source_yes_lp_reason": row.get("reason"),
        "research_band_verdict": None if band is None else band.get("band_verdict"),
        "research_band_reason": None if band is None else band.get("band_reason"),
        "research_band_closed": None if band is None else band.get("closed"),
        "research_band_win_rate_closed": None if band is None else band.get("win_rate_closed"),
        "research_band_paper_pnl_usd": None if band is None else band.get("paper_pnl_usd"),
        "research_band_median_return_pct": None if band is None else band.get("median_return_pct"),
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city") or row.get("icao"),
        "local_date": row.get("local_date"),
        "bucket_c": row.get("bucket_c"),
        "entry_price_band": row_entry_band(row),
        "entry_price": row.get("entry_price"),
        "target_exit_price": row.get("target_exit_price"),
        "stop_price": row.get("stop_price"),
        "max_hold_minutes": row.get("max_hold_minutes"),
        "entry_snapshot_slot_utc": row.get("entry_snapshot_slot_utc"),
        "yes_token_id": token_for(row),
        "dedupe_key": "|".join(dedupe_key(row)),
        "corridor_decision": row.get("corridor_decision"),
        "corridor_permission": row.get("corridor_permission"),
        "opportunity_timing": row.get("opportunity_timing"),
        "polymarket_url": row.get("polymarket_url"),
    }


def build_payload(
    *,
    simulator_json: Path = SIMULATOR_JSON,
    subtype_audit_json: Path = SUBTYPE_AUDIT_JSON,
    v2_plans_jsonl: Path = V2_PLANS_JSONL,
    generated_at_utc: Optional[str] = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    simulator_payload = read_json(simulator_json, {})
    audit_payload = read_json(subtype_audit_json, {})
    source_rows = rows_from_payload(simulator_payload)
    bands = research_band_map(audit_payload)
    v2_keys = existing_v2_keys(read_jsonl(v2_plans_jsonl))
    rows = []
    for row in source_rows:
        strategy = str(row.get("strategy") or "")
        band_value = row_entry_band(row)
        band = bands.get((strategy, band_value)) if band_value is not None else None
        rows.append(build_corridor_row(row, band=band, v2_keys=v2_keys, generated_at_utc=generated))

    pass_rows = [row for row in rows if row.get("v2_corridor_decision") == "pass_v2_shadow"]
    summary = {
        "source_rows": len(source_rows),
        "research_candidate_bands": len(bands),
        "pass_v2_shadow": len(pass_rows),
        "block_v2_shadow": len(rows) - len(pass_rows),
        "by_strategy": dict(Counter(str(row.get("strategy") or "unknown") for row in rows)),
        "by_decision": dict(Counter(str(row.get("v2_corridor_decision") or "unknown") for row in rows)),
        "by_blocker": dict(Counter(blocker for row in rows for blocker in row.get("v2_corridor_blockers") or [])),
        "existing_v2_dedupe_keys": len(v2_keys),
        "orders_placed": False,
        "live_flags_changed": False,
        "legacy_yes_lp_ledger_touched": False,
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_yes_lp_v2_corridor",
        "paper_only": True,
        "read_only": True,
        "source_paths": {
            "thermal_core_yes_lp_repricing_simulator": str(simulator_json),
            "thermal_core_yes_lp_subtype_audit": str(subtype_audit_json),
            "thermal_core_yes_lp_v2_shadow_lab_plans": str(v2_plans_jsonl),
        },
        "policy": {
            "allowed_ladder_hot_bands": sorted(ALLOWED_LADDER_HOT_BANDS),
            "paused_strategies": sorted(PAUSED_STRATEGIES),
            "research_band_verdicts": sorted(RESEARCH_BAND_VERDICTS),
            "dedupe_scope": "one v2 plan per local_date/icao/bucket/token",
            "orders_placed": False,
            "live_flags_changed": False,
            "legacy_yes_lp_ledger_touched": False,
        },
        "summary": summary,
        "rows": rows,
        "pass_rows": pass_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core YES-LP v2 Corridor",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **paper-only v2 research corridor**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Source rows: **{summary.get('source_rows')}**",
        f"- Pass v2 shadow: **{summary.get('pass_v2_shadow')}**",
        f"- Block v2 shadow: **{summary.get('block_v2_shadow')}**",
        f"- By strategy: `{summary.get('by_strategy')}`",
        f"- By blocker: `{summary.get('by_blocker')}`",
        "",
        "| Decision | Strategy | City | Bucket | Band | Entry | Target | Reason |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('v2_corridor_decision')} | {row.get('strategy')} | {row.get('city')} / {row.get('icao')} | "
            f"{row.get('bucket_c')} | {row.get('entry_price_band')} | {row.get('entry_price')} | "
            f"{row.get('target_exit_price')} | {row.get('v2_corridor_reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(
    payload: Mapping[str, Any],
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> None:
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") if isinstance(payload.get("rows"), list) else [],
        [
            "v2_corridor_decision",
            "strategy",
            "promotion_class",
            "source_yes_lp_permission",
            "research_band_verdict",
            "research_band_closed",
            "research_band_win_rate_closed",
            "research_band_paper_pnl_usd",
            "research_band_median_return_pct",
            "icao",
            "city",
            "local_date",
            "bucket_c",
            "entry_price_band",
            "entry_price",
            "target_exit_price",
            "stop_price",
            "max_hold_minutes",
            "dedupe_key",
            "v2_corridor_reason",
            "source_plan_key",
        ],
    )


def run_thermal_core_yes_lp_v2_corridor(
    *,
    simulator_json: Path = SIMULATOR_JSON,
    subtype_audit_json: Path = SUBTYPE_AUDIT_JSON,
    v2_plans_jsonl: Path = V2_PLANS_JSONL,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        simulator_json=simulator_json,
        subtype_audit_json=subtype_audit_json,
        v2_plans_jsonl=v2_plans_jsonl,
    )
    persist_payload(payload, output_json=output_json, output_md=output_md, output_csv=output_csv)
    return payload


def main() -> int:
    payload = run_thermal_core_yes_lp_v2_corridor()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_yes_lp_v2_corridor "
        f"pass={summary.get('pass_v2_shadow')} "
        f"block={summary.get('block_v2_shadow')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
