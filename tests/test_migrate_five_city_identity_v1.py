import importlib.util
import json
from pathlib import Path
import sqlite3

import pytest


SCRIPT = Path(__file__).parents[1] / "outputs/server68_load_repair_20260911/migrate_five_city_identity_v1.py"
SPEC = importlib.util.spec_from_file_location("migrate_five_city_identity_v1", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def make_db(path: Path, identity: str = "old") -> None:
    with sqlite3.connect(path) as db:
        db.executescript(
            "CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT);"
            "CREATE TABLE runs(id TEXT PRIMARY KEY,source_at TEXT,ready_at TEXT,mode TEXT,body BLOB);"
        )
        db.executemany(
            "INSERT INTO meta VALUES(?,?)",
            [("identity", identity), ("activation", "activation"), ("cursor", "cursor"), ("history", "history")],
        )
        db.execute("INSERT INTO runs VALUES(?,?,?,?,?)", ("id", "at", "ready", "mode", b"body"))


def test_migration_preserves_history_and_makes_verified_backup(tmp_path):
    database = tmp_path / "journal.sqlite"
    make_db(database)
    receipt = MODULE.migrate(
        database,
        tmp_path / "run.lock",
        tmp_path / "backup.sqlite",
        tmp_path / "receipt.json",
        "pilot_v2",
        "old",
        "new",
        "2026-09-11T00:00:00+00:00",
    )
    assert receipt["source_history_unchanged"] is True
    assert receipt["backup_verified"] is True
    with sqlite3.connect(database) as db:
        meta = dict(db.execute("SELECT key,value FROM meta"))
        rows = list(db.execute("SELECT * FROM runs"))
    with sqlite3.connect(tmp_path / "backup.sqlite") as db:
        backup_meta = dict(db.execute("SELECT key,value FROM meta"))
        backup_rows = list(db.execute("SELECT * FROM runs"))
    assert meta["identity"] == "new"
    assert meta["activation"] == "activation"
    assert meta["cursor"] == "cursor"
    assert meta["history"] == "history"
    assert backup_meta["identity"] == "old"
    assert rows == backup_rows
    assert json.loads((tmp_path / "receipt.json").read_text())["new_identity"] == "new"


def test_migration_fails_closed_on_wrong_identity(tmp_path):
    database = tmp_path / "journal.sqlite"
    make_db(database)
    with pytest.raises(AssertionError, match="unexpected_old_identity"):
        MODULE.migrate(
            database,
            tmp_path / "run.lock",
            tmp_path / "backup.sqlite",
            tmp_path / "receipt.json",
            "pilot_v2",
            "wrong",
            "new",
            "2026-09-11T00:00:00+00:00",
        )
    with sqlite3.connect(database) as db:
        assert dict(db.execute("SELECT key,value FROM meta"))["identity"] == "old"


def test_migration_refuses_existing_artifacts(tmp_path):
    database = tmp_path / "journal.sqlite"
    make_db(database)
    (tmp_path / "backup.sqlite").touch()
    with pytest.raises(FileExistsError):
        MODULE.migrate(
            database,
            tmp_path / "run.lock",
            tmp_path / "backup.sqlite",
            tmp_path / "receipt.json",
            "pilot_v2",
            "old",
            "new",
            "2026-09-11T00:00:00+00:00",
        )
