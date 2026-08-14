#!/usr/bin/env python3
"""Report three forward-only portfolio repairs without changing entries.

The observer separates cheap convex tickets from reached-bucket core entries,
tracks upper-bucket chases against the settlement-authorized high-water, and
publishes one compact daily/cycle report.  It consumes only the canonical
weather-reprice laboratory state.  Existing positions are never rewritten and
the output never grants monetary permission.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
STATE_SCHEMA = "weather_portfolio_repair_shadow_state_v1"
REPORT_SCHEMA = "weather_portfolio_repair_shadow_report_v1"
LAB_STATE_SCHEMA = "weather_reprice_strategy_lab_state_v1"
CHEAP_MAX_PRICE = 0.05
MIN_OFFICIAL_CLOSES = 20
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "monetary_permission": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def parse_time(value: Any) -> datetime | None:
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if result.tzinfo is None:
        return None
    return result.astimezone(timezone.utc)


def read_json(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(text)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    atomic_text(path, json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def _unsigned_state(state: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in state.items() if key != "state_integrity_sha256"}


def seal_state(state: Mapping[str, Any]) -> dict[str, Any]:
    sealed = _unsigned_state(state)
    sealed["state_integrity_sha256"] = digest(sealed)
    return sealed


def validate_state(state: Mapping[str, Any]) -> dict[str, Any]:
    if state.get("schema_version") != STATE_SCHEMA or state.get("safety") != SAFETY:
        raise ValueError("portfolio repair state contract mismatch")
    if state.get("state_integrity_sha256") != digest(_unsigned_state(state)):
        raise ValueError("portfolio repair state integrity mismatch")
    if parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("portfolio repair activation boundary invalid")
    return dict(state)


def validate_lab_state(lab: Mapping[str, Any]) -> None:
    if lab.get("schema_version") != LAB_STATE_SCHEMA:
        raise ValueError("weather reprice laboratory state schema mismatch")
    safety = lab.get("safety") or {}
    for key in ("paper_only", "shadow_only"):
        if safety.get(key) is not True:
            raise ValueError(f"weather reprice laboratory safety mismatch: {key}")
    for key in ("orders_sent", "telegram_sent", "live_changed", "risk_changed"):
        if safety.get(key) is not False:
            raise ValueError(f"weather reprice laboratory safety mismatch: {key}")
    if not isinstance(lab.get("active_positions"), Mapping):
        raise ValueError("weather reprice active positions missing")
    if not isinstance(lab.get("closed_positions"), Mapping):
        raise ValueError("weather reprice closed positions missing")


def initialize_state(lab: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    validate_lab_state(lab)
    baseline_groups = sorted({
        str(row.get("entry_group_id") or "")
        for row in _hold_rows(lab)
        if str(row.get("entry_group_id") or "")
    })
    return seal_state({
        "schema_version": STATE_SCHEMA,
        "activation_boundary_utc": reference.isoformat(),
        "baseline_entry_group_ids_sha256": digest(baseline_groups),
        "baseline_entry_group_count": len(baseline_groups),
        "contract": {
            "cheap_lottery_max_entry_average_ask": CHEAP_MAX_PRICE,
            "one_hold_row_per_entry_group": True,
            "pre_activation_entries_excluded": True,
            "settlement_authorized_high_water_only": True,
            "existing_positions_unchanged": True,
            "minimum_official_closes_for_review": MIN_OFFICIAL_CLOSES,
        },
        "updated_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    })


def _hold_rows(lab: Mapping[str, Any]) -> list[dict[str, Any]]:
    positions: list[Mapping[str, Any]] = []
    for key in ("active_positions", "closed_positions"):
        positions.extend(
            row for row in (lab.get(key) or {}).values() if isinstance(row, Mapping)
        )
    selected: dict[str, dict[str, Any]] = {}
    for raw in positions:
        if raw.get("exit_policy") != "HOLD_OFFICIAL":
            continue
        group = str(raw.get("entry_group_id") or "")
        if not group:
            continue
        row = dict(raw)
        prior = selected.get(group)
        if prior is None or str(row.get("position_id") or "") < str(prior.get("position_id") or ""):
            selected[group] = row
    return sorted(
        selected.values(),
        key=lambda row: (str(row.get("entry_at_utc") or ""), str(row.get("entry_group_id") or "")),
    )


def _official_pnl(row: Mapping[str, Any]) -> float | None:
    receipt = row.get("official_settlement")
    if not isinstance(receipt, Mapping) or receipt.get("status") != "PROVEN":
        return None
    return number(receipt.get("hold_pnl_after_entry_costs_usd"))


def _interval(row: Mapping[str, Any]) -> tuple[float | None, float | None]:
    raw = row.get("bucket_interval_c") or {}
    return number(raw.get("low")), number(raw.get("high"))


def _high_water_geometry(row: Mapping[str, Any]) -> str:
    receipt = row.get("source_authority_receipt") or {}
    if receipt.get("verdict") != "GREEN":
        return "AUTHORITY_UNPROVEN"
    high_water = number(receipt.get("authorized_max_c"))
    low, high = _interval(row)
    if high_water is None or (low is None and high is None):
        return "GEOMETRY_UNPROVEN"
    if (low is None or high_water >= low - 1e-9) and (high is None or high_water < high - 1e-9):
        return "REACHED_BUCKET"
    if low is not None and high_water < low - 1e-9:
        return "UPPER_CHASE"
    if high is not None and high_water >= high - 1e-9:
        return "BELOW_HIGH_WATER"
    return "GEOMETRY_UNPROVEN"


def _segment(row: Mapping[str, Any]) -> str:
    price = number(row.get("entry_average_ask"))
    if price is not None and price <= CHEAP_MAX_PRICE + 1e-12:
        return "CONVEX_CHEAP"
    if row.get("side") == "YES" and _high_water_geometry(row) == "REACHED_BUCKET":
        return "CORE_REACHED"
    return "RESEARCH_OTHER"


def _mark_pnl(row: Mapping[str, Any], *, reference: datetime) -> float | None:
    if row.get("status") != "ACTIVE":
        return None
    receipt = row.get("last_proven_observation")
    if not isinstance(receipt, Mapping) or receipt.get("status") != "PROVEN":
        return None
    captured = parse_time(receipt.get("captured_at_utc"))
    if captured is None or captured > reference or (reference - captured).total_seconds() > 900:
        return None
    return number(receipt.get("exit_pnl_after_all_costs_usd"))


def _truth(rows: Iterable[Mapping[str, Any]], *, reference: datetime) -> dict[str, Any]:
    materialized = list(rows)
    pnls = [value for row in materialized if (value := _official_pnl(row)) is not None]
    marks = [value for row in materialized if (value := _mark_pnl(row, reference=reference)) is not None]
    largest_positive = max([value for value in pnls if value > 0.0], default=0.0)
    pending = len(materialized) - len(pnls)
    reasons: list[str] = []
    if len(pnls) < MIN_OFFICIAL_CLOSES:
        reasons.append("minimum_official_closes_not_reached")
    if pending:
        reasons.append("official_settlement_pending")
    if not pnls or sum(pnls) <= 0.0:
        reasons.append("official_pnl_not_positive")
    if pnls and sum(pnls) - largest_positive < 0.0:
        reasons.append("pnl_without_largest_positive_case_negative")
    return {
        "entries": len(materialized),
        "entry_capital_usd": round(sum(number(row.get("entry_total_cost_usd")) or 0.0 for row in materialized), 8),
        "active": sum(row.get("status") == "ACTIVE" for row in materialized),
        "official_closed": len(pnls),
        "official_pending": pending,
        "wins": sum(value > 0.0 for value in pnls),
        "losses": sum(value <= 0.0 for value in pnls),
        "official_pnl_usd": round(sum(pnls), 8),
        "largest_positive_case_usd": round(largest_positive, 8),
        "pnl_without_largest_positive_case_usd": round(sum(pnls) - largest_positive, 8),
        "fresh_marked_active": len(marks),
        "fresh_marked_active_pnl_usd": round(sum(marks), 8),
        "review_status": "REVIEWABLE" if not reasons else "COLLECTING",
        "review_reasons": reasons,
        "profit_proven": False,
        "decision_influence": False,
    }


def _invalidation_truth(rows: list[Mapping[str, Any]], *, reference: datetime) -> dict[str, Any]:
    candidates = [row for row in rows if _high_water_geometry(row) == "UPPER_CHASE"]
    triggered = [
        row for row in candidates
        if isinstance((row.get("causal_invalidation_shadow") or {}).get("first_trigger"), Mapping)
    ]
    executable = [
        row for row in triggered
        if isinstance((row.get("causal_invalidation_shadow") or {}).get("first_executable_exit"), Mapping)
    ]
    paired = [row for row in executable if _official_pnl(row) is not None]
    shadow_pnls = [
        number(row["causal_invalidation_shadow"]["first_executable_exit"].get("exit_pnl_after_all_costs_usd"))
        for row in executable
    ]
    shadow_pnls = [value for value in shadow_pnls if value is not None]
    paired_shadow = [
        number(row["causal_invalidation_shadow"]["first_executable_exit"].get("exit_pnl_after_all_costs_usd"))
        for row in paired
    ]
    paired_shadow = [value for value in paired_shadow if value is not None]
    paired_hold = [float(_official_pnl(row)) for row in paired]
    return {
        **_truth(candidates, reference=reference),
        "candidate_contract": "settlement_authorized_upper_chase_at_entry_v1",
        "timing_boundary_status": "COLLECTING_CAUSAL_INVALIDATION_RECEIPTS",
        "triggered_entry_groups": len(triggered),
        "executable_shadow_exits": len(executable),
        "officially_paired_shadow_exits": len(paired),
        "shadow_exit_pnl_usd": round(sum(shadow_pnls), 8),
        "paired_shadow_exit_pnl_usd": round(sum(paired_shadow), 8),
        "paired_official_hold_pnl_usd": round(sum(paired_hold), 8),
        "paired_shadow_minus_hold_pnl_usd": round(sum(paired_shadow) - sum(paired_hold), 8),
        "positions_were_not_closed_or_rewritten": True,
        "decision_influence": False,
    }


def _example(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "station": row.get("station"),
        "local_date": row.get("local_date"),
        "signal_family": row.get("signal_family"),
        "side": row.get("side"),
        "bucket_label": row.get("bucket_label"),
        "entry_at_utc": row.get("entry_at_utc"),
        "entry_average_ask": row.get("entry_average_ask"),
        "authorized_max_c": (row.get("source_authority_receipt") or {}).get("authorized_max_c"),
        "geometry": _high_water_geometry(row),
        "portfolio_segment": _segment(row),
        "official_pnl_usd": _official_pnl(row),
    }


def build_report(lab: Mapping[str, Any], state: Mapping[str, Any], *, reference: datetime) -> dict[str, Any]:
    validate_lab_state(lab)
    current = validate_state(state)
    boundary = parse_time(current["activation_boundary_utc"])
    assert boundary is not None
    rows = [
        row for row in _hold_rows(lab)
        if (entry := parse_time(row.get("entry_at_utc"))) is not None and entry > boundary
    ]
    cheap = [row for row in rows if _segment(row) == "CONVEX_CHEAP"]
    core = [row for row in rows if _segment(row) == "CORE_REACHED"]
    other = [row for row in rows if _segment(row) == "RESEARCH_OTHER"]
    upper = [row for row in rows if _high_water_geometry(row) == "UPPER_CHASE"]
    dates = sorted({str(row.get("local_date") or "") for row in rows} - {""})
    cycle_truth = {
        local_date: {
            "all_forward_entries": _truth([row for row in rows if row.get("local_date") == local_date], reference=reference),
            "cheap_lottery": _truth([row for row in cheap if row.get("local_date") == local_date], reference=reference),
            "core_reached": _truth([row for row in core if row.get("local_date") == local_date], reference=reference),
            "upper_chase": _truth([row for row in upper if row.get("local_date") == local_date], reference=reference),
        }
        for local_date in dates
    }
    return {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "activation_boundary_utc": current["activation_boundary_utc"],
        "current_lab_cycle_id": lab.get("current_cycle_id"),
        "source_lab_updated_at_utc": lab.get("updated_at_utc"),
        "forward_entry_groups": len(rows),
        "lines": {
            "CHEAP_LOTTERY_ISOLATION": {
                **_truth(cheap, reference=reference),
                "entry_rule": f"entry_average_ask <= {CHEAP_MAX_PRICE:.2f}",
                "portfolio_permission": "CONVEX_SHADOW_ONLY",
            },
            "LATE_HIGH_WATER_INVALIDATION": _invalidation_truth(rows, reference=reference),
            "CORE_CONVEX_PORTFOLIO_SPLIT": {
                "CORE_REACHED": _truth(core, reference=reference),
                "CONVEX_CHEAP": _truth(cheap, reference=reference),
                "RESEARCH_OTHER": _truth(other, reference=reference),
                "segments_are_mutually_exclusive": True,
                "raw_segments_are_not_additive_with_exit_policy_lanes": True,
                "decision_influence": False,
            },
        },
        "cycle_truth_by_local_date": cycle_truth,
        "examples": {
            "cheap_lottery": [_example(row) for row in cheap[-10:]],
            "upper_chase": [_example(row) for row in upper[-10:]],
            "core_reached": [_example(row) for row in core[-10:]],
        },
        "reporting_contract": {
            "always_show_all_three_lines": True,
            "show_official_pnl": True,
            "show_pending_count": True,
            "show_largest_positive_case": True,
            "show_pnl_without_largest_positive_case": True,
            "winner_selection_warning": True,
        },
        "notes": [
            "Every daily and cycle report keeps all three repair lines visible, including zero-entry rows.",
            "Cheap tickets are isolated, not declared bad or removed from research.",
            "Upper-chase invalidation remains a counterfactual shadow until paired official closes exist.",
            "Core and convex rows never grant paper or live permission from this observer.",
        ],
        "safety": dict(SAFETY),
    }


def render_markdown(report: Mapping[str, Any]) -> str:
    cheap = report["lines"]["CHEAP_LOTTERY_ISOLATION"]
    invalidation = report["lines"]["LATE_HIGH_WATER_INVALIDATION"]
    split = report["lines"]["CORE_CONVEX_PORTFOLIO_SPLIT"]
    lines = [
        "# Weather portfolio repair shadow v1",
        "",
        f"Generated: `{report['generated_at_utc']}`  ",
        f"Activation boundary: `{report['activation_boundary_utc']}`  ",
        f"Lab cycle: `{report.get('current_lab_cycle_id')}`",
        "",
        "| Line | Entries | Official closed | Pending | Official PnL | Without largest win | Status |",
        "|---|---:|---:|---:|---:|---:|---|",
        f"| CHEAP_LOTTERY_ISOLATION | {cheap['entries']} | {cheap['official_closed']} | {cheap['official_pending']} | ${cheap['official_pnl_usd']:.4f} | ${cheap['pnl_without_largest_positive_case_usd']:.4f} | {cheap['review_status']} |",
        f"| LATE_HIGH_WATER_INVALIDATION | {invalidation['entries']} | {invalidation['official_closed']} | {invalidation['official_pending']} | ${invalidation['official_pnl_usd']:.4f} | ${invalidation['pnl_without_largest_positive_case_usd']:.4f} | {invalidation['review_status']} |",
        f"| CORE_CONVEX_PORTFOLIO_SPLIT / CORE_REACHED | {split['CORE_REACHED']['entries']} | {split['CORE_REACHED']['official_closed']} | {split['CORE_REACHED']['official_pending']} | ${split['CORE_REACHED']['official_pnl_usd']:.4f} | ${split['CORE_REACHED']['pnl_without_largest_positive_case_usd']:.4f} | {split['CORE_REACHED']['review_status']} |",
        f"| CORE_CONVEX_PORTFOLIO_SPLIT / CONVEX_CHEAP | {split['CONVEX_CHEAP']['entries']} | {split['CONVEX_CHEAP']['official_closed']} | {split['CONVEX_CHEAP']['official_pending']} | ${split['CONVEX_CHEAP']['official_pnl_usd']:.4f} | ${split['CONVEX_CHEAP']['pnl_without_largest_positive_case_usd']:.4f} | {split['CONVEX_CHEAP']['review_status']} |",
        f"| CORE_CONVEX_PORTFOLIO_SPLIT / RESEARCH_OTHER | {split['RESEARCH_OTHER']['entries']} | {split['RESEARCH_OTHER']['official_closed']} | {split['RESEARCH_OTHER']['official_pending']} | ${split['RESEARCH_OTHER']['official_pnl_usd']:.4f} | ${split['RESEARCH_OTHER']['pnl_without_largest_positive_case_usd']:.4f} | {split['RESEARCH_OTHER']['review_status']} |",
        "",
        "These ledgers are paper/shadow comparisons. They are not additive with the five exit-policy lanes.",
        "No live, order, risk, or Telegram permission is produced.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--lab-state",
        type=Path,
        default=ROOT / "outputs/weather_reprice_strategy_lab_v1/state.json",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "outputs/weather_portfolio_repair_shadow_v1",
    )
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    lab = read_json(args.lab_state)
    state_path = args.output_dir / "state.json"
    if args.initialize:
        state = initialize_state(lab, reference=now)
        report = build_report(lab, state, reference=now)
        atomic_json(state_path, state)
        atomic_json(args.output_dir / "latest.json", report)
        atomic_text(args.output_dir / "latest.md", render_markdown(report))
        print(canonical({
            "initialized": True,
            "activation_boundary_utc": state["activation_boundary_utc"],
            "forward_entry_groups": report["forward_entry_groups"],
            **SAFETY,
        }))
        return 0
    state = validate_state(read_json(state_path))
    state = seal_state({
        **_unsigned_state(state),
        "updated_at_utc": now.isoformat(),
        "safety": dict(SAFETY),
    })
    report = build_report(lab, state, reference=now)
    atomic_json(state_path, state)
    atomic_json(args.output_dir / "latest.json", report)
    atomic_text(args.output_dir / "latest.md", render_markdown(report))
    print(canonical({
        "forward_entry_groups": report["forward_entry_groups"],
        "line_names": sorted(report["lines"]),
        **SAFETY,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
