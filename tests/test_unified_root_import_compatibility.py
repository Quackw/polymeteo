from __future__ import annotations

import ast
import importlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _imported_names(module_path: str, imported_module: str) -> set[str]:
    tree = ast.parse((ROOT / module_path).read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == imported_module:
            names.update(alias.name for alias in node.names)
    return names


def test_polymeteo_unified_moscow_live_archive_import_contract() -> None:
    imported = _imported_names("polymeteo_unified.py", "legacy.project_moscow_live_archive")

    assert "append_moscow_live_archive_row" in imported

    module = importlib.import_module("legacy.project_moscow_live_archive")
    assert callable(module.append_moscow_live_archive_row)
    assert callable(module.load_moscow_live_archive)
    assert hasattr(module, "LIVE_ARCHIVE_PATH")


def test_polymeteo_unified_paris_tmin_telegram_import_contract() -> None:
    imported = _imported_names("polymeteo_unified.py", "legacy.project_paris_tmin_telegram")

    assert "build_paris_tmin_telegram_card" in imported

    module = importlib.import_module("legacy.project_paris_tmin_telegram")
    assert callable(module.build_paris_tmin_telegram_card)
    assert "build_paris_tmin_telegram_card" in module.__all__
