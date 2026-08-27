from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from work.seal_large_runtime_journals import run


def projection(path: Path, offset: int) -> None:
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    connection.execute("INSERT INTO metadata VALUES('active_ledger_offset', ?)", (json.dumps(offset),))
    connection.commit()
    connection.close()


def test_projection_backed_ledger_is_sealed_and_offset_reset(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.jsonl"
    ledger.write_text('{"row":1}\n')
    database = tmp_path / "projection.sqlite3"
    projection(database, ledger.stat().st_size)
    proof = tmp_path / "latest.json"
    proof.write_text(json.dumps({"bounded_projection_mode": True}))
    payload = run({"targets": [{
        "name": "missed",
        "path": str(ledger),
        "lock_path": str(tmp_path / "worker.lock"),
        "min_bytes": 1,
        "proof_json": str(proof),
        "proof_field": "bounded_projection_mode",
        "proof_equals": True,
        "projection_sqlite": str(database),
    }]}, now=datetime(2026, 8, 27, tzinfo=timezone.utc))
    assert payload["sealed_count"] == 1
    assert ledger.read_bytes() == b""
    assert (tmp_path / "ledger.sealed.20260827T000000Z.jsonl").exists()
    connection = sqlite3.connect(database)
    value = connection.execute("SELECT value FROM metadata WHERE key='active_ledger_offset'").fetchone()[0]
    connection.close()
    assert json.loads(value) == 0


def test_unproven_or_incomplete_journal_is_not_changed(tmp_path: Path) -> None:
    ledger = tmp_path / "journal.jsonl"
    ledger.write_text('{"partial":')
    before = ledger.read_bytes()
    payload = run({"targets": [{
        "name": "unsafe",
        "path": str(ledger),
        "lock_path": str(tmp_path / "worker.lock"),
        "min_bytes": 1,
    }]})
    assert payload["rows"][0]["status"] == "incomplete_tail_skip"
    assert ledger.read_bytes() == before
