from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path

import pytest

from work.seal_shadow_patch_artifacts import eligible, restore, seal_one


def make_source(root: Path, name: str = "20260727T1410Z") -> Path:
    source = root / name
    source.mkdir(parents=True)
    (source / "RKPK.png").write_bytes(b"busan-patch")
    (source / "nested").mkdir()
    (source / "nested/ZBAA.png").write_bytes(b"beijing-patch")
    return source


def test_seal_quarantines_only_after_verified_archive_and_restores(tmp_path: Path) -> None:
    source = make_source(tmp_path / "patches")
    archive_root = tmp_path / "archive"
    quarantine_root = tmp_path / "quarantine"

    row = seal_one(source, archive_root, quarantine_root)

    assert row["status"] == "sealed_quarantined"
    assert row["member_count"] == 2
    assert not source.exists()
    assert Path(row["archive"]).is_file()
    assert Path(row["quarantine"]).is_dir()
    manifest = Path(row["archive"]).with_suffix(".manifest.json")
    assert json.loads(manifest.read_text())["restore_verified"] is True

    restored = tmp_path / "restored"
    result = restore(manifest, restored)
    assert result["status"] == "restored"
    assert (restored / "RKPK.png").read_bytes() == b"busan-patch"
    assert (restored / "nested/ZBAA.png").read_bytes() == b"beijing-patch"


def test_destination_conflict_fails_without_moving_source(tmp_path: Path) -> None:
    source = make_source(tmp_path / "patches")
    archive_root = tmp_path / "archive"
    conflict = archive_root / "2026/07/27/20260727T1410Z.tar.gz"
    conflict.parent.mkdir(parents=True)
    conflict.write_bytes(b"existing")

    with pytest.raises(RuntimeError, match="destination conflict"):
        seal_one(source, archive_root, tmp_path / "quarantine")

    assert source.is_dir()


def test_eligible_requires_timestamp_directory_and_age(tmp_path: Path) -> None:
    old = make_source(tmp_path, "20260727T1410Z")
    fresh = make_source(tmp_path, "20260827T1410Z")
    ignored = make_source(tmp_path, "not-a-timestamp")
    now = datetime.now(timezone.utc)
    old_time = (now - timedelta(days=8)).timestamp()
    os.utime(old, (old_time, old_time))

    assert eligible(tmp_path, 168, now) == [old]
    assert fresh not in eligible(tmp_path, 168, now)
    assert ignored not in eligible(tmp_path, 168, now)
