#!/usr/bin/env python3
"""Build one read-only lifecycle board from frozen Polymeteo strategies."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_SCHEMA = "opportunity_lifecycle_contract_v1"
REPORT_SCHEMA = "opportunity_lifecycle_report_v1"
CONSUMER_ID = "opportunity_lifecycle_v1"
SAFETY = {
    "paper_only": True, "shadow_only": True, "decision_influence": False,
    "monetary_permission": False, "orders_sent": False, "telegram_sent": False,
    "live_changed": False, "risk_changed": False,
}


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid required JSON: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def file_sha256(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(f"{path.name}.incoming.{os.getpid()}")
    incoming.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def rows(value: Any) -> Iterable[Mapping[str, Any]]:
    if isinstance(value, Mapping):
        return (row for row in value.values() if isinstance(row, Mapping))
    if isinstance(value, list):
        return (row for row in value if isinstance(row, Mapping))
    return iter(())


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    contract = read_json(path)
    if contract.get("schema_version") != CONTRACT_SCHEMA or contract.get("consumer_id") != CONSUMER_ID:
        raise ValueError("opportunity lifecycle contract identity mismatch")
    if contract.get("safety") != SAFETY:
        raise ValueError("opportunity lifecycle safety mismatch")
    accounting = contract.get("accounting") or {}
    required_true = (
        "strategy_results_are_separate", "market_and_limit_are_alternatives",
        "full_position_and_split_position_are_alternatives",
        "official_settlement_realized_paper_tp_and_open_mark_are_separate",
        "cross_strategy_pnl_total_forbidden",
    )
    if accounting.get("economic_risk_identity") != "station|local_date|token_id" or not all(accounting.get(k) is True for k in required_true):
        raise ValueError("opportunity lifecycle accounting contract mismatch")
    return contract, digest(contract)


def _official_from_lanes(policy: Mapping[str, Any]) -> Mapping[str, Any] | None:
    lane = (policy.get("exit_lanes") or {}).get("HOLD_OFFICIAL") or {}
    return lane if lane else None


def _tp_view(policy: Mapping[str, Any]) -> dict[str, Any]:
    lanes = policy.get("exit_lanes") or {}
    result = {}
    for label in ("TP25", "TP50", "TP90"):
        lane = lanes.get(label) or {}
        result[label.lower()] = {
            "status": lane.get("status"),
            "realized_at_utc": lane.get("realized_at_utc") or lane.get("exited_at_utc"),
            "realized_pnl_usd": lane.get("realized_pnl_usd") or lane.get("pnl_after_costs_usd"),
        }
    return result


def _policy_view(name: str, policy: Mapping[str, Any]) -> dict[str, Any]:
    official = _official_from_lanes(policy)
    return {
        "policy_id": name,
        "status": policy.get("status"),
        "entry": {
            "at_utc": policy.get("entered_at_utc"),
            "average_price": policy.get("average_price"),
            "shares": policy.get("shares"),
            "cash_usd": policy.get("entry_cash_usd"),
            "fee_usd": policy.get("entry_fee_usd"),
            "total_cost_usd": policy.get("entry_total_cost_usd"),
            "book_hash": policy.get("book_hash"),
            "quote_captured_at_utc": policy.get("quote_captured_at_utc"),
            "reasons": list(policy.get("reasons") or []),
        },
        "realized_paper_tp": _tp_view(policy),
        "open_mark": policy.get("open_mark") or policy.get("latest_open_mark"),
        "official_settlement": official,
    }


def _base_card(strategy: str, row: Mapping[str, Any]) -> dict[str, Any]:
    station = str(row.get("station") or "").upper()
    local_date = str(row.get("local_date") or "")
    token = str(row.get("target_token_id") or row.get("token_id") or "")
    if not station or not local_date or not token:
        raise ValueError(f"incomplete lifecycle identity in {strategy}")
    return {
        "lifecycle_id": f"{strategy}|{station}|{local_date}|{token}",
        "economic_risk_identity": f"{station}|{local_date}|{token}",
        "strategy_id": strategy,
        "station": station,
        "local_date": local_date,
        "event_slug": row.get("event_slug"),
        "token_id": token,
        "target_bucket_label": row.get("target_bucket_label") or row.get("bucket_label"),
        "target_bucket_interval_c": row.get("target_bucket_interval_c") or row.get("bucket_interval_c"),
        "station_jump": {
            "settlement_authorized_max_c": row.get("settlement_authorized_max_c"),
            "target_degree_offset": row.get("target_degree_offset"),
            "phase": row.get("phase"),
            "heating_verdict": row.get("fifth_layer_verdict"),
        },
        "selection": {
            "selected_at_utc": row.get("signal_at_utc") or row.get("observed_at_utc"),
            "capture_generation_id": row.get("capture_generation_id"),
            "previous_capture_generation_id": row.get("previous_capture_generation_id"),
            "selection_contract": row.get("selection_contract") or row.get("selection_semantics"),
            "probability_semantics": row.get("probability_semantics"),
            "final_tmax_probability": row.get("final_tmax_probability") or row.get("final_tmax_probability_at_entry"),
            "source_authority_receipt": row.get("source_authority_receipt"),
            "rotation_proof": row.get("rotation_proof"),
            "lag_proof": row.get("lag_proof"),
        },
        "status": row.get("status"),
        "safety": dict(SAFETY),
    }


def normalize_policy_opportunity(strategy: str, row: Mapping[str, Any]) -> dict[str, Any]:
    card = _base_card(strategy, row)
    policies = {str(name): _policy_view(str(name), policy) for name, policy in (row.get("execution_policies") or {}).items() if isinstance(policy, Mapping)}
    card["execution_policies"] = policies
    card["outcome_lines_are_non_additive"] = True
    card["lifecycle_stage"] = lifecycle_stage(card)
    return card


def normalize_lag_opportunity(strategy: str, row: Mapping[str, Any]) -> dict[str, Any]:
    card = _base_card(strategy, row)
    execution = row.get("execution") or {}
    card["execution_policies"] = {
        "MARKET_TAKER": {
            "policy_id": "MARKET_TAKER",
            "status": "FILLED",
            "entry": {
                "at_utc": row.get("signal_at_utc"), "average_price": execution.get("average_price"),
                "shares": execution.get("shares"), "cash_usd": execution.get("entry_cash_usd"),
                "fee_usd": execution.get("entry_fee_usd"), "total_cost_usd": execution.get("entry_total_cost_usd"),
                "book_hash": None, "quote_captured_at_utc": row.get("signal_at_utc"), "reasons": [],
            },
            "realized_paper_tp": {label: execution.get(label) for label in ("tp25", "tp50", "tp90")},
            "open_mark": execution.get("open_mark"),
            "official_settlement": execution.get("official_settlement"),
        }
    }
    card["outcome_lines_are_non_additive"] = True
    card["lifecycle_stage"] = lifecycle_stage(card)
    return card


def normalize_station_jump_position(
    strategy: str, row: Mapping[str, Any], *, closed: bool,
) -> dict[str, Any]:
    """Adapt the dedicated transition lifecycle without re-scoring it.

    The transition lifecycle remains the sole owner of entry, causal hit, TP25
    and official-fallback decisions.  This adapter only makes those already
    frozen facts visible on the shared lifecycle board.
    """
    adapted = dict(row)
    adapted["target_token_id"] = row.get("token_id")
    adapted["target_bucket_label"] = row.get("bucket_label")
    adapted["signal_at_utc"] = row.get("entry_at_utc")
    card = _base_card(strategy, adapted)
    position_id = str(row.get("position_id") or row.get("source_observation_id") or "")
    if not position_id:
        raise ValueError("station jump lifecycle position identity missing")
    card["lifecycle_id"] = f"{strategy}|{position_id}"
    paper_exit = row.get("paper_exit") if isinstance(row.get("paper_exit"), Mapping) else None
    official = (
        row.get("official_settlement")
        if isinstance(row.get("official_settlement"), Mapping)
        else None
    )
    mark = (
        row.get("last_proven_observation")
        if isinstance(row.get("last_proven_observation"), Mapping)
        else None
    )
    tp25 = {
        "status": paper_exit.get("status"),
        "realized_at_utc": paper_exit.get("closed_at_utc"),
        "realized_pnl_usd": paper_exit.get("pnl_after_all_costs_usd"),
    } if paper_exit else {"status": "OPEN" if not closed else "NOT_REALIZED"}
    card["execution_policies"] = {
        "FIRST_CAUSAL_HIT_TP25_ELSE_OFFICIAL_V1": {
            "policy_id": "FIRST_CAUSAL_HIT_TP25_ELSE_OFFICIAL_V1",
            "status": "CLOSED" if closed else "FILLED",
            "entry": {
                "at_utc": row.get("entry_at_utc"),
                "average_price": row.get("entry_average_ask"),
                "shares": row.get("shares"),
                "total_cost_usd": row.get("entry_total_cost_usd"),
                "quote_captured_at_utc": row.get("entry_at_utc"),
                "reasons": [],
            },
            "realized_paper_tp": {
                "tp25": tp25,
                "tp50": {"status": "NOT_APPLICABLE"},
                "tp90": {"status": "NOT_APPLICABLE"},
            },
            "open_mark": mark if not closed else None,
            "official_settlement": official,
        }
    }
    card["outcome_lines_are_non_additive"] = True
    card["lifecycle_stage"] = lifecycle_stage(card)
    return card


def lifecycle_stage(card: Mapping[str, Any]) -> str:
    policies = list((card.get("execution_policies") or {}).values())
    if any((p.get("official_settlement") or {}).get("status") in {"PROVEN", "CLOSED_OFFICIAL"} for p in policies):
        return "OFFICIALLY_SETTLED"
    if any(p.get("open_mark") for p in policies):
        return "OPEN_MARK_AVAILABLE"
    if any(any(
        isinstance((p.get("realized_paper_tp") or {}).get(label), Mapping)
        and (
            ((p.get("realized_paper_tp") or {}).get(label) or {}).get("realized_at_utc")
            or ((p.get("realized_paper_tp") or {}).get(label) or {}).get("status") in {"FILLED", "REALIZED", "CLOSED"}
        )
        for label in ("tp25", "tp50", "tp90")
    ) for p in policies):
        return "PAPER_TP_OBSERVED"
    if any(p.get("status") == "FILLED" for p in policies):
        return "PAPER_ENTRY_FILLED"
    return "SELECTED_NO_EXECUTABLE_ENTRY"


def build(contract: Mapping[str, Any], states: Mapping[str, tuple[Mapping[str, Any], str]], *, reference: datetime) -> dict[str, Any]:
    cards: list[dict[str, Any]] = []
    source_status = []
    rejection_totals: Counter[str] = Counter()
    for source in contract["sources"]:
        strategy, kind = str(source["strategy_id"]), str(source["kind"])
        if strategy not in states and source.get("optional") is True:
            source_status.append({
                "strategy_id": strategy,
                "kind": kind,
                "status": "OPTIONAL_NOT_ACTIVATED",
                "cards": 0,
            })
            continue
        state, source_sha = states[strategy]
        published_safety = state.get("safety") or {
            key: state.get(key) for key in SAFETY if key in state
        }
        source_safety = {**SAFETY, **published_safety}
        if source_safety != SAFETY:
            raise ValueError(f"source safety mismatch: {strategy}")
        before = len(cards)
        if kind == "station_jump_lifecycle":
            for row in rows(state.get("active_positions")):
                cards.append(normalize_station_jump_position(strategy, row, closed=False))
            for row in rows(state.get("closed_positions")):
                cards.append(normalize_station_jump_position(strategy, row, closed=True))
        else:
            for row in rows(state.get("opportunities")):
                cards.append(normalize_lag_opportunity(strategy, row) if kind == "lag_receiver" else normalize_policy_opportunity(strategy, row))
        diagnostics = state.get("last_generation_diagnostics") or {}
        for key in ("rejection_counts", "cycle6_confirmation_rejection_counts"):
            rejection_totals.update({str(k): int(v) for k, v in (diagnostics.get(key) or {}).items()})
        source_status.append({
            "strategy_id": strategy, "kind": kind, "source_sha256": source_sha,
            "activation_boundary_utc": state.get("activation_boundary_utc"),
            "cards": len(cards) - before, "last_generation_diagnostics": diagnostics,
        })
    cards.sort(key=lambda row: (str((row.get("selection") or {}).get("selected_at_utc") or ""), row["lifecycle_id"]), reverse=True)
    grouped: dict[str, list[str]] = defaultdict(list)
    for card in cards:
        grouped[card["economic_risk_identity"]].append(card["lifecycle_id"])
    overlaps = [{"economic_risk_identity": key, "lifecycle_ids": ids, "strategy_count": len(ids)} for key, ids in sorted(grouped.items()) if len(ids) > 1]
    stage_counts = Counter(card["lifecycle_stage"] for card in cards)
    return {
        "schema_version": REPORT_SCHEMA,
        "consumer_id": CONSUMER_ID,
        "generated_at_utc": reference.isoformat(),
        "cards": cards,
        "summary": {
            "lifecycle_cards": len(cards), "unique_economic_risks": len(grouped),
            "cross_strategy_overlap_groups": len(overlaps), "stage_counts": dict(sorted(stage_counts.items())),
            "latest_rejection_counts": dict(sorted(rejection_totals.items())),
        },
        "cross_strategy_overlaps": overlaps,
        "source_status": source_status,
        "accounting": dict(contract["accounting"]),
        "pnl": {"combined_cross_strategy_pnl": None, "reason": "cross_strategy_pnl_total_forbidden"},
        "safety": dict(SAFETY),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/opportunity_lifecycle_v1.json")
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/opportunity_lifecycle_v1/latest.json")
    args = parser.parse_args()
    contract, contract_sha = load_contract(args.contract)
    states = {}
    for source in contract["sources"]:
        path = args.project_root / source["path"]
        if not path.exists() and source.get("optional") is True:
            continue
        states[str(source["strategy_id"])] = (read_json(path), file_sha256(path))
    report = build(contract, states, reference=datetime.now(timezone.utc))
    report["contract_sha256"] = contract_sha
    atomic_json(args.output, report)
    print(canonical({"lifecycle_cards": report["summary"]["lifecycle_cards"], "unique_economic_risks": report["summary"]["unique_economic_risks"], **SAFETY}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
