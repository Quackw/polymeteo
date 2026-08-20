import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_active_model_is_frozen_without_silent_failure_mode() -> None:
    contract = json.loads(
        (ROOT / "config/paper_model_change_governance_v1.json").read_text()
    )
    assert contract["active_model_policy"] == "FROZEN"
    assert contract["single_owner_policy"] == "FROZEN"
    constraints = contract["mainline_repair_constraints"]
    assert constraints["may_add_model_filter"] is False
    assert constraints["may_change_bucket_formula"] is False
    assert constraints["may_backfill_trades"] is False
    closure = contract["architecture_closure_gate"]
    assert closure["silent_candidate_drop_count"] == 0
    assert set(closure["allowed_visible_statuses"]) == {
        "ENTRY", "WAITING", "REJECTED", "EXPIRED"
    }


def test_profit_gate_requires_independent_and_deconcentrated_result() -> None:
    contract = json.loads(
        (ROOT / "config/paper_model_change_governance_v1.json").read_text()
    )
    gate = contract["preliminary_trading_evidence_gate"]
    assert gate["minimum_independent_official_closes"] >= 20
    assert gate["preferred_independent_official_closes"] >= 50
    assert gate["positive_after_fees_and_slippage"] is True
    assert gate["positive_without_largest_winner"] is True
    assert gate["report_winner_concentration"] is True
    assert gate["report_drawdown"] is True
