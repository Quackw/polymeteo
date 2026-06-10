from __future__ import annotations

from scripts import repo_hygiene_status_board as board


def test_status_for_prioritizes_blockers_then_review() -> None:
    assert board.status_for(blocker_count=1, review_count=0) == "blocker"
    assert board.status_for(blocker_count=0, review_count=2) == "review"
    assert board.status_for(blocker_count=0, review_count=0) == "clean"


def test_surface_rows_map_inventory_summaries() -> None:
    repo = board.row_for_repo_hygiene({"summary": {"issues": 0, "next_action": "ok"}})
    scripts = board.row_for_scripts(
        {
            "summary": {
                "tracked_scripts": 10,
                "total_script_loc": 1000,
                "large_script_review_rows": 2,
                "huge_script_review_rows": 1,
                "uncataloged": 0,
                "stale_direct_catalog_entries": 0,
                "pattern_direct_review_rows": 0,
            }
        }
    )
    docs = board.row_for_docs(
        {
            "summary": {
                "docs": 3,
                "total_doc_loc": 200,
                "large_doc_review_rows": 0,
                "stale_doc_review_rows": 0,
                "governance_missing": ["docs/repo-layout.md"],
            }
        }
    )

    assert repo.status == "clean"
    assert scripts.status == "review"
    assert scripts.review_count == 3
    assert docs.status == "blocker"
    assert docs.blocker_count == 1


def test_overall_status_and_next_action() -> None:
    rows = [
        board.HygieneStatusRow("clean", "clean", 0, 0, "ok", "done"),
        board.HygieneStatusRow("scripts", "review", 0, 4, "large=4", "review scripts"),
        board.HygieneStatusRow("docs", "blocker", 1, 0, "missing=1", "restore docs"),
    ]

    assert board.overall_status(rows) == "blocker"
    assert board.next_action_for(rows) == "fix blocker surface first: docs -> restore docs"


def test_exit_code_can_fail_on_blockers() -> None:
    clean_payload = {"summary": {"blocker_surfaces": 0}}
    dirty_payload = {"summary": {"blocker_surfaces": 1}}

    assert board.exit_code_for(dirty_payload, fail_on_blocker=False) == 0
    assert board.exit_code_for(clean_payload, fail_on_blocker=True) == 0
    assert board.exit_code_for(dirty_payload, fail_on_blocker=True) == 1
