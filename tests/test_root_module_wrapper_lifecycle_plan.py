from __future__ import annotations

from pathlib import Path

from scripts import root_module_wrapper_lifecycle_plan as plan


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_lifecycle_state_prioritizes_broken_and_import_blockers() -> None:
    assert plan.lifecycle_state_for(
        wrapper_target_exists=False,
        python_import_count=0,
        text_reference_count=0,
        compatibility_guard_present=True,
    )[0] == "broken_wrapper_target"
    assert plan.lifecycle_state_for(
        wrapper_target_exists=True,
        python_import_count=1,
        text_reference_count=0,
        compatibility_guard_present=True,
    )[0] == "python_import_blocked"


def test_lifecycle_state_requires_guard_before_retirement() -> None:
    assert plan.lifecycle_state_for(
        wrapper_target_exists=True,
        python_import_count=0,
        text_reference_count=0,
        compatibility_guard_present=False,
    )[0] == "missing_compatibility_guard"
    assert plan.lifecycle_state_for(
        wrapper_target_exists=True,
        python_import_count=0,
        text_reference_count=2,
        compatibility_guard_present=True,
    )[0] == "guarded_docs_only"
    assert plan.lifecycle_state_for(
        wrapper_target_exists=True,
        python_import_count=0,
        text_reference_count=0,
        compatibility_guard_present=True,
    )[0] == "retirement_candidate"


def test_build_wrapper_lifecycle_plan_classifies_guarded_docs_only(tmp_path: Path) -> None:
    write(tmp_path / "docs" / "module-status.md", "| `project_old.py` | legacy_referenced | moved |\n")
    write(
        tmp_path / "project_old.py",
        "from legacy import project_old as _impl\n"
        "globals().update({name: getattr(_impl, name) for name in dir(_impl) if not name.startswith('_')})\n",
    )
    write(tmp_path / "legacy" / "project_old.py", "def run():\n    return 1\n")
    write(
        tmp_path / "tests" / "test_root_compatibility_wrappers.py",
        'WRAPPER_TARGETS = {"project_old": "legacy.project_old"}\n',
    )
    write(tmp_path / "docs" / "runbook.md", "Use project_old.py only as a compatibility path.\n")

    payload = plan.build_wrapper_lifecycle_plan(
        tmp_path,
        tracked_files=[
            "docs/module-status.md",
            "project_old.py",
            "legacy/project_old.py",
            "tests/test_root_compatibility_wrappers.py",
            "docs/runbook.md",
        ],
    )

    row = payload["rows"][0]
    assert row["lifecycle_state"] == "guarded_docs_only"
    assert row["compatibility_guard_present"] is True
    assert row["python_import_count"] == 0
    assert row["text_reference_count"] == 1
    assert payload["summary"]["guarded_docs_only_rows"] == 1


def test_build_wrapper_lifecycle_plan_treats_legacy_try_fallback_as_guarded(tmp_path: Path) -> None:
    write(tmp_path / "docs" / "module-status.md", "| `project_old.py` | legacy_referenced | moved |\n")
    write(tmp_path / "project_old.py", "from legacy.project_old import *\n")
    write(tmp_path / "legacy" / "project_old.py", "def run():\n    return 1\n")
    write(
        tmp_path / "tests" / "test_root_compatibility_wrappers.py",
        'WRAPPER_TARGETS = {"project_old": "legacy.project_old"}\n',
    )
    write(
        tmp_path / "app.py",
        "try:\n"
        "    from legacy.project_old import run\n"
        "except ModuleNotFoundError:\n"
        "    from project_old import run\n",
    )

    payload = plan.build_wrapper_lifecycle_plan(
        tmp_path,
        tracked_files=[
            "docs/module-status.md",
            "project_old.py",
            "legacy/project_old.py",
            "tests/test_root_compatibility_wrappers.py",
            "app.py",
        ],
    )

    row = payload["rows"][0]
    assert row["lifecycle_state"] == "guarded_docs_only"
    assert row["python_import_count"] == 0
    assert row["compatibility_fallback_import_count"] == 1
    assert row["fallback_import_samples"] == "app.py"


def test_build_wrapper_lifecycle_plan_finds_retirement_candidate(tmp_path: Path) -> None:
    write(tmp_path / "docs" / "module-status.md", "| `project_old.py` | legacy_referenced | moved |\n")
    write(tmp_path / "project_old.py", "from legacy.project_old import *\n")
    write(tmp_path / "legacy" / "project_old.py", "def run():\n    return 1\n")
    write(
        tmp_path / "tests" / "test_root_compatibility_wrappers.py",
        'WRAPPER_TARGETS = {"project_old": "legacy.project_old"}\n',
    )

    payload = plan.build_wrapper_lifecycle_plan(
        tmp_path,
        tracked_files=[
            "docs/module-status.md",
            "project_old.py",
            "legacy/project_old.py",
            "tests/test_root_compatibility_wrappers.py",
        ],
    )

    assert payload["rows"][0]["lifecycle_state"] == "retirement_candidate"
    assert payload["summary"]["retirement_candidate_rows"] == 1


def test_build_wrapper_lifecycle_plan_finds_missing_guard(tmp_path: Path) -> None:
    write(tmp_path / "docs" / "module-status.md", "| `project_old.py` | legacy_referenced | moved |\n")
    write(tmp_path / "project_old.py", "from legacy.project_old import *\n")
    write(tmp_path / "legacy" / "project_old.py", "def run():\n    return 1\n")

    payload = plan.build_wrapper_lifecycle_plan(
        tmp_path,
        tracked_files=[
            "docs/module-status.md",
            "project_old.py",
            "legacy/project_old.py",
        ],
    )

    assert payload["rows"][0]["lifecycle_state"] == "missing_compatibility_guard"
    assert payload["summary"]["missing_compatibility_guard_rows"] == 1
    assert plan.exit_code_for(payload, fail_on_missing_guard=True) == 1
