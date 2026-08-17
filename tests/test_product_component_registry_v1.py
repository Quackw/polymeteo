import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def registry():
    return json.loads((ROOT / "config/product_component_registry_v1.json").read_text(encoding="utf-8"))


def test_single_product_and_economic_owner():
    value = registry(); components = value["components"]
    assert [c["id"] for c in components if c["class"] == "PRODUCT_BOUNDARY"] == ["product_read_model_v1"]
    assert [c["id"] for c in components if c["class"] == "CANONICAL_ECONOMIC_OWNER"] == ["unified_opportunity_lifecycle_v2"]


def test_legacy_and_research_cannot_feed_product():
    for component in registry()["components"]:
        if component["class"] in {"CLOSEOUT_ONLY", "RESEARCH_FROZEN_OR_ISOLATED", "INFRASTRUCTURE_HEALTH_ONLY"}:
            assert component["may_be_consumed_by_product"] is False


def test_global_safety_and_accounting_rules_are_closed():
    rules = registry()["global_rules"]
    assert rules["official_settlement_paper_tp_and_open_mark_are_separate"] is True
    assert rules["overlapping_strategy_pnl_sum_forbidden"] is True
    assert all(rules[key] is False for key in ("live_trading", "orders", "risk_mutation", "telegram_outbound"))
