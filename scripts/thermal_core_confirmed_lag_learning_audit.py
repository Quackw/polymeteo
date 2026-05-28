#!/usr/bin/env python3
"""Record confirmed-bucket-lag learning observations across all cities.

This is paper/shadow learning only.  It never places orders and never changes
live flags.  The goal is to make the strategy learn from every current
confirmed-lag row: clean core candidates, source-repair watches, hard excludes,
and blocked near-misses.
"""

from __future__ import annotations

import csv
import hashlib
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
from scripts.thermal_core_yes_lp_repricing_simulator import (  # noqa: E402
    CONFIRMED_LAG_V2_CITY_WHITELIST,
    confirmed_lag_static_admission_rule,
)


REPORT_DIR = BASE_DIR / "reports" / "analysis"
LIVE_CORRIDOR_JSON = REPORT_DIR / "thermal_core_live_corridor.json"
CANDIDATE_GENERATOR_JSON = REPORT_DIR / "thermal_core_candidate_generator.json"
REPRICING_SIMULATOR_JSON = REPORT_DIR / "thermal_core_yes_lp_repricing_simulator.json"
SUBTYPE_AUDIT_JSON = REPORT_DIR / "thermal_core_yes_lp_subtype_audit.json"
OUTPUT_JSON = REPORT_DIR / "thermal_core_confirmed_lag_learning_audit.json"
OUTPUT_MD = REPORT_DIR / "thermal_core_confirmed_lag_learning_audit.md"
OUTPUT_CSV = REPORT_DIR / "thermal_core_confirmed_lag_learning_audit.csv"
LEDGER_JSONL = data_file("thermal_core_confirmed_lag_learning_observations.jsonl")
STATE_JSON = data_file("thermal_core_confirmed_lag_learning_state.json")

SCHEMA_VERSION = 1
PRICE_BAND_SIZE = 0.05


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


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def append_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    output = [dict(row) for row in rows]
    if not output:
        return []
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in output:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return output


def rows_from_payload(payload: Any) -> list[Mapping[str, Any]]:
    rows = payload.get("rows") if isinstance(payload, Mapping) else None
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—", "n/a"):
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


def price_band(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None or parsed < 0:
        return None
    return round(math.floor((parsed + 1e-12) / PRICE_BAND_SIZE) * PRICE_BAND_SIZE, 3)


def bucket_token(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return str(value or "").strip()
    if abs(parsed - round(parsed)) < 1e-9:
        return str(int(round(parsed)))
    return f"{parsed:.1f}"


def normalize_side(value: Any) -> str:
    side = str(value or "").strip().upper()
    return side if side in {"YES", "NO"} else ""


def confirmed_lag_price(row: Mapping[str, Any]) -> Optional[float]:
    return safe_float(
        row.get("thermal_core_corridor_price"),
        safe_float(
            row.get("candidate_yes_price"),
            safe_float(row.get("candidate_side_price"), safe_float(row.get("fresh_yes_price"), safe_float(row.get("price")))),
        ),
    )


def latest_by_key(rows: Sequence[Mapping[str, Any]], *keys: str) -> dict[str, Mapping[str, Any]]:
    output: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        key = "|".join(str(row.get(item) or "").upper() for item in keys)
        if key.strip("|"):
            output[key] = row
    return output


def city_tiers_by_icao(path: Path) -> dict[str, Mapping[str, Any]]:
    payload = read_json(path, {})
    rows = payload.get("confirmed_lag_city_tiers") if isinstance(payload, Mapping) else None
    if not isinstance(rows, list):
        return {}
    return {
        str(row.get("icao") or "").upper(): row
        for row in rows
        if isinstance(row, Mapping) and row.get("icao")
    }


def lane_for_rule(rule: Mapping[str, Any]) -> str:
    tier = str(rule.get("city_tier") or "")
    allowed = bool(rule.get("v2_paper_allowed"))
    if allowed or tier == "v2_whitelist":
        return "v2_forward_paper"
    if tier in {"source_repair_watch", "probation_watch"}:
        return "source_repair_watch"
    if tier in {"hard_exclude", "tiny_negative_exclude"}:
        return "hard_exclude_evidence_only"
    return "collect_watch_only"


def learning_pressure(row: Mapping[str, Any], sim_row: Optional[Mapping[str, Any]]) -> str:
    permission = str((sim_row or {}).get("permission") or "")
    reason = str((sim_row or {}).get("reason") or "")
    blockers = [str(item) for item in (row.get("thermal_core_corridor_blockers") or [])]
    price = confirmed_lag_price(row)
    if permission in {"paper_repricing_entry", "paper_touch_entry", "paper_ladder_entry"}:
        return "paper_entry_candidate"
    if permission == "missed_too_late" or "missed_repricing" in reason:
        return "missed_repricing_learning"
    if any("review_verdict_not_confirmed_lag" in item for item in blockers):
        return "review_gate_learning"
    if any("active_window" in item for item in blockers):
        return "active_window_learning"
    if any("day_not_spent" in item for item in blockers):
        return "day_spent_gate_learning"
    if any("neighbor_not_overpriced" in item for item in blockers):
        return "neighbor_overprice_gate_learning"
    if price is not None and price > 0.35:
        return "price_cap_learning"
    return "background_confirmed_lag_learning"


def observation_key(row: Mapping[str, Any], sim_row: Optional[Mapping[str, Any]], *, generated_at_utc: str) -> str:
    slot = generated_at_utc[:13]
    payload = "|".join(
        [
            slot,
            str(row.get("local_date") or ""),
            str(row.get("icao") or "").upper(),
            bucket_token(row.get("bucket_c")),
            str(row.get("yes_token_id") or row.get("token_id") or ""),
            str(price_band(confirmed_lag_price(row))),
            str((sim_row or {}).get("permission") or ""),
            str((sim_row or {}).get("reason") or row.get("thermal_core_corridor_decision") or "")[:160],
        ]
    )
    digest = hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]
    return f"confirmed_lag_learning|{payload}|{digest}"


def fingerprint(row: Mapping[str, Any], sim_row: Optional[Mapping[str, Any]]) -> str:
    payload = {
        "permission": (sim_row or {}).get("permission"),
        "reason": (sim_row or {}).get("reason"),
        "price": price_band(row.get("thermal_core_corridor_price")),
        "actual_market_bucket": row.get("actual_market_bucket"),
        "current_market_bucket": row.get("current_market_bucket"),
        "blockers": row.get("thermal_core_corridor_blockers") or [],
    }
    return hashlib.sha1(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def merged_row(live_row: Optional[Mapping[str, Any]], sim_row: Optional[Mapping[str, Any]]) -> dict[str, Any]:
    live = dict(live_row or {})
    sim = dict(sim_row or {})
    merged = dict(sim)
    merged.update({key: value for key, value in live.items() if value not in (None, "")})
    if "thermal_core_corridor_price" not in merged and sim.get("entry_price") is not None:
        merged["thermal_core_corridor_price"] = sim.get("entry_price")
    if "thermal_core_corridor_blockers" not in merged and sim.get("corridor_blockers") is not None:
        merged["thermal_core_corridor_blockers"] = sim.get("corridor_blockers")
    if "thermal_core_corridor_decision" not in merged and sim.get("corridor_decision") is not None:
        merged["thermal_core_corridor_decision"] = sim.get("corridor_decision")
    merged["thermal_core_label"] = "confirmed_bucket_lag"
    merged["side"] = "YES"
    return merged


def build_observation(
    row: Mapping[str, Any],
    *,
    sim_row: Optional[Mapping[str, Any]],
    city_rule: Mapping[str, Any],
    generated_at_utc: str,
) -> dict[str, Any]:
    icao = str(row.get("icao") or "").upper()
    lane = lane_for_rule(city_rule)
    price = confirmed_lag_price(row)
    return {
        "schema_version": SCHEMA_VERSION,
        "mode": "thermal_core_confirmed_lag_learning",
        "generated_at_utc": generated_at_utc,
        "observation_key": observation_key(row, sim_row, generated_at_utc=generated_at_utc),
        "fingerprint": fingerprint(row, sim_row),
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "paper_only": True,
        "strategy": "confirmed_bucket_lag",
        "learning_class": "THERMAL_CORE_confirmed_bucket_lag",
        "learning_lane": lane,
        "counts_toward_core_strategy_pnl": lane == "v2_forward_paper",
        "collection_mode": "paper_only" if lane == "v2_forward_paper" else "watch_only",
        "city_tier": city_rule.get("city_tier"),
        "v2_paper_allowed": bool(city_rule.get("v2_paper_allowed")),
        "station_settlement_status": city_rule.get("station_settlement_status"),
        "re_admission_requirement": city_rule.get("re_admission_requirement"),
        "learning_pressure": learning_pressure(row, sim_row),
        "source_permission": (sim_row or {}).get("permission"),
        "source_reason": (sim_row or {}).get("reason") or row.get("thermal_core_corridor_decision"),
        "icao": icao,
        "city": row.get("city") or icao,
        "local_date": row.get("local_date"),
        "side": normalize_side(row.get("side")) or "YES",
        "bucket_c": safe_float(row.get("bucket_c")),
        "market_unit": row.get("market_unit") or row.get("bucket_unit"),
        "yes_token_id": row.get("yes_token_id") or row.get("token_id"),
        "entry_price": None if price is None else round(price, 6),
        "entry_price_band": price_band(price),
        "actual_market_bucket": row.get("actual_market_bucket"),
        "current_market_bucket": row.get("current_market_bucket"),
        "upper_neighbor_yes": row.get("thermal_core_upper_neighbor_yes_probability"),
        "lower_neighbor_yes": row.get("thermal_core_lower_neighbor_yes_probability"),
        "day_spent_ratio": row.get("thermal_core_day_spent_ratio"),
        "remaining_gain_c": row.get("thermal_core_remaining_gain_c"),
        "warm60_c_h": row.get("thermal_core_warm_rate_60m_c_h"),
        "actual_temp_age_min": row.get("thermal_core_actual_temp_age_min"),
        "corridor_decision": row.get("thermal_core_corridor_decision"),
        "corridor_permission": row.get("thermal_core_corridor_permission"),
        "corridor_blockers": row.get("thermal_core_corridor_blockers") or [],
        "opportunity_timing": row.get("opportunity_timing"),
        "polymarket_url": row.get("polymarket_url"),
        "source": "thermal_core_confirmed_lag_learning_audit",
    }


def load_seen(path: Path) -> set[str]:
    payload = read_json(path, {})
    if not isinstance(payload, Mapping):
        return set()
    return {str(item) for item in payload.get("seen_observation_keys") or []}


def save_seen(path: Path, seen: Iterable[str]) -> None:
    write_json(path, {"updated_at_utc": now_utc(), "seen_observation_keys": sorted(set(seen))})


def build_payload(
    *,
    live_corridor_json: Path = LIVE_CORRIDOR_JSON,
    candidate_generator_json: Path = CANDIDATE_GENERATOR_JSON,
    repricing_simulator_json: Path = REPRICING_SIMULATOR_JSON,
    subtype_audit_json: Path = SUBTYPE_AUDIT_JSON,
    state_json: Path = STATE_JSON,
    generated_at_utc: Optional[str] = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    live_payload = read_json(live_corridor_json, {})
    candidate_payload = read_json(candidate_generator_json, {})
    simulator_payload = read_json(repricing_simulator_json, {})
    candidate_rows = [
        row
        for row in rows_from_payload(candidate_payload)
        if str(row.get("thermal_core_label") or "") == "confirmed_bucket_lag"
        and normalize_side(row.get("side")) == "YES"
    ]
    live_rows = [
        row
        for row in rows_from_payload(live_payload)
        if str(row.get("thermal_core_label") or "") == "confirmed_bucket_lag"
        and normalize_side(row.get("side")) == "YES"
    ]
    sim_rows = [
        row
        for row in rows_from_payload(simulator_payload)
        if str(row.get("strategy") or "") == "yes_lp_confirmed_bucket_repricing"
    ]
    candidate_by_key = latest_by_key(candidate_rows, "local_date", "icao", "bucket_c", "yes_token_id")
    live_by_key = latest_by_key(live_rows, "local_date", "icao", "bucket_c", "yes_token_id")
    sim_by_key = latest_by_key(sim_rows, "local_date", "icao", "bucket_c", "yes_token_id")
    city_tiers = city_tiers_by_icao(subtype_audit_json)
    observations: list[dict[str, Any]] = []
    all_keys = sorted(set(candidate_by_key) | set(live_by_key) | set(sim_by_key))
    for key in all_keys:
        row = merged_row(candidate_by_key.get(key) or live_by_key.get(key), sim_by_key.get(key))
        icao = str(row.get("icao") or "").upper()
        rule = city_tiers.get(icao) or confirmed_lag_static_admission_rule(icao)
        observations.append(
            build_observation(
                row,
                sim_row=sim_by_key.get(key),
                city_rule=rule,
                generated_at_utc=generated,
            )
        )
    seen = load_seen(state_json)
    appendable = [row for row in observations if str(row.get("observation_key")) not in seen]
    for row in appendable:
        seen.add(str(row.get("observation_key")))
    by_lane = Counter(str(row.get("learning_lane") or "unknown") for row in observations)
    by_pressure = Counter(str(row.get("learning_pressure") or "unknown") for row in observations)
    by_permission = Counter(str(row.get("source_permission") or "missing") for row in observations)
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": generated,
        "mode": "thermal_core_confirmed_lag_learning_audit",
        "read_only": True,
        "policy": {
            "orders_placed": False,
            "live_flags_changed": False,
            "cities_scope": "all_confirmed_bucket_lag_cities",
            "core_cities": sorted(CONFIRMED_LAG_V2_CITY_WHITELIST),
        },
        "source_paths": {
            "thermal_core_live_corridor": str(live_corridor_json),
            "thermal_core_candidate_generator": str(candidate_generator_json),
            "thermal_core_yes_lp_repricing_simulator": str(repricing_simulator_json),
            "thermal_core_yes_lp_subtype_audit": str(subtype_audit_json),
            "learning_ledger": str(LEDGER_JSONL),
        },
        "summary": {
            "candidate_confirmed_lag_rows": len(candidate_rows),
            "live_confirmed_lag_rows": len(live_rows),
            "simulator_confirmed_lag_rows": len(sim_rows),
            "observations": len(observations),
            "appendable_observations": len(appendable),
            "by_learning_lane": dict(by_lane),
            "by_learning_pressure": dict(by_pressure),
            "by_source_permission": dict(by_permission),
            "core_learning_rows": by_lane.get("v2_forward_paper", 0),
            "non_core_learning_rows": len(observations) - by_lane.get("v2_forward_paper", 0),
        },
        "rows": observations,
        "appendable_observations": appendable,
        "state_after": {"seen_observation_keys": sorted(seen)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Confirmed-Lag Learning Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only learning audit**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Observations: **{summary.get('observations')}**",
        f"- New ledger rows: **{summary.get('appendable_observations')}**",
        f"- By lane: `{summary.get('by_learning_lane')}`",
        f"- By pressure: `{summary.get('by_learning_pressure')}`",
        f"- By permission: `{summary.get('by_source_permission')}`",
        "",
        "| Lane | Pressure | Permission | City | Bucket | Entry | Reason |",
        "|---|---|---|---|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('learning_lane')} | {row.get('learning_pressure')} | {row.get('source_permission')} | "
            f"{row.get('city')} / {row.get('icao')} | {row.get('bucket_c')} | {row.get('entry_price')} | "
            f"{row.get('source_reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_confirmed_lag_learning_audit(
    *,
    live_corridor_json: Path = LIVE_CORRIDOR_JSON,
    candidate_generator_json: Path = CANDIDATE_GENERATOR_JSON,
    repricing_simulator_json: Path = REPRICING_SIMULATOR_JSON,
    subtype_audit_json: Path = SUBTYPE_AUDIT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    ledger_jsonl: Path = LEDGER_JSONL,
    state_json: Path = STATE_JSON,
    append: bool = True,
) -> dict[str, Any]:
    payload = build_payload(
        live_corridor_json=live_corridor_json,
        candidate_generator_json=candidate_generator_json,
        repricing_simulator_json=repricing_simulator_json,
        subtype_audit_json=subtype_audit_json,
        state_json=state_json,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") if isinstance(payload.get("rows"), list) else [],
        [
            "learning_lane",
            "learning_pressure",
            "counts_toward_core_strategy_pnl",
            "source_permission",
            "icao",
            "city",
            "local_date",
            "bucket_c",
            "entry_price",
            "entry_price_band",
            "city_tier",
            "station_settlement_status",
            "corridor_decision",
            "opportunity_timing",
            "source_reason",
        ],
    )
    if append:
        append_jsonl(ledger_jsonl, payload.get("appendable_observations") or [])
        save_seen(state_json, (payload.get("state_after") or {}).get("seen_observation_keys") or [])
    return payload


def main() -> int:
    payload = run_thermal_core_confirmed_lag_learning_audit()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_confirmed_lag_learning_audit "
        f"observations={summary.get('observations')} "
        f"new={summary.get('appendable_observations')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
