from pathlib import Path

from scripts.polymeteo_2_0_tooling_readiness import (
    ModuleSpec,
    ToolSpec,
    module_row,
    summarize,
    tool_row,
)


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
