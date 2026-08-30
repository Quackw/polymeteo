from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.test_transition_natural_paper_bridge_v1 import (
    active_contract, disabled_contract, distinct_card, multi_contract,
)
from work.run_transition_natural_paper_bridge_v1 import run


ROOT = Path(__file__).resolve().parents[1]


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value) + "\n")


def write_cards(path: Path, cards: list[dict]) -> None:
    path.write_text("".join(json.dumps(card) + "\n" for card in cards))


def paths(tmp_path: Path) -> dict[str, Path]:
    return {
        "card_journal": tmp_path / "cards.jsonl",
        "contract_path": tmp_path / "contract.json",
        "state_path": tmp_path / "state.json",
        "receipt_journal": tmp_path / "receipts.jsonl",
        "report_path": tmp_path / "latest.json",
    }


def test_first_disabled_run_freezes_all_existing_cards_as_baseline(tmp_path: Path) -> None:
    values = paths(tmp_path)
    write_cards(values["card_journal"], [distinct_card(1), distinct_card(2)])
    write_json(values["contract_path"], disabled_contract())
    report = run(**values, recorded_at_utc="2026-08-24T12:00:00Z")
    assert report["baseline_card_count"] == 2
    assert report["owner_count"] == report["position_count"] == 0
    assert report["new_entries"] == report["live_order_mutations"] == 0


def test_active_runner_requires_preexisting_baseline_state(tmp_path: Path) -> None:
    values = paths(tmp_path)
    write_cards(values["card_journal"], [distinct_card(1)])
    write_json(values["contract_path"], active_contract())
    with pytest.raises(ValueError, match="STATE_MISSING_BASELINE"):
        run(**values)


def test_multi_runner_processes_only_post_baseline_new_cards_and_restart_is_idempotent(tmp_path: Path) -> None:
    values = paths(tmp_path)
    baseline = distinct_card(1)
    write_cards(values["card_journal"], [baseline])
    write_json(values["contract_path"], disabled_contract())
    run(**values)
    write_json(values["contract_path"], multi_contract())
    write_cards(values["card_journal"], [baseline, distinct_card(2), distinct_card(3)])
    first = run(**values)
    second = run(**values)
    assert first["new_entries"] == 2
    assert first["owner_count"] == first["position_count"] == 2
    assert first["entry_minimum_audit"] == {
        "minimum_gross_cost_usd": 1.0,
        "contract": "GROSS_COST_GTE_1USD_AND_ORDER_MIN_SIZE",
        "position_count": 2,
        "historical_gross_below_1usd_count": 0,
        "new_gross_below_1usd_count": 0,
        "status": "PROVEN",
        "position_state_rewritten": False,
        "live_order_mutations": 0,
    }
    assert second["new_entries"] == second["new_receipt_count"] == 0
    assert second["owner_count"] == second["position_count"] == 2
    assert first["live_order_mutations"] == second["live_order_mutations"] == 0


def test_systemd_units_are_bounded_and_use_versioned_contract() -> None:
    service = (
        ROOT / "deploy/systemd/weather-transition-v2-natural-paper-bridge-v1.service"
    ).read_text(encoding="utf-8")
    path_unit = (
        ROOT / "deploy/systemd/weather-transition-v2-natural-paper-bridge-v1.path"
    ).read_text(encoding="utf-8")
    timer = (
        ROOT / "deploy/systemd/weather-transition-v2-natural-paper-bridge-v1.timer"
    ).read_text(encoding="utf-8")

    assert "run_transition_natural_paper_bridge_v1.py" in service
    assert "transition_v2_natural_paper_bridge_multi_v1.json" in service
    assert "--evidence-classification" in service
    assert "--lifecycle-projection" in service
    assert "lifecycle_projection.sqlite3" in service
    assert "transition_v2_paper_evidence_classification_v1.json" in service
    assert "MemoryMax=128M" in service
    assert "CPUQuota=20%" in service
    assert "CPUWeight=700" in service
    assert "IOSchedulingClass=best-effort" in service
    assert "cards.jsonl" in path_unit
    assert "OnUnitInactiveSec=5min" in timer
    assert "paper_portfolio" not in service
    assert "telegram" not in service.lower()


def test_repository_single_canary_contract_allows_only_one_paper_position() -> None:
    contract = json.loads((
        ROOT / "config/transition_v2_natural_paper_bridge_single_canary_v1.json"
    ).read_text(encoding="utf-8"))
    assert contract["status"] == "ACTIVE_SINGLE_NATURAL_CANARY"
    assert contract["maximum_new_positions"] == 1
    assert contract["economic_model_role"] == "FULL_CONTROL"
    assert contract["comparison_model_role"] == "SIMPLIFIED_SHADOW"
    assert contract["models_summed"] is False
    assert contract["safety"] == {
        "activation_allowed": True,
        "owner_creation_allowed": True,
        "paper_entry_allowed": True,
        "live_trading_enabled": False,
        "real_orders_enabled": False,
        "production_risk_enabled": False,
        "telegram_decision_influence": False,
    }


def test_repository_multi_contract_uses_real_single_owner_proof_and_no_global_cap() -> None:
    contract = json.loads((
        ROOT / "config/transition_v2_natural_paper_bridge_multi_v1.json"
    ).read_text(encoding="utf-8"))
    proof = json.loads((
        ROOT / "config/transition_v2_single_natural_canary_proof_v1.json"
    ).read_text(encoding="utf-8"))
    assert contract["status"] == "ACTIVE_MULTI_STATION_DAY"
    assert contract["maximum_new_positions"] is None
    assert contract["portfolio_mode"] == "INDEPENDENT_STATION_DAY"
    assert contract["single_canary_proof_id"] == proof["proof_id"]
    assert proof["status"] == "PROVEN_FOR_MULTI_OWNER_ACTIVATION"
    assert proof["claims"]["one_station_day_one_owner"] == "PROVEN"
    assert proof["claims"]["natural_lifecycle"].startswith("PARTIAL")
    assert proof["claims"]["strategy_profit"] == "NO_EVIDENCE"
    assert proof["claims"]["live_order_mutations"] == 0
    assert contract["safety"]["live_trading_enabled"] is False
    assert contract["safety"]["real_orders_enabled"] is False


def test_lifecycle_projection_reads_only_appended_complete_rows(tmp_path: Path) -> None:
    values = paths(tmp_path)
    write_cards(values["card_journal"], [])
    write_json(values["contract_path"], disabled_contract())
    lifecycle = tmp_path / "lifecycle.jsonl"
    projection = tmp_path / "lifecycle.sqlite3"
    first_row = {
        "position_id": "position-1", "token_id": "token-1",
        "observed_at_utc": "2026-08-29T12:00:00Z", "status": "PROVEN",
    }
    lifecycle.write_text(json.dumps(first_row) + "\n" + '{"position_id":')

    first = run(
        **values, lifecycle_journal=lifecycle,
        lifecycle_projection_path=projection,
    )
    assert first["lifecycle_projection"]["reset_reason"] == "INITIAL_BUILD"
    assert first["lifecycle_projection"]["rows_scanned"] == 1
    first_offset = first["lifecycle_projection"]["end_offset"]
    assert first_offset == len((json.dumps(first_row) + "\n").encode())

    with lifecycle.open("a") as stream:
        stream.write('"position-2","token_id":"token-2","observed_at_utc":')
        stream.write('"2026-08-29T12:01:00Z","status":"PROVEN"}\n')
    second = run(
        **values, lifecycle_journal=lifecycle,
        lifecycle_projection_path=projection,
    )
    assert second["lifecycle_projection"]["start_offset"] == first_offset
    assert second["lifecycle_projection"]["rows_scanned"] == 1
    third = run(
        **values, lifecycle_journal=lifecycle,
        lifecycle_projection_path=projection,
    )
    assert third["lifecycle_projection"]["rows_scanned"] == 0
    assert third["lifecycle_projection"]["start_offset"] == third["lifecycle_projection"]["end_offset"]
