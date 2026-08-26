from __future__ import annotations

import importlib
from pathlib import Path

from project_paths import BASE_DIR


RUNTIME_CONTRACTS = BASE_DIR / "config/root_python_runtime_contracts.txt"
WRAPPER_MANIFEST = BASE_DIR / "config/root_python_compatibility_wrappers.txt"
CANONICAL_SMOKE_MODULES = (
    "analysis.project_nightly_system_audit",
    "core.bot_minute_runtime",
    "core.project_runtime",
    "evidence.project_temperature_truth",
    "gates.project_resolution_guard",
    "legacy.night_runner",
    "monitoring.project_monitoring",
    "sources.project_wu_history_confirm",
    "trading.project_auto_paper_executor",
    "trading.project_trading",
)


def manifest_entries(path: Path) -> set[str]:
    return {
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }


def test_root_contains_only_runtime_contract_python_modules() -> None:
    root_python = {path.name for path in BASE_DIR.glob("*.py")}
    assert root_python == manifest_entries(RUNTIME_CONTRACTS)
    assert manifest_entries(WRAPPER_MANIFEST) == set()


def test_representative_canonical_modules_import_directly() -> None:
    for module_name in CANONICAL_SMOKE_MODULES:
        assert importlib.import_module(module_name).__name__ == module_name
