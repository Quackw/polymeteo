from __future__ import annotations

from pathlib import Path

from scripts import root_module_usage_audit as audit


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_parse_module_status_reads_documented_statuses(tmp_path: Path) -> None:
    status_doc = tmp_path / "docs" / "module-status.md"
    write(
        status_doc,
        "\n".join(
            [
                "| Module | Status | Notes |",
                "| --- | --- | --- |",
                "| `project_active.py` | active_helper | used |",
                "| `project_old.py` | legacy_unused | old |",
            ]
        ),
    )

    assert audit.parse_module_status(status_doc) == {
        "project_active.py": "active_helper",
        "project_old.py": "legacy_unused",
    }


def test_build_usage_audit_maps_imports_and_text_references(tmp_path: Path) -> None:
    write(tmp_path / "docs" / "module-status.md", "| `project_active.py` | active_helper | used |\n")
    write(tmp_path / "project_active.py", "def run():\n    return 1\n")
    write(tmp_path / "project_unused.py", "if __name__ == '__main__':\n    pass\n")
    write(tmp_path / "consumer.py", "from project_active import run\n")
    write(tmp_path / "docs" / "notes.md", "Manual reference to project_active.py\n")

    payload = audit.build_usage_audit(
        tmp_path,
        tracked_files=[
            "docs/module-status.md",
            "project_active.py",
            "project_unused.py",
            "consumer.py",
            "docs/notes.md",
        ],
    )
    rows = {row["module_path"]: row for row in payload["rows"]}

    assert payload["summary"]["root_project_modules"] == 2
    assert rows["project_active.py"]["documented_status"] == "active_helper"
    assert rows["project_active.py"]["python_import_count"] == 1
    assert rows["project_active.py"]["text_reference_count"] == 1
    assert rows["project_active.py"]["classification_signal"] == "active_documented_with_refs"
    assert rows["project_unused.py"]["classification_signal"] == "missing_module_status"
    assert rows["project_unused.py"]["has_main_guard"] is True


def test_classification_signal_is_conservative() -> None:
    assert (
        audit.classification_signal("legacy_unused", import_count=1, text_count=0, has_status=True)
        == "legacy_unused_has_refs"
    )
    assert (
        audit.classification_signal("experiment", import_count=0, text_count=0, has_status=True)
        == "experiment_no_observed_refs"
    )
    assert audit.classification_signal("", import_count=0, text_count=0, has_status=False) == "missing_module_status"


def test_reference_maps_extracts_project_tokens_once_per_file(tmp_path: Path) -> None:
    write(tmp_path / "docs" / "notes.md", "project_alpha.py and project_alpha plus project_beta")
    write(tmp_path / "project_alpha.py", "pass\n")
    write(tmp_path / "project_beta.py", "pass\n")

    imports, text_refs = audit.reference_maps(
        tmp_path,
        tracked_files=["docs/notes.md", "project_alpha.py", "project_beta.py"],
        module_names=["project_alpha", "project_beta"],
    )

    assert imports == {"project_alpha": [], "project_beta": []}
    assert text_refs == {
        "project_alpha": ["docs/notes.md"],
        "project_beta": ["docs/notes.md"],
    }


def test_exit_code_can_fail_on_missing_module_status() -> None:
    clean_payload = {"summary": {"missing_module_status_rows": 0}}
    dirty_payload = {"summary": {"missing_module_status_rows": 1}}

    assert audit.exit_code_for(dirty_payload, fail_on_missing_status=False) == 0
    assert audit.exit_code_for(clean_payload, fail_on_missing_status=True) == 0
    assert audit.exit_code_for(dirty_payload, fail_on_missing_status=True) == 1
