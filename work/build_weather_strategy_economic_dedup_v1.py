#!/usr/bin/env python3
"""Build a deterministic cross-strategy weather economic-risk dedup report."""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "weather_strategy_economic_dedup_report_v1"
CONTRACT_SCHEMA = "weather_strategy_economic_dedup_contract_v1"
SAFETY = {
    "paper_only": True, "shadow_only": True, "decision_influence": False,
    "monetary_permission": False, "orders_sent": False, "telegram_sent": False,
    "live_changed": False, "risk_changed": False,
}


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid required JSON: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def rows(value: Any) -> Iterable[Mapping[str, Any]]:
    if isinstance(value, Mapping):
        return [row for row in value.values() if isinstance(row, Mapping)]
    if isinstance(value, list):
        return [row for row in value if isinstance(row, Mapping)]
    return []


def risk_row(strategy: str, row: Mapping[str, Any], *, entry_at: Any, cost: Any, official: Mapping[str, Any] | None = None):
    station = str(row.get("station") or "").upper()
    local_date = str(row.get("local_date") or "")
    token = str(row.get("token_id") or row.get("target_token_id") or "")
    total = number(cost)
    if not station or not local_date or not token or total is None or total <= 0 or not entry_at:
        return None
    official = official if isinstance(official, Mapping) else {}
    status = str(official.get("status") or "")
    pnl = number(official.get("pnl_after_entry_costs_usd"))
    if pnl is None:
        pnl = number(official.get("realized_pnl_usd"))
    if pnl is None:
        pnl = number(official.get("hold_pnl_after_entry_costs_usd"))
    return {
        "strategy_id": strategy,
        "risk_identity": f"{station}|{local_date}|{token}",
        "station": station,
        "local_date": local_date,
        "token_id": token,
        "entry_at_utc": str(entry_at),
        "entry_total_cost_usd": total,
        "official_status": "CLOSED_OFFICIAL" if status in {"PROVEN", "CLOSED_OFFICIAL"} else "PENDING_OFFICIAL",
        "official_pnl_usd": pnl if status in {"PROVEN", "CLOSED_OFFICIAL"} else None,
    }


def extract_cycle4(strategy: str, state: Mapping[str, Any]):
    result = []
    for container in (state.get("active_positions"), state.get("closed_positions")):
        for row in rows(container):
            item = risk_row(
                strategy, row, entry_at=row.get("entry_at_utc"), cost=row.get("entry_total_cost_usd"),
                official=row.get("official_settlement"),
            )
            if item:
                result.append(item)
    return result


def chosen_policy(opportunity: Mapping[str, Any], precedence: list[str]):
    policies = opportunity.get("execution_policies") or {}
    for name in precedence:
        policy = policies.get(name) or {}
        if policy.get("status") == "FILLED":
            return name, policy
    return None, None


def extract_opportunities(strategy: str, state: Mapping[str, Any], precedence: list[str]):
    result = []
    for row in rows(state.get("opportunities")):
        policy_name, policy = chosen_policy(row, precedence)
        if not policy:
            continue
        hold = (policy.get("exit_lanes") or {}).get("HOLD_OFFICIAL") or {}
        item = risk_row(
            strategy, row, entry_at=policy.get("entered_at_utc"), cost=policy.get("entry_total_cost_usd"), official=hold,
        )
        if item:
            item["selected_execution_policy"] = policy_name
            result.append(item)
    return result


def extract_positions(strategy: str, state: Mapping[str, Any]):
    result = []
    for row in rows(state.get("positions")):
        item = risk_row(
            strategy, row, entry_at=row.get("entry_at_utc"),
            cost=row.get("entry_total_cost_usd"), official=row.get("official_settlement"),
        )
        if item:
            result.append(item)
    return result


def extract_lag_receiver(strategy: str, state: Mapping[str, Any]):
    result = []
    for row in rows(state.get("opportunities")):
        execution = row.get("execution") or {}
        official = execution.get("official_settlement") or {}
        normalized_official = {
            "status": "CLOSED_OFFICIAL" if official.get("status") == "PROVEN" else "PENDING_OFFICIAL_SETTLEMENT",
            "realized_pnl_usd": official.get("pnl_usd"),
        }
        item = risk_row(
            strategy, row, entry_at=row.get("signal_at_utc"),
            cost=execution.get("entry_total_cost_usd"), official=normalized_official,
        )
        if item:
            result.append(item)
    return result


def extract_early_inertia(strategy: str, state: Mapping[str, Any], grid: str):
    result = []
    for timeline in rows(state.get("timelines")):
        receipt = (timeline.get("grid_receipts") or {}).get(grid)
        if not isinstance(receipt, Mapping):
            continue
        execution = receipt.get("execution_receipt") or {}
        synthetic = {**dict(receipt), "token_id": execution.get("token_id")}
        official = {
            "status": receipt.get("official_status"),
            "realized_pnl_usd": receipt.get("official_pnl_usd"),
        }
        item = risk_row(
            strategy, synthetic, entry_at=receipt.get("signal_at_utc"),
            cost=execution.get("entry_total_cost_usd"), official=official,
        )
        if item:
            result.append(item)
    return result


def pnl_summary(selected):
    closed = [row for row in selected if row["official_status"] == "CLOSED_OFFICIAL" and row["official_pnl_usd"] is not None]
    pnls = [float(row["official_pnl_usd"]) for row in closed]
    largest = max([value for value in pnls if value > 0], default=0.0)
    return {
        "selected_economic_risks": len(selected),
        "invested_capital_usd": round(sum(float(row["entry_total_cost_usd"]) for row in selected), 8),
        "official_closed": len(closed),
        "official_pending": len(selected) - len(closed),
        "official_pnl_usd": round(sum(pnls), 8),
        "largest_positive_case_usd": round(largest, 8),
        "official_pnl_without_largest_positive_case_usd": round(sum(pnls) - largest, 8),
    }


def build(contract: Mapping[str, Any], states: Mapping[str, Mapping[str, Any]], *, reference: datetime):
    if contract.get("schema_version") != CONTRACT_SCHEMA or contract.get("safety") != SAFETY:
        raise ValueError("economic dedup contract mismatch")
    precedence = list(contract.get("execution_policy_precedence") or [])
    extracted = []
    source_status = []
    for index, source in enumerate(contract.get("sources") or []):
        strategy, kind = str(source["strategy_id"]), str(source["kind"])
        state = states.get(strategy)
        if state is None:
            if source.get("optional") is True:
                source_status.append({"strategy_id": strategy, "status": "OPTIONAL_NOT_ACTIVATED"})
                continue
            raise ValueError(f"required strategy state missing: {strategy}")
        if (state.get("safety") or {}).get("paper_only") is not True:
            raise ValueError(f"strategy safety mismatch: {strategy}")
        if kind == "cycle4":
            found = extract_cycle4(strategy, state)
        elif kind == "opportunities":
            found = extract_opportunities(strategy, state, precedence)
        elif kind == "positions":
            found = extract_positions(strategy, state)
        elif kind == "early_inertia":
            found = extract_early_inertia(strategy, state, str(source.get("grid") or ""))
        elif kind == "lag_receiver":
            found = extract_lag_receiver(strategy, state)
        else:
            raise ValueError(f"unsupported strategy source kind: {kind}")
        for row in found:
            row["source_precedence"] = index
        extracted.extend(found)
        source_status.append({"strategy_id": strategy, "status": "PROCESSED", "economic_rows": len(found)})
    by_risk = defaultdict(list)
    by_strategy = defaultdict(list)
    for row in extracted:
        by_risk[row["risk_identity"]].append(row)
        by_strategy[row["strategy_id"]].append(row)
    strategy_selected = {}
    strategy_internal_alternatives = {}
    for strategy, group in by_strategy.items():
        grouped = defaultdict(list)
        for row in group:
            grouped[row["risk_identity"]].append(row)
        selected_rows = []
        excluded = 0
        for alternatives in grouped.values():
            ordered = sorted(alternatives, key=lambda row: (row["entry_at_utc"], row["source_precedence"]))
            selected_rows.append(ordered[0])
            excluded += len(ordered) - 1
        strategy_selected[strategy] = selected_rows
        strategy_internal_alternatives[strategy] = excluded
    cross_by_risk = defaultdict(list)
    for selected_rows in strategy_selected.values():
        for row in selected_rows:
            cross_by_risk[row["risk_identity"]].append(row)
    selected, overlap_groups = [], []
    for identity, group in sorted(cross_by_risk.items()):
        ordered = sorted(group, key=lambda row: (row["entry_at_utc"], row["source_precedence"], row["strategy_id"]))
        owner = dict(ordered[0])
        selected.append(owner)
        if len(ordered) > 1:
            overlap_groups.append({
                "risk_identity": identity,
                "economic_owner_strategy_id": owner["strategy_id"],
                "excluded_alternative_rows": [row["strategy_id"] for row in ordered[1:]],
            })
    return {
        "schema_version": SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "dedup_policy": contract["dedup_policy"],
        "source_status": source_status,
        "strategy_lines": {
            strategy: {**pnl_summary(group), "internally_excluded_alternative_rows": strategy_internal_alternatives[strategy]}
            for strategy, group in sorted(strategy_selected.items())
        },
        "deduplicated_official_hold": pnl_summary(selected),
        "overlap": {
            "physical_risk_groups": len(cross_by_risk),
            "groups_with_cross_strategy_overlap": len(overlap_groups),
            "excluded_alternative_rows": sum(len(row["excluded_alternative_rows"]) for row in overlap_groups),
            "groups": overlap_groups,
        },
        "aggregation_contract": {
            "official_hold_only_for_cross_strategy_pnl": True,
            "realized_paper_tp_and_open_mark_excluded": True,
            "strategies_remain_visible_separately": True,
        },
        "safety": dict(SAFETY),
    }


def atomic_json(path: Path, value: Mapping[str, Any]):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/weather_strategy_economic_dedup_v1.json")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/weather_strategy_economic_dedup_v1/latest.json")
    args = parser.parse_args()
    contract = read_json(args.contract)
    states = {}
    for source in contract.get("sources") or []:
        path = ROOT / str(source["path"])
        if not path.exists() and source.get("optional") is True:
            continue
        states[str(source["strategy_id"])] = read_json(path)
    report = build(contract, states, reference=datetime.now(timezone.utc))
    atomic_json(args.output, report)
    print(json.dumps({"deduplicated_official_hold": report["deduplicated_official_hold"], "overlap": report["overlap"], **SAFETY}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
