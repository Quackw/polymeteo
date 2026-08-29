from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

from core.transition_natural_paper_bridge_v1 import new_state, process_card
from core.transition_natural_paper_lifecycle_v1 import evaluate_book
from tests.test_transition_natural_paper_bridge_v1 import distinct_card, multi_contract
from work.run_transition_natural_paper_lifecycle_v1 import run
from work.run_transition_natural_paper_bridge_v1 import run as run_bridge


ROOT = Path(__file__).resolve().parents[1]


def contract() -> dict:
    return json.loads((ROOT / "config/transition_v2_natural_paper_lifecycle_v1.json").read_text())


def position() -> dict:
    state, _ = process_card(distinct_card(1), new_state(), multi_contract())
    return next(iter(state["positions"].values()))


def book(row: dict, *, bid: float = 0.15, size: float | None = None) -> dict:
    shares = float(row["shares"])
    return {
        "token_id": row["token_id"], "asset_id": row["token_id"],
        "book_hash": "current-book", "captured_at_utc": "2026-08-25T00:08:00Z",
        "bids": [{"price": str(bid), "size": str(size if size is not None else shares)}],
        "asks": [{"price": "0.31", "size": str(shares)}],
        "min_order_size": "5", "tick_size": "0.001",
    }


def test_exact_token_full_depth_produces_executable_mark_with_frozen_identity() -> None:
    row = position()
    result = evaluate_book(row, book(row), contract(), observed_at_utc="2026-08-25T00:08:01Z")
    assert result["status"] == "PROVEN"
    assert result["lifecycle_event"]["event_type"] == "MARK"
    evidence = result["lifecycle_event"]["evidence"]
    assert evidence["book_hash"] == "current-book"
    assert evidence["min_order_size"] == 5
    assert evidence["tick_size"] == 0.001
    assert evidence["shares"] == row["shares"]


def test_tp25_uses_full_bid_depth_and_frozen_after_cost_return() -> None:
    row = position()
    result = evaluate_book(row, book(row, bid=0.90), contract(), observed_at_utc="2026-08-25T00:08:01Z")
    assert result["lifecycle_event"]["event_type"] == "TP_EXIT"
    assert result["lifecycle_event"]["evidence"]["return_fraction_after_costs"] >= 0.25


def test_neighbor_token_and_asset_are_never_accepted() -> None:
    row = position()
    for field in ("token_id", "asset_id"):
        wrong = book(row)
        wrong[field] = "neighbor-token"
        result = evaluate_book(row, wrong, contract(), observed_at_utc="2026-08-25T00:08:01Z")
        assert result["status"] == "NEEDS_EVIDENCE"
        assert "MISMATCH" in result["reason_code"]
        assert "lifecycle_event" not in result


def test_insufficient_bid_depth_never_creates_fake_mark_or_tp() -> None:
    row = position()
    result = evaluate_book(
        row, book(row, bid=0.99, size=float(row["shares"]) - 0.01), contract(),
        observed_at_utc="2026-08-25T00:08:01Z",
    )
    assert result["reason_code"] == "CURRENT_BOOK_FULL_BID_DEPTH_INSUFFICIENT"
    assert "lifecycle_event" not in result


def test_missing_minimum_or_tick_remains_visible_needs_evidence() -> None:
    row = position()
    for field in ("min_order_size", "tick_size"):
        incomplete = book(row)
        incomplete[field] = None
        result = evaluate_book(row, incomplete, contract(), observed_at_utc="2026-08-25T00:08:01Z")
        assert result["status"] == "NEEDS_EVIDENCE"
        assert "MISSING" in result["reason_code"]


def test_runner_failure_is_fail_open_for_entry_and_owner_state(tmp_path: Path) -> None:
    state, _ = process_card(distinct_card(1), new_state(), multi_contract())
    before_owners = deepcopy(state["owners"])
    state_path = tmp_path / "state.json"
    bridge_path = tmp_path / "bridge.json"
    lifecycle_path = tmp_path / "lifecycle.json"
    state_path.write_text(json.dumps(state))
    bridge_path.write_text(json.dumps(multi_contract()))
    lifecycle_path.write_text(json.dumps(contract()))

    def failed(_: str) -> dict:
        raise TimeoutError("bounded test timeout")

    report = run(
        bridge_contract_path=bridge_path, lifecycle_contract_path=lifecycle_path,
        state_path=state_path, lifecycle_journal=tmp_path / "journal.jsonl",
        report_path=tmp_path / "latest.json", observed_at_utc="2026-08-25T00:08:01Z",
        fetcher=failed,
    )
    after = json.loads(state_path.read_text())
    assert after["owners"] == before_owners
    assert after["positions"] == state["positions"]
    assert report["needs_evidence"] == 1
    assert report["entry_mutations"] == report["owner_mutations"] == 0


def test_observer_publishes_and_single_bridge_writer_applies_mark_once(tmp_path: Path) -> None:
    state, _ = process_card(distinct_card(1), new_state(), multi_contract())
    row = next(iter(state["positions"].values()))
    state_path = tmp_path / "state.json"
    bridge_path = tmp_path / "bridge.json"
    lifecycle_path = tmp_path / "lifecycle.json"
    state_path.write_text(json.dumps(state))
    bridge_path.write_text(json.dumps(multi_contract()))
    lifecycle_path.write_text(json.dumps(contract()))
    kwargs = dict(
        bridge_contract_path=bridge_path, lifecycle_contract_path=lifecycle_path,
        state_path=state_path, lifecycle_journal=tmp_path / "journal.jsonl",
        report_path=tmp_path / "latest.json", observed_at_utc="2026-08-25T00:08:01Z",
        fetcher=lambda _: book(row),
    )
    journal = tmp_path / "journal.jsonl"
    first = run(**kwargs)
    second = run(**kwargs)
    unchanged = json.loads(state_path.read_text())
    assert unchanged == state
    card_journal = tmp_path / "cards.jsonl"
    card_journal.write_text("")
    bridge_report = run_bridge(
        card_journal=card_journal, contract_path=bridge_path,
        state_path=state_path, receipt_journal=tmp_path / "receipts.jsonl",
        lifecycle_journal=journal, report_path=tmp_path / "bridge-latest.json",
        lifecycle_projection_path=tmp_path / "lifecycle-projection.sqlite3",
    )
    replay_report = run_bridge(
        card_journal=card_journal, contract_path=bridge_path,
        state_path=state_path, receipt_journal=tmp_path / "receipts.jsonl",
        lifecycle_journal=journal, report_path=tmp_path / "bridge-latest.json",
        lifecycle_projection_path=tmp_path / "lifecycle-projection.sqlite3",
    )
    updated = json.loads(state_path.read_text())
    current = next(iter(updated["positions"].values()))
    assert first["mark_events"] == second["mark_events"] == 1
    assert first["paper_state_mutations"] == second["paper_state_mutations"] == 0
    assert bridge_report["new_open_marks"] == 1
    assert bridge_report["lifecycle_projection"]["rows_scanned"] == 2
    assert replay_report["new_lifecycle_receipt_count"] == 0
    assert replay_report["lifecycle_projection"]["rows_scanned"] == 0
    assert current["status"] == "OPEN"
    assert len(current["lifecycle_event_ids"]) == 1
    assert current["last_mark_evidence"]["book_hash"] == "current-book"


def test_systemd_lifecycle_is_separate_bounded_exact_token_observer() -> None:
    service = (ROOT / "deploy/systemd/weather-transition-v2-natural-paper-lifecycle-v1.service").read_text()
    timer = (ROOT / "deploy/systemd/weather-transition-v2-natural-paper-lifecycle-v1.timer").read_text()
    assert "run_transition_natural_paper_lifecycle_v1.py" in service
    assert "--position-state-input" in service and " --state " not in service
    assert "MemoryMax=128M" in service and "CPUQuota=10%" in service
    assert "OnUnitInactiveSec=2min" in timer
    assert "telegram" not in service.lower()
    assert "order" not in service.lower()


def test_bridge_is_only_position_state_writer_for_lifecycle() -> None:
    lifecycle = (ROOT / "deploy/systemd/weather-transition-v2-natural-paper-lifecycle-v1.service").read_text()
    bridge = (ROOT / "deploy/systemd/weather-transition-v2-natural-paper-bridge-v1.service").read_text()
    assert "--position-state-input" in lifecycle
    assert "--state /opt/weather-hunt/state/server68/outputs/transition_v2_natural_paper_bridge_v1/state.json" in bridge
    assert "--lifecycle-journal" in bridge
