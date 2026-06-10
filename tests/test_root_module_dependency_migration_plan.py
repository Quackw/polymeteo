from __future__ import annotations

from pathlib import Path

from scripts import root_module_dependency_migration_plan as plan


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_split_importers_groups_paths_by_risk() -> None:
    grouped = plan.split_importers(
        [
            "consumer.py",
            "scripts/tool.py",
            "legacy/impl.py",
            "experiments/exp.py",
            "tests/test_old.py",
        ]
    )

    assert grouped["production"] == ["consumer.py"]
    assert grouped["script"] == ["scripts/tool.py"]
    assert grouped["relocated_internal"] == ["experiments/exp.py", "legacy/impl.py"]
    assert grouped["test"] == ["tests/test_old.py"]


def test_build_dependency_migration_plan_classifies_phases(tmp_path: Path) -> None:
    write(
        tmp_path / "docs" / "module-status.md",
        "\n".join(
            [
                "| `project_internal.py` | legacy_referenced | internal |",
                "| `project_script.py` | legacy_referenced | script |",
                "| `project_prod.py` | legacy_referenced | prod |",
                "| `project_moved.py` | experiment | wrapper |",
            ]
        ),
    )
    write(tmp_path / "project_internal.py", "def run(): return 1\n")
    write(tmp_path / "project_script.py", "def run(): return 1\n")
    write(tmp_path / "project_prod.py", "def run(): return 1\n")
    write(tmp_path / "project_moved.py", "from experiments.project_moved import *\n")
    write(tmp_path / "legacy" / "uses_internal.py", "from project_internal import run\n")
    write(tmp_path / "scripts" / "uses_script.py", "from project_script import run\n")
    write(tmp_path / "consumer.py", "from project_prod import run\n")
    write(tmp_path / "tests" / "test_internal.py", "from project_internal import run\n")

    payload = plan.build_dependency_migration_plan(
        tmp_path,
        tracked_files=[
            "docs/module-status.md",
            "project_internal.py",
            "project_script.py",
            "project_prod.py",
            "project_moved.py",
            "legacy/uses_internal.py",
            "scripts/uses_script.py",
            "consumer.py",
            "tests/test_internal.py",
        ],
    )
    rows = {row["module_path"]: row for row in payload["rows"]}

    assert rows["project_internal.py"]["migration_phase"] == "phase_2_relocated_internal_import_migration"
    assert rows["project_script.py"]["migration_phase"] == "phase_2_script_import_migration"
    assert rows["project_prod.py"]["migration_phase"] == "phase_3_root_dependency_migration"
    assert "project_moved.py" not in rows
    assert payload["summary"]["planned_modules"] == 3


def test_build_dependency_migration_plan_includes_wrapper_import_blockers(tmp_path: Path) -> None:
    write(
        tmp_path / "docs" / "module-status.md",
        "| `project_old.py` | legacy_referenced | wrapper with production refs |\n",
    )
    write(tmp_path / "project_old.py", "from legacy.project_old import *\n")
    write(tmp_path / "legacy" / "project_old.py", "def run(): return 1\n")
    write(tmp_path / "consumer.py", "from project_old import run\n")
    write(tmp_path / "scripts" / "tool.py", "import project_old\n")

    payload = plan.build_dependency_migration_plan(
        tmp_path,
        tracked_files=[
            "docs/module-status.md",
            "project_old.py",
            "legacy/project_old.py",
            "consumer.py",
            "scripts/tool.py",
        ],
    )
    row = payload["rows"][0]

    assert payload["summary"]["planned_modules"] == 1
    assert payload["summary"]["wrapper_in_place_rows"] == 1
    assert payload["summary"]["broken_wrapper_target_rows"] == 0
    assert row["recommended_action"] == "wrapper_import_migration_required"
    assert row["migration_phase"] == "phase_3_root_and_script_dependency_migration"
    assert row["wrapper_target"] == "legacy/project_old.py"
    assert row["wrapper_target_exists"] is True
    assert row["production_importers"] == "consumer.py"
    assert row["script_importers"] == "scripts/tool.py"


def test_migration_phase_prioritizes_combined_root_and_script_refs() -> None:
    assert (
        plan.migration_phase(production=["consumer.py"], script=["scripts/tool.py"], relocated_internal=[])
        == "phase_3_root_and_script_dependency_migration"
    )
    assert (
        plan.migration_phase(production=[], script=[], relocated_internal=["legacy/impl.py"])
        == "phase_2_relocated_internal_import_migration"
    )


def test_next_action_tracks_remaining_phase_priority() -> None:
    from collections import Counter

    assert plan.next_action_for_phases(Counter({"phase_2_relocated_internal_import_migration": 1})).startswith(
        "start with phase_2"
    )
    assert plan.next_action_for_phases(Counter({"phase_2_script_import_migration": 1})).startswith(
        "review script-only"
    )
    assert plan.next_action_for_phases(Counter({"phase_3_root_dependency_migration": 1})).startswith(
        "prepare root dependency"
    )
    assert plan.next_action_for_phases(Counter()) == "no dependency migration rows remain"
