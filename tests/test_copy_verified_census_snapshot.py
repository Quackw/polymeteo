import hashlib
import json

import pytest

from work.copy_verified_census_snapshot import snapshot


def publish(source, manifest, rows, cohort="cohort-1"):
    raw = "".join(json.dumps(row) + "\n" for row in rows).encode()
    source.write_bytes(raw)
    manifest.write_text(json.dumps({
        "cohort_id": cohort,
        "emitted_rows": len(rows),
        "signals_sha256": hashlib.sha256(raw).hexdigest(),
        "pre_filter_census": True,
    }))


def test_snapshot_copies_stable_pair_and_reuses_same_publication(tmp_path):
    source = tmp_path / "source.jsonl"
    manifest = tmp_path / "manifest.json"
    target = tmp_path / "snapshot"
    publish(source, manifest, [{"row": 1}, {"row": 2}])
    first = snapshot(source, manifest, target, chunk_bytes=4)
    first_mtime = (target / "prefilter_signals.jsonl").stat().st_mtime_ns
    second = snapshot(source, manifest, target, chunk_bytes=4)
    assert first["mode"] == "copied_stable_published_snapshot"
    assert second["mode"] == "reused_published_snapshot"
    assert (target / "prefilter_signals.jsonl").read_bytes() == source.read_bytes()
    assert (target / "prefilter_manifest.json").read_bytes() == manifest.read_bytes()
    assert (target / "prefilter_signals.jsonl").stat().st_mtime_ns == first_mtime


def test_new_manifest_replaces_both_snapshot_members(tmp_path):
    source = tmp_path / "source.jsonl"
    manifest = tmp_path / "manifest.json"
    target = tmp_path / "snapshot"
    publish(source, manifest, [{"row": 1}])
    snapshot(source, manifest, target, chunk_bytes=4)
    publish(source, manifest, [{"row": 1}, {"row": 2}], cohort="cohort-2")
    result = snapshot(source, manifest, target, chunk_bytes=4)
    assert result["cohort_id"] == "cohort-2"
    assert (target / "prefilter_signals.jsonl").read_bytes() == source.read_bytes()


def test_manifest_without_proof_fields_is_rejected(tmp_path):
    source = tmp_path / "source.jsonl"
    manifest = tmp_path / "manifest.json"
    source.write_text("{}\n")
    manifest.write_text("{}")
    with pytest.raises(ValueError, match="lacks"):
        snapshot(source, manifest, tmp_path / "snapshot")


def test_systemd_unit_uses_verified_snapshot_helper():
    unit = (
        __import__("pathlib").Path(__file__).resolve().parents[1]
        / "deploy/systemd/weather-degree-transition-accounting-shadow.service"
    ).read_text()
    assert "copy_verified_census_snapshot.py" in unit
    assert "cp --reflink" not in unit
    assert "MemoryMax=384M" in unit
    assert "PrivateNetwork=true" in unit
