from __future__ import annotations

from pathlib import Path

from scripts import root_module_graph_migration_plan as plan


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_group_and_blast_radius_classification() -> None:
    assert plan.group_id_for("project_paris_tmin_market.py", ["project_paris_tmin_telegram.py"], []) == "paris_tmin_chain"
    assert plan.group_id_for("project_moscow_live_archive.py", ["polymeteo_unified.py"], []) == "unified_runtime_chain"
    assert plan.blast_radius_for(["polymeteo_unified.py"], []) == "high_unified_runtime_import"
    assert plan.blast_radius_for(["project_trade_feed.py"], ["scripts/pkg.py"]) == "medium_root_and_script_imports"


def test_build_graph_migration_plan_groups_remaining_blockers(tmp_path: Path) -> None:
    write(
        tmp_path / "docs" / "module-status.md",
        "\n".join(
            [
                "| `project_paris_tmin_market.py` | legacy_referenced | market |",
                "| `project_paris_tmin_telegram.py` | legacy_referenced | telegram |",
                "| `project_moscow_live_archive.py` | legacy_referenced | moscow |",
            ]
        ),
    )
    write(tmp_path / "project_paris_tmin_market.py", "def normalize_tmin_market_label(value): return value\n")
    write(tmp_path / "project_paris_tmin_telegram.py", "from project_paris_tmin_market import normalize_tmin_market_label\n")
    write(tmp_path / "project_moscow_live_archive.py", "def load_moscow_live_archive(): return []\n")
    write(tmp_path / "polymeteo_unified.py", "from project_moscow_live_archive import load_moscow_live_archive\n")
    write(tmp_path / "scripts" / "pkg.py", "from project_paris_tmin_market import normalize_tmin_market_label\n")
    write(tmp_path / "tests" / "test_market.py", "from project_paris_tmin_market import normalize_tmin_market_label\n")
    write(tmp_path / "tests" / "test_unified_root_import_compatibility.py", "def test_guard(): pass\n")

    payload = plan.build_graph_migration_plan(
        tmp_path,
        tracked_files=[
            "docs/module-status.md",
            "project_paris_tmin_market.py",
            "project_paris_tmin_telegram.py",
            "project_moscow_live_archive.py",
            "polymeteo_unified.py",
            "scripts/pkg.py",
            "tests/test_market.py",
            "tests/test_unified_root_import_compatibility.py",
        ],
    )

    rows = {row["module_path"]: row for row in payload["rows"]}
    assert payload["summary"]["groups"] == 2
    assert rows["project_moscow_live_archive.py"]["blast_radius"] == "high_unified_runtime_import"
    assert rows["project_moscow_live_archive.py"]["next_safe_step"].startswith("compatibility guard present")
    assert rows["project_paris_tmin_market.py"]["group_id"] == "paris_tmin_chain"
    assert rows["project_paris_tmin_market.py"]["direct_dependent_modules"] == "project_paris_tmin_telegram"
    assert payload["summary"]["next_action"].startswith("migrate Paris Tmin market helper")


def test_next_safe_step_blocks_unified_runtime_moves_first() -> None:
    assert plan.next_safe_step({"production_importers": "polymeteo_unified.py", "module_path": "project_x.py"}, group_size=1).startswith(
        "do not move yet"
    )
    assert plan.next_safe_step(
        {"production_importers": "polymeteo_unified.py", "module_path": "project_x.py"},
        group_size=1,
        unified_guard_present=True,
    ).startswith("compatibility guard present")


def test_next_action_when_only_high_blast_rows_remain(tmp_path: Path) -> None:
    write(
        tmp_path / "docs" / "module-status.md",
        "\n".join(
            [
                "| `project_paris_tmin_telegram.py` | legacy_referenced | telegram |",
                "| `project_moscow_live_archive.py` | legacy_referenced | moscow |",
            ]
        ),
    )
    write(tmp_path / "project_paris_tmin_telegram.py", "def build_paris_tmin_telegram_card(): return ''\n")
    write(tmp_path / "project_moscow_live_archive.py", "def load_moscow_live_archive(): return []\n")
    write(
        tmp_path / "polymeteo_unified.py",
        "\n".join(
            [
                "from project_paris_tmin_telegram import build_paris_tmin_telegram_card",
                "from project_moscow_live_archive import load_moscow_live_archive",
            ]
        ),
    )
    write(tmp_path / "tests" / "test_unified_root_import_compatibility.py", "def test_guard(): pass\n")

    payload = plan.build_graph_migration_plan(
        tmp_path,
        tracked_files=[
            "docs/module-status.md",
            "project_paris_tmin_telegram.py",
            "project_moscow_live_archive.py",
            "polymeteo_unified.py",
            "tests/test_unified_root_import_compatibility.py",
        ],
    )

    assert payload["summary"]["by_blast_radius"] == {"high_unified_runtime_import": 2}
    assert payload["summary"]["next_action"].startswith("only high-blast unified import wrappers remain")
