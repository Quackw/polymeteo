from datetime import datetime, timezone
import json
import os
from pathlib import Path

import pytest

from scripts.repair.archive_satellite_patches_v1 import archive_day, inventory, restore


def patch(base, date="20260801T1200Z", name="TEST.png", content=b"image"):
    p = base / date / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(content)
    os.utime(p, (1785542400, 1785542400))
    return p


def test_archive_is_lossless_reversible_and_dry_run_preserves_original(tmp_path):
    base = tmp_path / "patches"
    files = [patch(base), patch(base, name="OTHER.png", content=b"other" * 100)]
    expected = {p.relative_to(base): (p.read_bytes(), p.stat().st_mtime_ns) for p in files}
    archive = tmp_path / "archive/day.tar.gz"
    assert archive_day(base, files, archive)["applied"] is False
    assert all(p.exists() for p in files) and not archive.exists()
    result = archive_day(base, files, archive, apply=True)
    assert result["removed_files"] == 2 and not any(p.exists() for p in files)
    restored = tmp_path / "restored"
    restore(archive, restored)
    for name, (raw, mtime) in expected.items():
        assert (restored / name).read_bytes() == raw
        assert (restored / name).stat().st_mtime_ns == mtime
    assert archive_day(base, [], archive, apply=True)["removed_files"] == 0


def test_corrupted_archive_cannot_remove_remaining_original(tmp_path):
    base = tmp_path / "patches"
    p = patch(base)
    raw = p.read_bytes()
    archive = tmp_path / "day.tar.gz"
    archive_day(base, [p], archive, apply=True)
    p = patch(base, content=raw)
    archive.write_bytes(b"corrupt")
    with pytest.raises(Exception):
        archive_day(base, [p], archive, apply=True)
    assert p.read_bytes() == raw


def test_hot_dates_symlinks_and_late_modified_files_are_excluded(tmp_path):
    base = tmp_path / "patches"
    old = patch(base)
    hot = patch(base, date="20260906T1200Z")
    linked = patch(base, date="20260802T1200Z")
    linked.unlink()
    linked.symlink_to(old)
    modified = patch(base, date="20260803T1200Z")
    os.utime(modified, (1788739200, 1788739200))
    result = inventory(base, datetime(2026, 8, 31, tzinfo=timezone.utc))
    assert result == {"20260801": [old]}
    assert hot.exists()


def test_restore_does_not_overwrite_different_file(tmp_path):
    base = tmp_path / "patches"
    p = patch(base)
    archive = tmp_path / "day.tar.gz"
    archive_day(base, [p], archive, apply=True)
    patch(base, content=b"newer")
    with pytest.raises(ValueError):
        restore(archive, base)
    assert p.read_bytes() == b"newer"
