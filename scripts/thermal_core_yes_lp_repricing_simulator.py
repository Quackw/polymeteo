#!/usr/bin/env python3
"""Build paper-only YES lag/repricing plans from thermal-core corridor rows.

This is deliberately not a settlement YES strategy.  It models the user's
"YES LP" idea as an intraday repricing trade: enter only if the printed/touched
bucket is still cheap, define a target exit, a stop, and a maximum hold time.
Read-only: no orders and no live flags.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
INPUT_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_yes_lp_repricing_simulator.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_yes_lp_repricing_simulator.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_yes_lp_repricing_simulator.csv"
PAPER_PLANS_JSONL = data_file("thermal_core_yes_lp_repricing_plans.jsonl")
STATE_JSON = data_file("thermal_core_yes_lp_repricing_simulator_state.json")

MIN_ENTRY_PRICE = 0.01
MAX_CONFIRMED_LAG_ENTRY = 0.35
MAX_PRINTED_BUCKET_MARKET_LAG_ENTRY = 0.35
MAX_TOUCH_ENTRY = 0.12
MAX_YES_LADDER_HOT_ENTRY = 0.55
MIN_FAST_WARM_60M_C_H = 3.0
MIN_TARGET_GAIN = 0.12
CONFIRMED_LAG_MAX_HOLD_MIN = 35
TOUCH_EXIT_MAX_HOLD_MIN = 45
YES_LADDER_HOT_MAX_HOLD_MIN = 60
DEFAULT_STAKE_USD = 1.0
YES_LP_LABELS = {"confirmed_bucket_lag", "printed_bucket_market_lag", "fast_warm_breakout", "yes_ladder_hot"}
PAPER_ENTRY_PERMISSIONS = {"paper_repricing_entry", "paper_touch_entry", "paper_ladder_entry"}
RECURRING_PAPER_STRATEGIES = {
    "yes_lp_confirmed_bucket_repricing",
    "yes_lp_printed_bucket_market_lag_repricing",
    "yes_lp_touch_repricing",
    "yes_lp_ladder_hot_repricing",
}
RECURRING_PLAN_SLOT_MINUTES = 30
RECURRING_PLAN_PRICE_BAND = 0.05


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


def append_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> list[Dict[str, Any]]:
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
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def rows_from_payload(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, Mapping)]
    return []


def normalize_side(value: Any) -> str:
    side = str(value or "").strip().upper()
    return side if side in {"YES", "NO"} else ""


def yes_entry_price(row: Mapping[str, Any]) -> Optional[float]:
    return safe_float(
        row.get("thermal_core_corridor_price"),
        safe_float(row.get("fresh_yes_price"), safe_float(row.get("yes_price"), safe_float(row.get("price")))),
    )


def same_bucket(left: Any, right: Any) -> bool:
    left_value = safe_float(left)
    right_value = safe_float(right)
    if left_value is None or right_value is None:
        return False
    return round(left_value) == round(right_value)


def parse_datetime(value: Any) -> Optional[datetime]:
    if value in (None, ""):
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def recurring_slot(value: Any, *, minutes: int = RECURRING_PLAN_SLOT_MINUTES) -> str:
    parsed = parse_datetime(value)
    if parsed is None:
        return ""
    minute = (parsed.minute // minutes) * minutes
    slotted = parsed.replace(minute=minute, second=0, microsecond=0)
    return slotted.isoformat()


def price_band(value: Any, *, band_size: float = RECURRING_PLAN_PRICE_BAND) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None or parsed < 0:
        return None
    return round(math.floor((parsed + 1e-12) / band_size) * band_size, 3)


def base_plan_key(row: Mapping[str, Any], strategy: str) -> str:
    return "|".join(
        [
            str(row.get("local_date") or ""),
            str(row.get("icao") or "").upper(),
            strategy,
            str(row.get("bucket_c") or ""),
            str(row.get("yes_token_id") or row.get("condition_id") or ""),
        ]
    )


def plan_key(row: Mapping[str, Any], strategy: str, *, generated_at_utc: str, price: Any) -> str:
    base_key = base_plan_key(row, strategy)
    if strategy not in RECURRING_PAPER_STRATEGIES:
        return base_key
    return "|".join(
        [
            base_key,
            recurring_slot(generated_at_utc),
            str(price_band(price)),
        ]
    )


def target_exit_price(entry: float, *, strategy: str) -> float:
    if strategy == "yes_lp_touch_repricing":
        return round(min(0.55, max(entry + MIN_TARGET_GAIN, entry * 2.5)), 3)
    if strategy == "yes_lp_ladder_hot_repricing":
        return round(min(0.80, max(entry + MIN_TARGET_GAIN, entry * 2.0)), 3)
    return round(min(0.80, max(entry + MIN_TARGET_GAIN, entry * 1.65)), 3)


def stop_price(entry: float) -> float:
    return round(max(MIN_ENTRY_PRICE, entry * 0.45), 3)


def classify_plan(row: Mapping[str, Any]) -> Dict[str, Any]:
    label = str(row.get("thermal_core_label") or "")
    side = normalize_side(row.get("side"))
    price = yes_entry_price(row)
    blockers = [str(item) for item in (row.get("thermal_core_corridor_blockers") or [])]
    decision = str(row.get("thermal_core_corridor_decision") or "")
    timing = str(row.get("opportunity_timing") or "")
    strategy = "not_yes_lp"
    permission = "ignore"
    reason = "not a YES LP repricing class"

    if side != "YES" or label not in YES_LP_LABELS:
        return {"strategy": strategy, "permission": permission, "reason": reason, "price": price}

    if label == "confirmed_bucket_lag":
        strategy = "yes_lp_confirmed_bucket_repricing"
    elif label == "printed_bucket_market_lag":
        strategy = "yes_lp_printed_bucket_market_lag_repricing"
    elif label == "fast_warm_breakout":
        strategy = "yes_lp_touch_repricing"
    else:
        strategy = "yes_lp_ladder_hot_repricing"
    permission = "watch_only"
    reason = "needs stronger repricing proof"
    hard_blockers = []
    for blocker in blockers:
        is_source_blocker = (
            blocker in {"thermal_source_conflict", "actual_temp_stale_for_live"}
            or blocker.startswith("actual_temp_stale_for_live")
        )
        is_quote_blocker = blocker.startswith("quote_not_ok")
        is_corridor_review_blocker = (
            blocker.startswith("model_spread_")
            or blocker.startswith("active_window_")
            or blocker.startswith("review_verdict_not_")
        )
        if is_source_blocker or is_quote_blocker:
            hard_blockers.append(blocker)
        elif label != "yes_ladder_hot" and is_corridor_review_blocker:
            hard_blockers.append(blocker)
    if price is None:
        reason = "quote_missing"
    elif hard_blockers:
        reason = f"hard_corridor_blockers:{'|'.join(hard_blockers[:4])}"
    elif price < MIN_ENTRY_PRICE:
        reason = f"too_late_or_below_tick:{price:.3f}<{MIN_ENTRY_PRICE:.3f}"
    elif label in {"confirmed_bucket_lag", "printed_bucket_market_lag"}:
        max_entry = (
            MAX_PRINTED_BUCKET_MARKET_LAG_ENTRY
            if label == "printed_bucket_market_lag"
            else MAX_CONFIRMED_LAG_ENTRY
        )
        if price > max_entry:
            reason = f"entry_too_expensive:{price:.3f}>{max_entry:.3f}"
        elif not same_bucket(row.get("bucket_c"), row.get("actual_market_bucket")):
            reason = "actual_bucket_not_printed"
        elif not same_bucket(row.get("bucket_c"), row.get("current_market_bucket")):
            reason = "current_bucket_not_target"
        elif label == "confirmed_bucket_lag" and "confirmed_lag_day_not_spent_enough" in blockers:
            reason = "day_not_spent_enough_for_yes_lp"
        elif label == "confirmed_bucket_lag" and "confirmed_lag_neighbor_not_overpriced" in blockers:
            reason = "neighbor_not_overpriced_for_repricing"
        else:
            permission = "paper_repricing_entry"
            reason = "printed bucket market lag is cheap enough for paper repricing plan"
    elif label == "fast_warm_breakout":
        warm60 = safe_float(row.get("thermal_core_warm_rate_60m_c_h"), 0.0) or 0.0
        if price > MAX_TOUCH_ENTRY:
            reason = f"entry_too_expensive:{price:.3f}>{MAX_TOUCH_ENTRY:.3f}"
        elif warm60 < MIN_FAST_WARM_60M_C_H:
            reason = f"warm_rate_too_low:{warm60:.2f}<{MIN_FAST_WARM_60M_C_H:.2f}"
        elif "post_peak_stall" in str(row.get("thermal_core_class") or ""):
            reason = "post_peak_stall_not_touch_setup"
        else:
            permission = "paper_touch_entry"
            reason = "fast warm next-bucket touch setup for paper repricing plan"
    elif label == "yes_ladder_hot":
        if price > MAX_YES_LADDER_HOT_ENTRY:
            reason = f"entry_too_expensive:{price:.3f}>{MAX_YES_LADDER_HOT_ENTRY:.3f}"
        elif not same_bucket(row.get("bucket_c"), row.get("actual_market_bucket")):
            reason = "actual_bucket_not_printed"
        elif not same_bucket(row.get("bucket_c"), row.get("current_market_bucket")):
            reason = "current_bucket_not_target"
        else:
            permission = "paper_ladder_entry"
            reason = "touched bucket YES ladder is cheap enough for paper repricing plan"

    if decision == "pass_live_corridor":
        reason = f"{reason}; live_corridor_would_pass_but_this_simulator_remains_paper"
    elif timing == "missed_repricing_too_late":
        permission = "missed_too_late"
        reason = "market already repriced below tradable floor"

    return {"strategy": strategy, "permission": permission, "reason": reason, "price": price}


def build_plan_row(row: Mapping[str, Any], *, generated_at_utc: str) -> Dict[str, Any]:
    verdict = classify_plan(row)
    price = verdict["price"]
    valid_entry_price = price is not None and price >= MIN_ENTRY_PRICE
    target = target_exit_price(price, strategy=verdict["strategy"]) if valid_entry_price else None
    stop = stop_price(price) if valid_entry_price else None
    if verdict["strategy"] == "yes_lp_touch_repricing":
        max_hold = TOUCH_EXIT_MAX_HOLD_MIN
    elif verdict["strategy"] == "yes_lp_ladder_hot_repricing":
        max_hold = YES_LADDER_HOT_MAX_HOLD_MIN
    else:
        max_hold = CONFIRMED_LAG_MAX_HOLD_MIN
    stake = DEFAULT_STAKE_USD
    shares = round(stake / price, 4) if valid_entry_price else None
    row_out = {
        "schema_version": 1,
        "timestamp_utc": generated_at_utc,
        "plan_key": plan_key(row, verdict["strategy"], generated_at_utc=generated_at_utc, price=price),
        "base_plan_key": base_plan_key(row, verdict["strategy"]),
        "entry_snapshot_slot_utc": recurring_slot(generated_at_utc),
        "entry_price_band": price_band(price),
        "mode": "thermal_core_yes_lp_repricing_plan",
        "real_polymarket_order_sent": False,
        "paper_only": True,
        "strategy": verdict["strategy"],
        "permission": verdict["permission"],
        "reason": verdict["reason"],
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city") or row.get("icao"),
        "local_date": row.get("local_date"),
        "thermal_core_label": row.get("thermal_core_label"),
        "side": "YES",
        "bucket_c": safe_float(row.get("bucket_c")),
        "market_unit": row.get("market_unit") or row.get("bucket_unit"),
        "entry_price": None if price is None else round(price, 6),
        "target_exit_price": target,
        "stop_price": stop,
        "max_hold_minutes": max_hold,
        "stake_usd": stake,
        "simulated_shares": shares,
        "exit_rule": (
            "exit_on_bucket_touch_or_price_jump"
            if verdict["strategy"] == "yes_lp_touch_repricing"
            else "exit_on_market_reprice_or_timeout_ladder"
            if verdict["strategy"] == "yes_lp_ladder_hot_repricing"
            else "exit_on_market_reprice_or_timeout"
        ),
        "actual_market_bucket": row.get("actual_market_bucket"),
        "current_market_bucket": row.get("current_market_bucket"),
        "upper_neighbor_yes": row.get("thermal_core_upper_neighbor_yes_probability"),
        "lower_neighbor_yes": row.get("thermal_core_lower_neighbor_yes_probability"),
        "warm60_c_h": row.get("thermal_core_warm_rate_60m_c_h"),
        "actual_temp_age_min": row.get("thermal_core_actual_temp_age_min"),
        "model_spread_c": row.get("model_spread_c"),
        "corridor_decision": row.get("thermal_core_corridor_decision"),
        "corridor_permission": row.get("thermal_core_corridor_permission"),
        "corridor_blockers": row.get("thermal_core_corridor_blockers") or [],
        "opportunity_timing": row.get("opportunity_timing"),
        "yes_token_id": row.get("yes_token_id"),
        "polymarket_url": row.get("polymarket_url"),
        "source": "thermal_core_yes_lp_repricing_simulator",
    }
    if valid_entry_price and target is not None:
        row_out["target_gain_pct"] = round(((target - price) / price) * 100.0, 2)
    return row_out


def load_state(path: Path = STATE_JSON) -> Dict[str, Any]:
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


def build_payload(
    *,
    input_json: Path = INPUT_JSON,
    generated_at_utc: Optional[str] = None,
    state: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    source = read_json(input_json, {})
    source_rows = rows_from_payload(source if isinstance(source, Mapping) else {})
    candidate_rows = [
        row
        for row in source_rows
        if normalize_side(row.get("side")) == "YES"
        and str(row.get("thermal_core_label") or "") in YES_LP_LABELS
    ]
    rows = [build_plan_row(row, generated_at_utc=generated) for row in candidate_rows]
    seen = {str(item) for item in (state or {}).get("plan_keys") or []}
    appendable = [
        row
        for row in rows
        if row.get("permission") in PAPER_ENTRY_PERMISSIONS
        and str(row.get("plan_key")) not in seen
    ]
    for row in appendable:
        seen.add(str(row.get("plan_key")))
    summary = {
        "source_rows": len(source_rows),
        "yes_lp_rows": len(rows),
        "new_paper_plans": len(appendable),
        "by_strategy": dict(Counter(str(row.get("strategy")) for row in rows)),
        "by_permission": dict(Counter(str(row.get("permission")) for row in rows)),
        "paper_entry_rows": sum(
            1 for row in rows if row.get("permission") in PAPER_ENTRY_PERMISSIONS
        ),
        "watch_only_rows": sum(1 for row in rows if row.get("permission") == "watch_only"),
        "missed_too_late": sum(1 for row in rows if row.get("permission") == "missed_too_late"),
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_yes_lp_repricing_simulator",
        "read_only": True,
        "source_paths": {"thermal_core_live_corridor": str(input_json)},
        "policy": {
            "min_entry_price": MIN_ENTRY_PRICE,
            "max_confirmed_lag_entry": MAX_CONFIRMED_LAG_ENTRY,
            "max_printed_bucket_market_lag_entry": MAX_PRINTED_BUCKET_MARKET_LAG_ENTRY,
            "max_touch_entry": MAX_TOUCH_ENTRY,
            "max_yes_ladder_hot_entry": MAX_YES_LADDER_HOT_ENTRY,
            "min_fast_warm_60m_c_h": MIN_FAST_WARM_60M_C_H,
            "confirmed_lag_max_hold_min": CONFIRMED_LAG_MAX_HOLD_MIN,
            "touch_exit_max_hold_min": TOUCH_EXIT_MAX_HOLD_MIN,
            "yes_ladder_hot_max_hold_min": YES_LADDER_HOT_MAX_HOLD_MIN,
            "default_stake_usd": DEFAULT_STAKE_USD,
        },
        "summary": summary,
        "rows": rows,
        "appendable_paper_plans": appendable,
        "state_after": {"plan_keys": sorted(seen)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core YES LP Repricing Simulator",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **paper-only YES LP/repricing simulator**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- YES LP rows: **{summary.get('yes_lp_rows')}**",
        f"- New paper plans: **{summary.get('new_paper_plans')}**",
        f"- By strategy: `{summary.get('by_strategy')}`",
        f"- By permission: `{summary.get('by_permission')}`",
        "",
        "| Permission | Strategy | City | Bucket | Entry | Target | Stop | Hold | Reason |",
        "|---|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('permission')} | {row.get('strategy')} | {row.get('city')} / {row.get('icao')} | "
            f"{row.get('bucket_c')} {row.get('market_unit') or ''} | {row.get('entry_price')} | "
            f"{row.get('target_exit_price')} | {row.get('stop_price')} | {row.get('max_hold_minutes')} | "
            f"{row.get('reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(
    payload: Mapping[str, Any],
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    paper_plans_jsonl: Path = PAPER_PLANS_JSONL,
    state_json: Path = STATE_JSON,
    append: bool = True,
) -> None:
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") or [],
        [
            "permission",
            "strategy",
            "icao",
            "city",
            "local_date",
            "bucket_c",
            "market_unit",
            "entry_price",
            "target_exit_price",
            "stop_price",
            "max_hold_minutes",
            "target_gain_pct",
            "reason",
            "corridor_decision",
            "opportunity_timing",
        ],
    )
    if append:
        append_jsonl(paper_plans_jsonl, payload.get("appendable_paper_plans") or [])
        save_state(payload.get("state_after") or {}, path=state_json)


def run_thermal_core_yes_lp_repricing_simulator(
    *,
    input_json: Path = INPUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    paper_plans_jsonl: Path = PAPER_PLANS_JSONL,
    state_json: Path = STATE_JSON,
    append: bool = True,
) -> Dict[str, Any]:
    state = load_state(state_json)
    payload = build_payload(input_json=input_json, state=state)
    persist_payload(
        payload,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        paper_plans_jsonl=paper_plans_jsonl,
        state_json=state_json,
        append=append,
    )
    return payload


def main() -> int:
    payload = run_thermal_core_yes_lp_repricing_simulator()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_yes_lp_repricing_simulator "
        f"rows={summary.get('yes_lp_rows')} "
        f"new_plans={summary.get('new_paper_plans')} "
        f"paper_entries={summary.get('paper_entry_rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
