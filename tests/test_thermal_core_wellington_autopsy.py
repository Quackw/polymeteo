from __future__ import annotations

from scripts.thermal_core_wellington_autopsy import verdict


def test_wellington_autopsy_marks_paper_capture_when_plan_exists() -> None:
    status, diagnosis, next_action = verdict(
        watch_rows=[{"action": "upper_bucket_no_entry_watch"}],
        missed_rows=[{"strategy": "bucket_flip_printed_YES"}],
        plan_rows=[{"strategy": "bucket_flip_upper_NO"}],
    )

    assert status == "paper_captured_after_loop_fix"
    assert "paper" in diagnosis
    assert "earlier pressure" in next_action


def test_wellington_autopsy_marks_seen_too_late_without_plan() -> None:
    status, diagnosis, _next_action = verdict(
        watch_rows=[{"action": "printed_bucket_yes_entry_watch"}],
        missed_rows=[{"strategy": "bucket_flip_printed_YES"}],
        plan_rows=[],
    )

    assert status == "seen_too_late"
    assert "below" in diagnosis
