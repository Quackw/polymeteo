from __future__ import annotations

from pathlib import Path

from scripts import root_module_relocation_plan as plan


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ref_bucket_classifies_reference_paths() -> None:
    assert plan.ref_bucket("tests/test_project.py") == "test"
    assert plan.ref_bucket("docs/module-status.md") == "doc"
    assert plan.ref_bucket("scripts/tool.py") == "script"
    assert plan.ref_bucket("polymeteo_unified.py") == "production"


def test_build_relocation_plan_splits_test_only_and_production_blocked(tmp_path: Path) -> None:
    write(
        tmp_path / "docs" / "module-status.md",
        "\n".join(
            [
                "| `project_exp.py` | experiment | test only |",
                "| `project_old.py` | legacy_referenced | prod ref |",
                "| `project_active.py` | active_helper | keep |",
            ]
        ),
    )
    write(tmp_path / "project_exp.py", "def run():\n    return 1\n")
    write(tmp_path / "project_old.py", "def run():\n    return 2\n")
    write(tmp_path / "project_active.py", "def run():\n    return 3\n")
    write(tmp_path / "tests" / "test_exp.py", "from project_exp import run\n")
    write(tmp_path / "consumer.py", "from project_old import run\n")

    payload = plan.build_relocation_plan(
        tmp_path,
        tracked_files=[
            "docs/module-status.md",
            "project_exp.py",
            "project_old.py",
            "project_active.py",
            "tests/test_exp.py",
            "consumer.py",
        ],
    )
    rows = {row["module_path"]: row for row in payload["rows"]}

    assert payload["summary"]["planned_modules"] == 2
    assert rows["project_exp.py"]["recommended_action"] == "wrapper_candidate_test_only_refs"
    assert rows["project_exp.py"]["proposed_home"] == "experiments/"
    assert rows["project_exp.py"]["wrapper_required"] is True
    assert rows["project_old.py"]["recommended_action"] == "defer_dependency_migration_required"
    assert rows["project_old.py"]["production_import_count"] == 1
    assert "project_active.py" not in rows


def test_build_relocation_plan_detects_existing_wrapper(tmp_path: Path) -> None:
    write(tmp_path / "docs" / "module-status.md", "| `project_exp.py` | experiment | moved |\n")
    write(
        tmp_path / "project_exp.py",
        "from experiments.project_exp import *  # noqa\n"
        "from experiments.project_exp import run\n",
    )
    write(tmp_path / "experiments" / "project_exp.py", "def run():\n    return 1\n")
    write(tmp_path / "tests" / "test_exp.py", "from project_exp import run\n")

    payload = plan.build_relocation_plan(
        tmp_path,
        tracked_files=[
            "docs/module-status.md",
            "project_exp.py",
            "experiments/project_exp.py",
            "tests/test_exp.py",
        ],
    )
    row = payload["rows"][0]

    assert row["recommended_action"] == "wrapper_in_place_verify_and_keep"
    assert row["wrapper_target"] == "experiments/project_exp.py"
    assert row["blockers"] == "implementation_already_relocated_keep_compat_path"
    assert payload["summary"]["relocated_wrapper_rows"] == 1
    assert payload["summary"]["test_only_candidate_rows"] == 0


def test_recommended_action_never_marks_rows_move_ready() -> None:
    action, move_ready, blockers = plan.recommended_action("legacy_unused", production_refs=0, script_refs=0, test_refs=0)

    assert action == "wrapper_candidate_no_import_refs"
    assert move_ready is False
    assert blockers == "manual_review_before_move"
