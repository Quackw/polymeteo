#!/usr/bin/env python3
"""Isolated YES-LP v2 shadow lab for audited candidate entry bands.

This script does not place orders and does not append to the legacy YES-LP
ledger.  It reuses the current YES-LP simulator rows, but only admits bands
that the subtype audit marked as research candidates.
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


REPORT_DIR = BASE_DIR / "reports" / "analysis"
SIMULATOR_JSON = REPORT_DIR / "thermal_core_yes_lp_repricing_simulator.json"
SUBTYPE_AUDIT_JSON = REPORT_DIR / "thermal_core_yes_lp_subtype_audit.json"
V2_CORRIDOR_JSON = REPORT_DIR / "thermal_core_yes_lp_v2_corridor.json"
OUTPUT_JSON = REPORT_DIR / "thermal_core_yes_lp_v2_shadow_lab.json"
OUTPUT_MD = REPORT_DIR / "thermal_core_yes_lp_v2_shadow_lab.md"
OUTPUT_CSV = REPORT_DIR / "thermal_core_yes_lp_v2_shadow_lab.csv"
V2_PLANS_JSONL = data_file("thermal_core_yes_lp_v2_shadow_lab_plans.jsonl")
STATE_JSON = data_file("thermal_core_yes_lp_v2_shadow_lab_state.json")

RESEARCH_BAND_VERDICTS = {"research_candidate_band", "tiny_sample_watch"}
SOURCE_ENTRY_PERMISSIONS = {
    "paper_repricing_entry",
    "paper_touch_entry",
    "paper_ladder_entry",
    "frozen_subtype",
}
ENTRY_BAND_SIZE = 0.05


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


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def append_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    rows = [dict(row) for row in rows]
    if not rows:
        return []
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return rows


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "n/a", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def rows_from_payload(payload: Any, key: str = "rows") -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get(key), list):
        return [row for row in payload[key] if isinstance(row, Mapping)]
    return []


def price_band(value: Any, *, band_size: float = ENTRY_BAND_SIZE) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None or parsed < 0:
        return None
    return round(math.floor((parsed + 1e-12) / band_size) * band_size, 3)


def row_entry_band(row: Mapping[str, Any]) -> Optional[float]:
    existing = safe_float(row.get("entry_price_band"))
    if existing is not None:
        return round(existing, 3)
    return price_band(row.get("entry_price"))


def research_band_map(payload: Any) -> dict[tuple[str, float], Mapping[str, Any]]:
    candidates = rows_from_payload(payload, key="research_candidate_bands")
    if not candidates:
        candidates = [
            row
            for row in rows_from_payload(payload, key="bands")
            if str(row.get("band_verdict") or "") in RESEARCH_BAND_VERDICTS
        ]
    output: dict[tuple[str, float], Mapping[str, Any]] = {}
    for row in candidates:
        strategy = str(row.get("strategy") or "")
        band = safe_float(row.get("entry_price_band"))
        verdict = str(row.get("band_verdict") or "")
        if not strategy or band is None or verdict not in RESEARCH_BAND_VERDICTS:
            continue
        output[(strategy, round(band, 3))] = row
    return output


def corridor_map(payload: Any) -> dict[str, Mapping[str, Any]]:
    rows = rows_from_payload(payload)
    return {
        str(row.get("source_plan_key") or ""): row
        for row in rows
        if row.get("source_plan_key")
    }


def load_state(path: Path = STATE_JSON) -> dict[str, Any]:
    payload = read_json(path, {})
    if not isinstance(payload, Mapping):
        return {"plan_keys": []}
    return {"plan_keys": list(payload.get("plan_keys") or [])}


def save_state(state: Mapping[str, Any], path: Path = STATE_JSON) -> None:
    write_json(
        path,
        {
            "updated_at_utc": now_utc(),
            "plan_keys": sorted({str(item) for item in state.get("plan_keys") or []}),
        },
    )


def v2_plan_key(row: Mapping[str, Any]) -> str:
    source_key = str(row.get("plan_key") or row.get("base_plan_key") or "")
    return f"yes_lp_v2_shadow_lab|{source_key}"


def classify_v2_row(row: Mapping[str, Any], band: Optional[Mapping[str, Any]]) -> tuple[str, str]:
    if band is None:
        return "skip_not_research_band", "entry band is not in subtype-audit research candidates"
    source_permission = str(row.get("permission") or "")
    if source_permission == "deduped_cross_lane":
        return "skip_cross_lane_duplicate", "source YES-LP row duplicates printed-bucket early lane"
    if source_permission not in SOURCE_ENTRY_PERMISSIONS:
        return "skip_source_permission", f"source permission is not eligible for v2: {source_permission}"
    if safe_float(row.get("entry_price")) is None:
        return "skip_quote_missing", "source row has no entry price"
    return "v2_shadow_entry", "research candidate band admitted into isolated YES-LP v2 shadow lab"


def build_lab_row(
    row: Mapping[str, Any],
    *,
    band: Optional[Mapping[str, Any]],
    corridor: Optional[Mapping[str, Any]] = None,
    generated_at_utc: str,
) -> dict[str, Any]:
    v2_permission, v2_reason = classify_v2_row(row, band)
    if corridor is not None and corridor.get("v2_corridor_decision") != "pass_v2_shadow":
        v2_permission = "corridor_blocked"
        v2_reason = str(corridor.get("v2_corridor_reason") or "blocked by YES-LP v2 corridor")
    source_plan_key = str(row.get("plan_key") or "")
    out = {
        "schema_version": 1,
        "timestamp_utc": generated_at_utc,
        "plan_key": v2_plan_key(row),
        "source_plan_key": source_plan_key,
        "source_base_plan_key": row.get("base_plan_key"),
        "mode": "thermal_core_yes_lp_v2_shadow_plan",
        "source": "thermal_core_yes_lp_v2_shadow_lab",
        "source_yes_lp_report": "thermal_core_yes_lp_repricing_simulator",
        "paper_only": True,
        "v2_shadow_lab": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "requires_exit_proof": True,
        "hold_to_settlement_allowed": False,
        "never_hold_to_settlement": True,
        "permission": v2_permission,
        "reason": v2_reason,
        "source_yes_lp_permission": row.get("permission"),
        "source_yes_lp_reason": row.get("reason"),
        "v2_corridor_decision": None if corridor is None else corridor.get("v2_corridor_decision"),
        "v2_corridor_reason": None if corridor is None else corridor.get("v2_corridor_reason"),
        "v2_corridor_blockers": [] if corridor is None else corridor.get("v2_corridor_blockers") or [],
        "strategy": row.get("strategy"),
        "promotion_class": row.get("promotion_class"),
        "entry_policy": row.get("entry_policy"),
        "evidence_lane": "yes_lp_v2_shadow_lab",
        "source_evidence_lane": row.get("evidence_lane"),
        "research_band_verdict": None if band is None else band.get("band_verdict"),
        "research_band_reason": None if band is None else band.get("band_reason"),
        "research_band_closed": None if band is None else safe_int(band.get("closed")),
        "research_band_win_rate_closed": None if band is None else band.get("win_rate_closed"),
        "research_band_paper_pnl_usd": None if band is None else band.get("paper_pnl_usd"),
        "research_band_median_return_pct": None if band is None else band.get("median_return_pct"),
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city") or row.get("icao"),
        "local_date": row.get("local_date"),
        "side": "YES",
        "bucket_c": row.get("bucket_c"),
        "market_unit": row.get("market_unit"),
        "entry_snapshot_slot_utc": row.get("entry_snapshot_slot_utc"),
        "entry_price_band": row_entry_band(row),
        "entry_price": row.get("entry_price"),
        "target_exit_price": row.get("target_exit_price"),
        "stop_price": row.get("stop_price"),
        "max_hold_minutes": row.get("max_hold_minutes"),
        "stake_usd": row.get("stake_usd"),
        "simulated_shares": row.get("simulated_shares"),
        "exit_rule": row.get("exit_rule"),
        "target_gain_pct": row.get("target_gain_pct"),
        "actual_market_bucket": row.get("actual_market_bucket"),
        "current_market_bucket": row.get("current_market_bucket"),
        "warm60_c_h": row.get("warm60_c_h"),
        "corridor_decision": row.get("corridor_decision"),
        "corridor_permission": row.get("corridor_permission"),
        "corridor_blockers": row.get("corridor_blockers") or [],
        "opportunity_timing": row.get("opportunity_timing"),
        "yes_token_id": row.get("yes_token_id"),
        "polymarket_url": row.get("polymarket_url"),
    }
    return out


def build_payload(
    *,
    simulator_json: Path = SIMULATOR_JSON,
    subtype_audit_json: Path = SUBTYPE_AUDIT_JSON,
    v2_corridor_json: Optional[Path] = V2_CORRIDOR_JSON,
    generated_at_utc: Optional[str] = None,
    state: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    simulator_payload = read_json(simulator_json, {})
    audit_payload = read_json(subtype_audit_json, {})
    corridor_payload = read_json(v2_corridor_json, {}) if v2_corridor_json is not None else {}
    source_rows = rows_from_payload(simulator_payload)
    bands = research_band_map(audit_payload)
    corridors = corridor_map(corridor_payload)
    corridor_enabled = bool(corridors)

    rows = []
    for row in source_rows:
        strategy = str(row.get("strategy") or "")
        band_value = row_entry_band(row)
        band = bands.get((strategy, band_value)) if band_value is not None else None
        corridor = None
        if corridor_enabled:
            corridor = corridors.get(str(row.get("plan_key") or "")) or {
                "v2_corridor_decision": "block_v2_shadow",
                "v2_corridor_reason": "missing from YES-LP v2 corridor",
                "v2_corridor_blockers": ["missing_v2_corridor_row"],
            }
        rows.append(build_lab_row(row, band=band, corridor=corridor, generated_at_utc=generated))

    seen = {str(item) for item in (state or {}).get("plan_keys") or []}
    appendable = [
        row
        for row in rows
        if row.get("permission") == "v2_shadow_entry" and str(row.get("plan_key")) not in seen
    ]
    for row in appendable:
        seen.add(str(row.get("plan_key")))

    matched_rows = [row for row in rows if row.get("research_band_verdict") in RESEARCH_BAND_VERDICTS]
    summary = {
        "source_rows": len(source_rows),
        "research_candidate_bands": len(bands),
        "matched_candidate_band_rows": len(matched_rows),
        "v2_shadow_entries": sum(1 for row in rows if row.get("permission") == "v2_shadow_entry"),
        "new_v2_shadow_plans": len(appendable),
        "by_strategy": dict(Counter(str(row.get("strategy") or "unknown") for row in rows)),
        "by_permission": dict(Counter(str(row.get("permission") or "unknown") for row in rows)),
        "orders_placed": False,
        "live_flags_changed": False,
        "legacy_yes_lp_ledger_touched": False,
        "v2_corridor_enabled": corridor_enabled,
        "v2_corridor_pass_rows": sum(1 for row in rows if row.get("v2_corridor_decision") == "pass_v2_shadow"),
        "v2_corridor_blocked_rows": sum(1 for row in rows if row.get("permission") == "corridor_blocked"),
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_yes_lp_v2_shadow_lab",
        "read_only": False,
        "paper_only": True,
        "source_paths": {
            "thermal_core_yes_lp_repricing_simulator": str(simulator_json),
            "thermal_core_yes_lp_subtype_audit": str(subtype_audit_json),
            "thermal_core_yes_lp_v2_corridor": str(v2_corridor_json) if v2_corridor_json is not None else None,
            "thermal_core_yes_lp_v2_shadow_lab_plans": str(V2_PLANS_JSONL),
        },
        "policy": {
            "research_band_verdicts": sorted(RESEARCH_BAND_VERDICTS),
            "source_entry_permissions": sorted(SOURCE_ENTRY_PERMISSIONS),
            "orders_placed": False,
            "live_flags_changed": False,
            "legacy_yes_lp_ledger_touched": False,
            "v2_corridor_required_when_present": True,
        },
        "summary": summary,
        "research_candidate_bands": list(bands.values()),
        "rows": rows,
        "appendable_v2_shadow_plans": appendable,
        "state_after": {"plan_keys": sorted(seen)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core YES-LP v2 Shadow Lab",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **isolated paper-only YES-LP v2 shadow lab**. No orders, no live flags, no legacy ledger writes.",
        "",
        "## Summary",
        "",
        f"- Source rows: **{summary.get('source_rows')}**",
        f"- Research candidate bands: **{summary.get('research_candidate_bands')}**",
        f"- Matched candidate-band rows: **{summary.get('matched_candidate_band_rows')}**",
        f"- v2 shadow entries: **{summary.get('v2_shadow_entries')}**",
        f"- New v2 plans: **{summary.get('new_v2_shadow_plans')}**",
        f"- By permission: `{summary.get('by_permission')}`",
        "",
        "## Candidate Bands",
        "",
        "| Verdict | Strategy | Band | Closed | W/L/P | Win rate | PnL | Median return |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    candidates = payload.get("research_candidate_bands") if isinstance(payload.get("research_candidate_bands"), list) else []
    if not candidates:
        lines.append("| - | - | - | - | - | - | - | - |")
    for row in candidates:
        win_rate = row.get("win_rate_closed")
        lines.append(
            f"| {row.get('band_verdict')} | {row.get('strategy')} | {row.get('entry_price_band')} | "
            f"{row.get('closed')} | {row.get('wins')}/{row.get('losses_or_flat')}/{row.get('pending')} | "
            f"{'' if win_rate is None else round(float(win_rate) * 100, 1)} | "
            f"{row.get('paper_pnl_usd')} | {row.get('median_return_pct')} |"
        )
    lines.extend(
        [
            "",
            "## Current Rows",
            "",
            "| Permission | Source permission | Strategy | City | Bucket | Band | Entry | Target | Reason |",
            "|---|---|---|---|---:|---:|---:|---:|---|",
        ]
    )
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('permission')} | {row.get('source_yes_lp_permission')} | {row.get('strategy')} | "
            f"{row.get('city')} / {row.get('icao')} | {row.get('bucket_c')} | {row.get('entry_price_band')} | "
            f"{row.get('entry_price')} | {row.get('target_exit_price')} | {row.get('reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(
    payload: Mapping[str, Any],
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    v2_plans_jsonl: Path = V2_PLANS_JSONL,
    state_json: Path = STATE_JSON,
    append: bool = True,
) -> None:
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") if isinstance(payload.get("rows"), list) else [],
        [
            "permission",
            "source_yes_lp_permission",
            "strategy",
            "research_band_verdict",
            "research_band_closed",
            "research_band_win_rate_closed",
            "research_band_paper_pnl_usd",
            "research_band_median_return_pct",
            "v2_corridor_decision",
            "v2_corridor_reason",
            "icao",
            "city",
            "local_date",
            "bucket_c",
            "entry_price_band",
            "entry_price",
            "target_exit_price",
            "stop_price",
            "max_hold_minutes",
            "source_plan_key",
            "plan_key",
            "reason",
        ],
    )
    if append:
        append_jsonl(v2_plans_jsonl, payload.get("appendable_v2_shadow_plans") or [])
        save_state(payload.get("state_after") or {}, path=state_json)


def run_thermal_core_yes_lp_v2_shadow_lab(
    *,
    simulator_json: Path = SIMULATOR_JSON,
    subtype_audit_json: Path = SUBTYPE_AUDIT_JSON,
    v2_corridor_json: Optional[Path] = V2_CORRIDOR_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    v2_plans_jsonl: Path = V2_PLANS_JSONL,
    state_json: Path = STATE_JSON,
    append: bool = True,
) -> dict[str, Any]:
    state = load_state(state_json)
    payload = build_payload(
        simulator_json=simulator_json,
        subtype_audit_json=subtype_audit_json,
        v2_corridor_json=v2_corridor_json,
        state=state,
    )
    persist_payload(
        payload,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        v2_plans_jsonl=v2_plans_jsonl,
        state_json=state_json,
        append=append,
    )
    return payload


def main() -> int:
    payload = run_thermal_core_yes_lp_v2_shadow_lab()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_yes_lp_v2_shadow_lab "
        f"candidate_bands={summary.get('research_candidate_bands')} "
        f"v2_entries={summary.get('v2_shadow_entries')} "
        f"new_plans={summary.get('new_v2_shadow_plans')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
