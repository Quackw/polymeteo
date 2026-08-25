from __future__ import annotations

import json
from pathlib import Path

from core.transition_natural_paper_bridge_v1 import new_state as new_main_state, process_card
from tests.test_transition_natural_paper_bridge_v1 import distinct_card, multi_contract
from tests.test_transition_owner_blocked_shadow_v1 import shadow_contract
from work.run_transition_owner_blocked_shadow_v1 import run


ROOT = Path(__file__).resolve().parents[1]


def test_runner_persists_separate_shadow_and_never_mutates_main(tmp_path: Path) -> None:
    first = distinct_card(1, station="TPE", date="2026-08-25")
    second = distinct_card(2, station="TPE", date="2026-08-25")
    main, _ = process_card(first, new_main_state(), multi_contract())
    main, blocked = process_card(second, main, multi_contract())
    main_before = json.dumps(main, sort_keys=True)
    cards = tmp_path / "cards.jsonl"
    cards.write_text(json.dumps(second) + "\n")
    bridge = tmp_path / "bridge.jsonl"
    bridge.write_text(json.dumps(blocked) + "\n")
    main_path = tmp_path / "main.json"
    main_path.write_text(json.dumps(main))
    contract_path = tmp_path / "contract.json"
    contract_path.write_text(json.dumps(shadow_contract()))
    report = run(
        card_journal=cards, bridge_receipt_journal=bridge,
        main_state_path=main_path, contract_path=contract_path,
        shadow_state_path=tmp_path / "shadow.json",
        shadow_receipt_journal=tmp_path / "receipts.jsonl",
        report_path=tmp_path / "latest.json",
    )
    assert report["new_shadow_entries"] == 1
    assert report["shadow_position_count"] == 1
    assert report["main_owner_mutations"] == 0
    assert report["main_position_mutations"] == 0
    assert report["main_pnl_mutations"] == 0
    assert json.dumps(json.loads(main_path.read_text()), sort_keys=True) == main_before


def test_repository_contract_and_units_are_shadow_only() -> None:
    contract = json.loads((ROOT / "config/transition_v2_owner_blocked_shadow_v1.json").read_text())
    assert contract["status"] == "ACTIVE_OWNER_BLOCKED_SHADOW"
    assert contract["paper_entry_allowed"] is False
    assert contract["safety"]["main_pnl_influence"] is False
    for name in (
        "weather-transition-v2-owner-blocked-shadow-v1.service",
        "weather-transition-v2-owner-blocked-shadow-lifecycle-v1.service",
    ):
        text = (ROOT / "deploy/systemd" / name).read_text()
        assert "run_transition_owner_blocked_shadow" in text
        assert "polymeteo-prod" not in text
        assert "Telegram" not in text
