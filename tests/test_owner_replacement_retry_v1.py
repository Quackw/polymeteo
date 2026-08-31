from datetime import datetime, timezone
from pathlib import Path

from core import owner_replacement_retry_v1 as retry


def test_missing_exit_book_is_visible_and_retryable() -> None:
    row = {"decision": "PENDING"}
    at = datetime(2026, 8, 20, 12, 0, tzinfo=timezone.utc)
    retry.mark_replacement_wait(
        row, "upgrade_old_position_full_exit_not_proven", reference=at
    )

    assert row["decision"] == "WAITING_OWNER_REPLACEMENT"
    assert row["reason"] == "upgrade_old_position_full_exit_not_proven"
    assert row["replacement_wait_attempts"] == 1
    assert retry.should_process_existing(row["decision"]) is True


def test_recheck_counts_attempts_without_accepting_position() -> None:
    row = {"decision": retry.WAITING_OWNER_REPLACEMENT, "replacement_wait_attempts": 1}
    retry.mark_replacement_wait(
        row, "replacement_incumbent_quote_stale", reference=datetime.now(timezone.utc)
    )

    assert row["replacement_wait_attempts"] == 2
    assert not str(row["decision"]).startswith("ACCEPTED")


def test_terminal_decisions_are_not_reprocessed() -> None:
    for decision in ("REJECTED", "ACCEPTED_NEW_POSITION", "ACCEPTED_REPLACEMENT"):
        assert retry.should_process_existing(decision) is False


def test_runtime_uses_retry_state_for_both_exit_evidence_failures() -> None:
    source = (Path(__file__).parents[1] / "work/build_single_owner_lifecycle_v2.py").read_text()

    assert "replacement_retry.should_process_existing" in source
    assert source.count("_record_replacement_wait(receipts, rid") == 2
    assert "_record_rejection(receipts, rid, freshness" not in source
    assert "_record_rejection(receipts, rid, \"upgrade_old_position_full_exit_not_proven\"" not in source
    assert "atomic_replacement_receipt" in source


def _quote(token: str, generation: str, *, bid: float = 0.20, ask: float = 0.25) -> dict:
    return {
        "token_id": token,
        "capture_generation_id": generation,
        "captured_at_utc": "2026-08-21T05:00:00+00:00",
        "book_hash": f"book-{token}",
        "best_bid": bid,
        "best_ask": ask,
        "bids_top": [{"price": bid, "size": 20.0}],
        "asks_top": [{"price": ask, "size": 20.0}],
    }


def _proposal() -> dict:
    return {
        "economic_event_id": "OEJN|2026-08-21",
        "receipt_id": "new-receipt",
        "token_id": "new-token",
        "proposal_capture_generation_id": "g1",
        "weather_observed_at_utc": "2026-08-21T04:55:00+00:00",
        "source_received_at_utc": "2026-08-21T04:56:00+00:00",
        "source_proposed_at_utc": "2026-08-21T04:57:00+00:00",
        "selected_at_utc": "2026-08-21T04:58:00+00:00",
    }


def test_atomic_replacement_receipt_proves_same_generation_without_influence() -> None:
    active = {"active_receipt_id": "old-receipt", "token_id": "old-token"}
    result = retry.atomic_replacement_receipt(
        active,
        _proposal(),
        old_quote=_quote("old-token", "g1"),
        new_quote=_quote("new-token", "g1"),
        reference=datetime(2026, 8, 21, 5, 1, tzinfo=timezone.utc),
    )

    assert result["status"] == "PAIRED_BOOKS_PROVEN"
    assert result["same_generation"] is True
    assert result["decision_influence"] is False
    assert result["fail_open_for_paper_entry"] is True
    assert result["causal_clock"]["status"] == "PROVEN"


def test_atomic_replacement_receipt_exposes_generation_mismatch() -> None:
    active = {"active_receipt_id": "old-receipt", "token_id": "old-token"}
    result = retry.atomic_replacement_receipt(
        active,
        _proposal(),
        old_quote=_quote("old-token", "old-generation"),
        new_quote=_quote("new-token", "new-generation"),
        reference=datetime(2026, 8, 21, 5, 1, tzinfo=timezone.utc),
    )

    assert result["status"] == "BOOK_GENERATION_MISMATCH"
    assert result["same_generation"] is False


def test_crossed_book_is_visible_but_diagnostic_only() -> None:
    result = retry.book_integrity(
        _quote("token", "g1", bid=0.03, ask=0.001),
        expected_token="token",
        reference=datetime(2026, 8, 21, 5, 1, tzinfo=timezone.utc),
    )

    assert result["status"] == "INVALID_BOOK_CROSSED"
    assert result["valid_execution_evidence"] is False
    assert "CROSSED_BOOK" in result["errors"]


def test_causal_clock_exposes_late_receive_without_changing_decision() -> None:
    proposal = _proposal()
    proposal["source_received_at_utc"] = "2026-08-21T06:00:00+00:00"
    result = retry.causal_clock_diagnostic(
        proposal,
        book=_quote("new-token", "g1"),
        reference=datetime(2026, 8, 21, 5, 1, tzinfo=timezone.utc),
    )

    assert result["status"] == "CAUSAL_CLOCK_ERROR"
    assert "RECEIVED_TIME_FROM_FUTURE" in result["errors"]
    assert result["decision_influence"] is False


def test_replacement_attempt_id_is_idempotent() -> None:
    active = {"active_receipt_id": "old-receipt", "token_id": "old-token"}
    assert retry.replacement_attempt_id(active, _proposal()) == retry.replacement_attempt_id(active, _proposal())
