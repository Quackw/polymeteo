from __future__ import annotations

from pathlib import Path

from scripts.build_server_safe_package import ALLOWLIST


ROOT = Path(__file__).resolve().parents[1]


def test_server68_units_have_one_canonical_source_tree() -> None:
    unit_suffixes = {".service", ".timer", ".path", ".socket", ".target"}
    deploy = {
        path.name for path in (ROOT / "deploy/systemd").glob("*")
        if path.is_file() and path.suffix in unit_suffixes
    }
    legacy = {
        path.name for path in (ROOT / "ops/polymeteo/systemd").glob("*")
        if path.is_file() and path.suffix in unit_suffixes
    }
    assert not deploy.intersection(legacy)


def test_server_safe_package_uses_canonical_systemd_tree() -> None:
    assert "deploy/systemd" in ALLOWLIST
    assert "ops/polymeteo/systemd" not in ALLOWLIST
