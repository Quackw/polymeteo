from __future__ import annotations

import json
from pathlib import Path

from scripts.audit_server174_root_crontab import audit


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((ROOT / "config" / "server174_root_crontab_manifest_v1.json").read_text(encoding="utf-8"))


def canonical_crontab() -> str:
    return "\n".join(
        f"{job['schedule']} cd {MANIFEST['working_directory']} && {job['command_contains']}"
        for job in MANIFEST["jobs"]
    )


def test_canonical_crontab_is_proven() -> None:
    result = audit(canonical_crontab(), MANIFEST)
    assert result["status"] == "PROVEN"
    assert result["entry_count"] == 9
    assert result["unregistered_entries"] == []
    assert MANIFEST["working_directory"] == "/opt/polymeteo_releases/current"


def test_duplicate_direct_fast_quote_writer_is_broken() -> None:
    text = canonical_crontab() + "\n*/10 * * * * python3 scripts/weather_market_inertia_fast_quote_radar.py"
    result = audit(text, MANIFEST)
    assert result["status"] == "BROKEN"
    assert result["prohibited_fragments_found"] == ["weather_market_inertia_fast_quote_radar.py"]
    assert len(result["unregistered_entries"]) == 1
