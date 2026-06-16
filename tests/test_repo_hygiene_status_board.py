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
        },
        {
            "summary": {
                "review_rows": 3,
                "large_review_rows": 2,
                "huge_review_rows": 1,
                "next_action": "review scripts",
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
    assert scripts.next_action == "review scripts"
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


def test_blocker_and_review_queues_are_ranked() -> None:
    rows = [
        board.HygieneStatusRow("reports", "review", 0, 2, "large=2", "review reports"),
        board.HygieneStatusRow("scripts", "review", 0, 10, "large=10", "review scripts"),
        board.HygieneStatusRow("docs", "blocker", 1, 0, "missing=1", "restore docs"),
        board.HygieneStatusRow("tests", "blocker", 3, 0, "missing=3", "restore tests"),
    ]

    assert [row["surface"] for row in board.blocker_queue(rows)] == ["tests", "docs"]
    assert [row["surface"] for row in board.review_queue(rows)] == ["scripts", "reports"]


def test_build_status_board_summary_includes_review_queue(monkeypatch) -> None:
    monkeypatch.setattr(
        board.repo_hygiene_audit,
        "build_audit",
        lambda root: {"summary": {"issues": 0, "next_action": "ok"}},
    )
    monkeypatch.setattr(
        board.script_catalog_inventory,
        "build_inventory",
        lambda root: {
            "summary": {
                "tracked_scripts": 10,
                "total_script_loc": 1000,
                "large_script_review_rows": 2,
                "huge_script_review_rows": 1,
                "uncataloged": 0,
                "stale_direct_catalog_entries": 0,
                "pattern_direct_review_rows": 0,
            }
        },
    )
    monkeypatch.setattr(
        board.script_bloat_review_plan,
        "build_review_plan",
        lambda root: {
            "summary": {
                "review_rows": 3,
                "large_review_rows": 2,
                "huge_review_rows": 1,
                "next_action": "review scripts",
            }
        },
    )
    monkeypatch.setattr(
        board.docs_inventory,
        "build_inventory",
        lambda root: {
            "summary": {
                "docs": 4,
                "total_doc_loc": 100,
                "large_doc_review_rows": 1,
                "stale_doc_review_rows": 0,
                "governance_missing": [],
            }
        },
    )
    monkeypatch.setattr(
        board.tests_inventory,
        "build_inventory",
        lambda root: {
            "summary": {
                "tests": 5,
                "total_test_loc": 200,
                "total_test_functions": 10,
                "large_test_review_rows": 0,
                "huge_test_review_rows": 0,
                "governance_missing": [],
            }
        },
    )
    monkeypatch.setattr(
        board.reports_analysis_inventory,
        "build_inventory",
        lambda root: {
            "summary": {
                "files": 6,
                "total_size_bytes": 1000,
                "large_file_review_rows": 0,
                "archive_candidates": 0,
                "governance_missing": [],
            }
        },
    )
    monkeypatch.setattr(
        board.package_cleanup_review_plan,
        "build_review_plan",
        lambda root: {"summary": {"review_rows": 0, "by_review_type": {}, "next_action": "ok"}},
    )
    monkeypatch.setattr(
        board.root_module_wrapper_lifecycle_plan,
        "build_wrapper_lifecycle_plan",
        lambda root: {
            "summary": {
                "wrapper_rows": 1,
                "guarded_docs_only_rows": 1,
                "retirement_candidate_rows": 0,
                "missing_compatibility_guard_rows": 0,
                "broken_wrapper_target_rows": 0,
                "python_import_blocked_rows": 0,
            }
        },
    )

    payload = board.build_status_board()
    summary = payload["summary"]

    assert summary["overall_status"] == "review"
    assert summary["top_review_surface"] == "scripts"
    assert summary["top_review_count"] == 3
    assert [row["surface"] for row in summary["review_queue"]] == ["scripts", "docs"]
    assert summary["blocker_queue"] == []


def test_exit_code_can_fail_on_blockers() -> None:
    clean_payload = {"summary": {"blocker_surfaces": 0}}
    dirty_payload = {"summary": {"blocker_surfaces": 1}}

    assert board.exit_code_for(dirty_payload, fail_on_blocker=False) == 0
    assert board.exit_code_for(clean_payload, fail_on_blocker=True) == 0
    assert board.exit_code_for(dirty_payload, fail_on_blocker=True) == 1
