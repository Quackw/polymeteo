from __future__ import annotations

import json
from pathlib import Path

from core.transition_natural_paper_bridge_v1 import new_state as new_main_state, process_card
from tests.test_transition_natural_paper_bridge_v1 import distinct_card, multi_contract
from tests.test_transition_owner_blocked_shadow_v1 import shadow_contract
from core.transition_owner_blocked_shadow_v1 import new_state as new_shadow_state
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
    runner = (ROOT / "deploy/systemd/weather-transition-v2-owner-blocked-shadow-v1.service").read_text()
    assert "--lifecycle-projection" in runner


def test_lifecycle_projection_reads_only_complete_appended_rows(tmp_path: Path) -> None:
    first = distinct_card(1, station="TPE", date="2026-08-25")
    second = distinct_card(2, station="TPE", date="2026-08-25")
    main, _ = process_card(first, new_main_state(), multi_contract())
    main, blocked = process_card(second, main, multi_contract())
    cards = tmp_path / "cards.jsonl"
    cards.write_text(json.dumps(second) + "\n")
    bridge = tmp_path / "bridge.jsonl"
    bridge.write_text(json.dumps(blocked) + "\n")
    main_path = tmp_path / "main.json"
    main_path.write_text(json.dumps(main))
    contract_path = tmp_path / "contract.json"
    contract_path.write_text(json.dumps(shadow_contract()))
    lifecycle = tmp_path / "lifecycle.jsonl"
    lifecycle.write_text(json.dumps({"status": "NEEDS_EVIDENCE"}) + "\n")
    projection = tmp_path / "lifecycle_projection.json"
    kwargs = dict(
        card_journal=cards, bridge_receipt_journal=bridge,
        main_state_path=main_path, contract_path=contract_path,
        shadow_state_path=tmp_path / "shadow.json",
        shadow_receipt_journal=tmp_path / "receipts.jsonl",
        lifecycle_journal=lifecycle, lifecycle_projection_path=projection,
        report_path=tmp_path / "latest.json",
    )

    initial = run(**kwargs)
    initial_offset = lifecycle.stat().st_size
    assert initial["lifecycle_projection"]["status"] == "PROVEN"
    assert initial["lifecycle_projection"]["reset_reason"] == "INITIAL_BUILD"
    assert initial["lifecycle_projection"]["start_offset"] == 0
    assert initial["lifecycle_projection"]["end_offset"] == initial_offset
    assert initial["lifecycle_projection"]["complete_rows_scanned"] == 1
    assert initial["lifecycle_projection"]["valid_rows_scanned"] == 1
    no_op = run(**kwargs)
    assert no_op["lifecycle_projection"]["start_offset"] == initial_offset
    assert no_op["lifecycle_projection"]["end_offset"] == initial_offset
    assert no_op["lifecycle_projection"]["complete_rows_scanned"] == 0

    with lifecycle.open("ab") as stream:
        stream.write(b'{"status":"PROVEN"}')
    partial = run(**kwargs)
    assert partial["lifecycle_projection"]["end_offset"] == initial_offset
    with lifecycle.open("ab") as stream:
        stream.write(b"\n")
    completed = run(**kwargs)
    assert completed["lifecycle_projection"]["start_offset"] == initial_offset
    assert completed["lifecycle_projection"]["end_offset"] == lifecycle.stat().st_size
    assert completed["lifecycle_projection"]["complete_rows_scanned"] == 1


def test_lifecycle_projection_resets_after_source_replacement(tmp_path: Path) -> None:
    projection = tmp_path / "projection.json"
    lifecycle = tmp_path / "lifecycle.jsonl"
    lifecycle.write_text("{}\n")
    from work.run_transition_owner_blocked_shadow_v1 import _ingest_lifecycle_tail
    state = new_shadow_state()
    state, _, next_projection, _ = _ingest_lifecycle_tail(
        path=lifecycle, projection_path=projection, state=state,
        contract=shadow_contract(), known_event_ids=set(),
    )
    projection.write_text(json.dumps(next_projection))
    replacement = tmp_path / "replacement.jsonl"
    replacement.write_text("{}\n{}\n")
    replacement.replace(lifecycle)
    _, _, _, report = _ingest_lifecycle_tail(
        path=lifecycle, projection_path=projection, state=state,
        contract=shadow_contract(), known_event_ids=set(),
    )
    assert report["reset_reason"] == "SOURCE_IDENTITY_CHANGED"
    assert report["start_offset"] == 0
    assert report["complete_rows_scanned"] == 2
