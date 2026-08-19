import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def registry():
    return json.loads((ROOT / "config/product_component_registry_v1.json").read_text(encoding="utf-8"))


def test_single_product_and_economic_owner():
    value = registry(); components = value["components"]
    assert [c["id"] for c in components if c["class"] == "PRODUCT_BOUNDARY"] == ["product_read_model_v1"]
    assert [c["id"] for c in components if c["class"] == "CANONICAL_ECONOMIC_OWNER"] == ["single_owner_lifecycle_v2"]
    assert [c["id"] for c in components if c["class"] == "CANONICAL_FORWARD_PROPOSAL_SOURCE"] == ["causal_transaction_orchestrator_v1"]
    assert value["global_rules"]["one_forward_proposal_source"] == "causal_transaction_orchestrator_v1"


def test_legacy_and_research_cannot_feed_product():
    for component in registry()["components"]:
        if component["class"] in {"CLOSEOUT_ONLY", "RESEARCH_FROZEN_OR_ISOLATED", "INFRASTRUCTURE_HEALTH_ONLY"}:
            assert component["may_be_consumed_by_product"] is False


def test_global_safety_and_accounting_rules_are_closed():
    rules = registry()["global_rules"]
    assert rules["official_settlement_paper_tp_and_open_mark_are_separate"] is True
    assert rules["overlapping_strategy_pnl_sum_forbidden"] is True
    assert all(rules[key] is False for key in ("live_trading", "orders", "risk_mutation", "telegram_outbound"))


def test_paper_exposure_conflict_gate_is_unique_and_mandatory():
    value = registry()
    gates = [c for c in value["components"] if c["class"] == "PAPER_EXPOSURE_CONFLICT_GATE"]
    assert [gate["id"] for gate in gates] == ["paper_exposure_conflict_gate_v1"]
    assert value["global_rules"]["paper_exposure_conflict_gate"] == gates[0]["id"]
    assert gates[0]["new_entries"] is False


def test_city_passport_is_context_only_and_cannot_feed_product_or_economics():
    passport = next(
        component for component in registry()["components"]
        if component["id"] == "city_passport_v2"
    )
    assert passport["class"] == "CAUSAL_CONTEXT_ONLY"
    assert passport["new_entries"] is False
    assert passport["may_be_consumed_by_product"] is False
    assert "economic_dedup" not in passport["may_be_consumed_by"]
    assert all(
        passport[key] is False
        for key in (
            "decision_influence", "bucket_selection_influence", "gate_influence",
            "sizing_influence", "cohort_influence", "pnl_influence",
        )
    )
