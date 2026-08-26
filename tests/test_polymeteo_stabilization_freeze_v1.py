from __future__ import annotations

import hashlib
import json
from pathlib import Path

from core.polymeteo_stabilization_freeze_v1 import validate_freeze
from work.build_polymeteo_stabilization_status_v1 import build


BOUNDARY = "2026-08-26T16:25:00Z"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def contract(path: Path) -> dict:
    return {
        "schema_version": "polymeteo_stabilization_freeze_contract_v1",
        "contract_id": "TEST_STABILIZATION_FREEZE",
        "status": "ACTIVE_HARD_FREEZE",
        "activated_at_utc": BOUNDARY,
        "evidence_targets": {
            "minimum_strict_completed_trades": 3,
            "preferred_strict_completed_trades": 5,
            "minimum_independent_station_days": 30,
        },
        "protected_artifacts": [{
            "path": path.name, "category": "TEST", "sha256": digest(path),
        }],
        "safety": {
            "paper_only": True,
            "live_trading_enabled": False,
            "real_orders_enabled": False,
            "production_risk_enabled": False,
            "telegram_decision_influence": False,
            "historical_pnl_rewritten": False,
        },
    }


def write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def test_freeze_proves_exact_artifact_identity_and_detects_drift(tmp_path: Path) -> None:
    artifact = tmp_path / "model.py"
    artifact.write_text("frozen\n", encoding="utf-8")
    frozen = contract(artifact)
    assert validate_freeze(tmp_path, frozen)["status"] == "PROVEN"
    artifact.write_text("changed\n", encoding="utf-8")
    report = validate_freeze(tmp_path, frozen)
    assert report["status"] == "BROKEN"
    assert report["reasons"] == ["PROTECTED_ARTIFACT_DRIFT:model.py"]


def card(index: int, *, after_boundary: bool = True, ready: bool = True) -> dict:
    clock = f"2026-08-27T{index % 24:02d}:00:00Z" if after_boundary else "2026-08-26T16:00:00Z"
    return {
        "canary_card_id": f"card-{index}",
        "station": f"T{index:03d}",
        "market_date": f"2026-09-{index + 1:02d}",
        "delivery_status": "READY_FOR_TRANSITION_DECISION" if ready else "NO_EVIDENCE",
        "stages": {"exact_next": {"evidence": {"decision_at_utc": clock}}},
    }


def strict_position(index: int) -> dict:
    return {
        "position_id": f"position-{index}",
        "book_captured_at_utc": "2026-08-27T10:00:00Z",
        "entry_safe_minimum_contract": "GROSS_COST_GTE_1USD_AND_ORDER_MIN_SIZE",
        "entry_ask_levels_used": [{"price": 0.2, "shares": 5}],
        "gross_book_cost_usd": 1.0,
        "token_id": f"token-{index}",
        "book_hash": f"book-{index}",
    }


def test_status_requires_three_strict_completed_trades_and_thirty_station_days(tmp_path: Path) -> None:
    artifact = tmp_path / "model.py"
    artifact.write_text("frozen\n", encoding="utf-8")
    contract_path = tmp_path / "freeze.json"
    write(contract_path, contract(artifact))
    cards_path = tmp_path / "cards.jsonl"
    cards_path.write_text("\n".join(json.dumps(card(i)) for i in range(30)) + "\n", encoding="utf-8")
    state_path = tmp_path / "state.json"
    write(state_path, {"positions": {f"position-{i}": strict_position(i) for i in range(3)}})
    bridge_report_path = tmp_path / "bridge.json"
    write(bridge_report_path, {"proof_accounting": {"evidence_classification": {
        "positions": [{
            "position_id": f"position-{i}", "entry_at_utc": "2026-08-27T10:00:00Z",
            "evidence_tier": "STRICT_POST_BOUNDARY",
        } for i in range(3)]
    }}})
    canary_path = tmp_path / "canary.json"
    write(canary_path, {"delivery_gaps": 0})
    report = build(
        root=tmp_path, contract_path=contract_path, card_journal=cards_path,
        bridge_state_path=state_path, bridge_report_path=bridge_report_path,
        canary_report_path=canary_path, generated_at_utc="2026-08-27T12:00:00Z",
    )
    assert report["status"] == "PROVEN"
    assert report["conclusion_allowed"] is True
    assert report["progress"]["strict_completed_trades"] == 3
    assert report["progress"]["independent_station_days"] == 30


def test_pre_boundary_cards_and_duplicate_station_days_do_not_inflate_sample(tmp_path: Path) -> None:
    artifact = tmp_path / "model.py"
    artifact.write_text("frozen\n", encoding="utf-8")
    contract_path = tmp_path / "freeze.json"
    write(contract_path, contract(artifact))
    duplicate = card(1)
    duplicate["canary_card_id"] = "duplicate"
    cards_path = tmp_path / "cards.jsonl"
    cards_path.write_text("\n".join(json.dumps(row) for row in [card(0, after_boundary=False), card(1), duplicate]) + "\n", encoding="utf-8")
    state_path, bridge_path, canary_path = tmp_path / "state.json", tmp_path / "bridge.json", tmp_path / "canary.json"
    write(state_path, {"positions": {}})
    write(bridge_path, {})
    write(canary_path, {"delivery_gaps": 0})
    report = build(
        root=tmp_path, contract_path=contract_path, card_journal=cards_path,
        bridge_state_path=state_path, bridge_report_path=bridge_path,
        canary_report_path=canary_path,
    )
    assert report["status"] == "NEEDS_EVIDENCE"
    assert report["progress"]["independent_station_days"] == 1
    assert report["historical_cases_counted"] is False


def test_runtime_entry_and_lifecycle_are_guarded_by_freeze_contract() -> None:
    root = Path(__file__).resolve().parents[1]
    for name in (
        "weather-transition-v2-natural-paper-bridge-v1.service",
        "weather-transition-v2-natural-paper-lifecycle-v1.service",
    ):
        unit = (root / "deploy/systemd" / name).read_text(encoding="utf-8")
        assert "--stabilization-contract" in unit
        assert "polymeteo_stabilization_freeze_v1.json" in unit
