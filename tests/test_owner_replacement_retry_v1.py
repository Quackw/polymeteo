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
