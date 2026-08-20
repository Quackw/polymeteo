from work.run_canonical_event_ledger_snapshot_v1 import sha256, stable_copy


def test_stable_copy_preserves_exact_source_and_hash(tmp_path):
    source = tmp_path / "source.json"
    destination = tmp_path / "run" / "snapshot.json"
    source.write_text('{"value":1}\n', encoding="utf-8")

    digest = stable_copy(source, destination)

    assert destination.read_bytes() == source.read_bytes()
    assert digest == sha256(source) == sha256(destination)
