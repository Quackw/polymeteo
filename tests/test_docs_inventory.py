from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts import docs_inventory as inventory


def write_file(path: Path, text: str, *, mtime: datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    ts = mtime.timestamp()
    os.utime(path, (ts, ts))


def test_category_for_core_doc_types() -> None:
    assert inventory.category_for("docs/repo-layout.md") == "governance"
    assert inventory.category_for("docs/archive/old.md") == "archive"
    assert inventory.category_for("docs/research/idea.md") == "research"
    assert inventory.category_for("docs/MICRO_LIVE_SERVER_RUNBOOK.md") == "runbook"
    assert inventory.category_for("docs/LIVE_SYSTEM_CONTRACT.md") == "policy_or_contract"
    assert inventory.category_for("docs/POLYMETEO_2_0_PLAN.md") == "plan"
    assert inventory.category_for("docs/audit_report.md") == "audit_or_review"


def test_recommended_action_keeps_governance_and_flags_large_or_stale() -> None:
    assert inventory.recommended_action_for(
        path="docs/repo-layout.md",
        category="governance",
        loc=1,
        age_days=999,
    ) == ("keep_governance", "required governance doc")
    assert inventory.recommended_action_for(
        path="docs/archive/old.md",
        category="archive",
        loc=999,
        age_days=999,
    )[0] == "keep_archive"
    assert inventory.recommended_action_for(
        path="docs/large.md",
        category="general",
        loc=inventory.LARGE_DOC_LINES,
        age_days=1,
    )[0] == "review_large_doc"
    assert inventory.recommended_action_for(
        path="docs/HANDOFF_CURRENT.md",
        category="general",
        loc=inventory.LARGE_DOC_LINES,
        age_days=1,
    )[0] == "keep_reviewed_large_doc"
    assert inventory.recommended_action_for(
        path="docs/stale.md",
        category="general",
        loc=1,
        age_days=inventory.STALE_DOC_DAYS,
    )[0] == "review_stale_doc"


def test_build_inventory_summarizes_docs_and_governance(tmp_path: Path) -> None:
    now = datetime(2026, 6, 10, tzinfo=timezone.utc)
    write_file(tmp_path / "docs" / "repo-layout.md", "# Repo\n", mtime=now - timedelta(days=300))
    write_file(tmp_path / "docs" / "REPO_GOVERNANCE_CONTRACT.md", "# Contract\n", mtime=now)
    write_file(tmp_path / "docs" / "module-status.md", "# Modules\n", mtime=now)
    write_file(tmp_path / "docs" / "script-catalog.md", "# Scripts\n", mtime=now)
    write_file(tmp_path / "docs" / "WEATHER_BRAIN_FILTER_POLICY.md", "# Policy\n", mtime=now)
    write_file(tmp_path / "docs" / "PROJECT_STRUCTURE_MAP.md", "# Map\n", mtime=now)
    write_file(tmp_path / "docs" / "CANONICAL_SMOKE_LIST.md", "# Smoke\n", mtime=now)
    write_file(tmp_path / "docs" / "archive" / "old.md", "# Old\n", mtime=now - timedelta(days=300))
    write_file(
        tmp_path / "docs" / "large.md",
        "\n".join(["line"] * (inventory.LARGE_DOC_LINES + 1)),
        mtime=now,
    )
    write_file(tmp_path / "docs" / "stale.md", "# Stale\n", mtime=now - timedelta(days=181))

    tracked = [
        "docs/repo-layout.md",
        "docs/REPO_GOVERNANCE_CONTRACT.md",
        "docs/module-status.md",
        "docs/script-catalog.md",
        "docs/WEATHER_BRAIN_FILTER_POLICY.md",
        "docs/PROJECT_STRUCTURE_MAP.md",
        "docs/CANONICAL_SMOKE_LIST.md",
        "docs/archive/old.md",
        "docs/large.md",
        "docs/stale.md",
    ]
    payload = inventory.build_inventory(tmp_path, now=now, tracked_files=tracked)
    summary = payload["summary"]

    assert summary["docs"] == 10
    assert summary["governance_missing"] == []
    assert summary["large_doc_review_rows"] == 1
    assert summary["stale_doc_review_rows"] == 1
    assert summary["reviewed_large_doc_rows"] == 0
    assert summary["archive_doc_rows"] == 1
    assert summary["largest_docs"][0]["path"] == "docs/large.md"


def test_reviewed_large_doc_does_not_count_as_active_review(tmp_path: Path) -> None:
    now = datetime(2026, 6, 10, tzinfo=timezone.utc)
    write_file(
        tmp_path / "docs" / "HANDOFF_CURRENT.md",
        "\n".join(["line"] * (inventory.LARGE_DOC_LINES + 1)),
        mtime=now,
    )
    write_file(
        tmp_path / "docs" / "new_large.md",
        "\n".join(["line"] * (inventory.LARGE_DOC_LINES + 1)),
        mtime=now,
    )

    payload = inventory.build_inventory(
        tmp_path,
        now=now,
        tracked_files=["docs/HANDOFF_CURRENT.md", "docs/new_large.md"],
    )
    summary = payload["summary"]
    by_path = {row["path"]: row for row in payload["rows"]}

    assert summary["large_doc_review_rows"] == 1
    assert summary["reviewed_large_doc_rows"] == 1
    assert by_path["docs/HANDOFF_CURRENT.md"]["recommended_action"] == "keep_reviewed_large_doc"
    assert by_path["docs/new_large.md"]["recommended_action"] == "review_large_doc"


def test_exit_code_can_fail_on_governance_gap() -> None:
    clean_payload = {"summary": {"governance_missing": []}}
    dirty_payload = {"summary": {"governance_missing": ["docs/repo-layout.md"]}}

    assert inventory.exit_code_for(dirty_payload, fail_on_governance_gap=False) == 0
    assert inventory.exit_code_for(clean_payload, fail_on_governance_gap=True) == 0
    assert inventory.exit_code_for(dirty_payload, fail_on_governance_gap=True) == 1
