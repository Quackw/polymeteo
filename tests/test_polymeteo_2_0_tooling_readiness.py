from pathlib import Path
from types import SimpleNamespace

from scripts.polymeteo_2_0_tooling_readiness import (
    ModuleSpec,
    ToolSpec,
    herbie_runtime_import_check,
    module_row,
    summarize,
    tool_row,
    first_existing_path,
)


def test_inaccessible_optional_fallback_does_not_block_tool_discovery(monkeypatch, tmp_path):
    blocked = tmp_path / "restricted" / "conda"
    available = tmp_path / "conda"
    available.touch()
    original_exists = Path.exists

    def exists(path):
        if path == blocked:
            raise PermissionError("unavailable optional path")
        return original_exists(path)

    monkeypatch.setattr(Path, "exists", exists)
    assert first_existing_path([None, blocked, available]) == available
    assert first_existing_path([blocked]) is None


def test_module_row_reports_builtin_import_ready():
    row = module_row(
        ModuleSpec(
            module="json",
            category="testing",
            importance="critical",
            purpose="unit test fixture",
            install_hint="stdlib",
        )
    )

    assert row["available"] is True
    assert row["ready"] is True


def test_module_row_uses_project_runtime_when_current_python_misses_module(monkeypatch, tmp_path):
    runtime_python = tmp_path / ".venv" / "bin" / "python"
    runtime_python.parent.mkdir(parents=True)
    runtime_python.write_text("", encoding="utf-8")
    runtime_python.chmod(0o755)

    monkeypatch.setattr(
        "scripts.polymeteo_2_0_tooling_readiness.PROJECT_RUNTIME_PYTHON",
        runtime_python,
    )
    monkeypatch.setattr(
        "scripts.polymeteo_2_0_tooling_readiness.module_import_check_with_python",
        lambda spec, python_path: (True, "9.0.3"),
    )

    row = module_row(
        ModuleSpec(
            module="definitely_missing_in_current_python_polymeteo",
            category="testing",
            importance="critical",
            purpose="unit test fixture",
            install_hint="project venv",
        )
    )

    assert row["available"] is True
    assert row["ready"] is True
    assert row["path"] == str(runtime_python)
    assert row["version"] == "9.0.3"


def test_tool_row_uses_fallback_path_when_not_on_path():
    row = tool_row(
        ToolSpec(
            tool_id="python_fallback",
            label="python fallback",
            category="runtime",
            importance="critical",
            command="definitely-not-a-real-command-polymeteo",
            version_args=("--version",),
            purpose="unit test fixture",
            install_hint="stdlib",
            fallback_paths=(Path(__import__("sys").executable),),
        )
    )

    assert row["available"] is True
    assert row["ready"] is True
    assert row["path"]


def test_summarize_blocks_on_critical_missing_before_recommended():
    summary = summarize(
        [
            {"label": "critical tool", "importance": "critical", "ready": False, "category": "runtime"},
            {"label": "recommended tool", "importance": "recommended", "ready": False, "category": "data"},
            {"label": "optional tool", "importance": "optional", "ready": False, "category": "data"},
        ]
    )

    assert summary["verdict"] == "blocked"
    assert summary["critical_missing"] == ["critical tool"]
    assert summary["recommended_missing"] == ["recommended tool"]


def test_summarize_marks_usable_with_only_recommended_gaps():
    summary = summarize(
        [
            {"label": "critical tool", "importance": "critical", "ready": True, "category": "runtime"},
            {"label": "recommended tool", "importance": "recommended", "ready": False, "category": "data"},
        ]
    )

    assert summary["verdict"] == "usable_with_gaps"


def test_herbie_runtime_import_check_prefers_project_runtime(monkeypatch, tmp_path):
    runtime_python = tmp_path / "bin" / "python"
    runtime_python.parent.mkdir(parents=True)
    runtime_python.write_text("", encoding="utf-8")
    runtime_python.chmod(0o755)

    monkeypatch.setattr(
        "scripts.polymeteo_2_0_tooling_readiness.resolve_herbie_runtime_python",
        lambda: runtime_python,
    )
    monkeypatch.setattr(
        "scripts.polymeteo_2_0_tooling_readiness.run_version",
        lambda executable, args: (True, "herbie=2026.1"),
    )

    row = herbie_runtime_import_check()

    assert row["ready"] is True
    assert row["path"] == str(runtime_python)
    assert row["label"] == "herbie runtime imports"


def test_herbie_runtime_import_check_reports_missing_runtime_without_conda(monkeypatch):
    monkeypatch.setattr(
        "scripts.polymeteo_2_0_tooling_readiness.resolve_herbie_runtime_python",
        lambda: None,
    )
    monkeypatch.setattr(
        "scripts.polymeteo_2_0_tooling_readiness.CONDA_PATH",
        Path("/definitely/missing/conda"),
    )

    row = herbie_runtime_import_check()

    assert row["ready"] is False
    assert row["label"] == "herbie runtime imports"
    assert "no project runtime" in row["version"]
