from __future__ import annotations

import gzip
import json
from pathlib import Path

from work import replay_weather_confirmed_rotation_cycle6_v1 as replay


def write_jsonl(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row) + "\n")


def test_compaction_keeps_gate_and_conflicting_authority_highs(tmp_path: Path) -> None:
    journal = tmp_path / "observations.jsonl"
    base = {
        "capture_generation_id": "generation-1",
        "observed_at_utc": "2026-08-12T12:00:02Z",
        "station": "RJTT",
        "local_date": "2026-08-12",
        "event_slug": "tokyo",
        "family": "CONDITIONAL_OVERSHOOT",
        "phase": "EXPECTED_PEAK_WINDOW",
        "fifth_layer_verdict": "HEATING_CONTINUES",
        "one_more_or_hotter_probability_given_snapshot": 0.9,
        "reasons": [],
        "source_authority_receipt": {
            "audit_verdict": "GREEN", "source_conflict": False,
            "potential_stale_source_conflict": False, "authorized_max_c": 30.0,
        },
    }
    conflict = {
        **base, "family": "CURRENT_REACHED",
        "source_authority_receipt": {
            **base["source_authority_receipt"], "authorized_max_c": 31.0,
        },
    }
    write_jsonl(journal, [base, conflict])
    contract = {
        "entry": {
            "allowed_phases": ["EXPECTED_PEAK_WINDOW"],
            "required_fifth_layer_verdict": "HEATING_CONTINUES",
            "minimum_one_more_or_hotter_probability": 0.8,
        }
    }
    architectures, counts = replay.compact_architectures([journal], contract)
    compact = architectures["generation-1"]
    rows = replay.materialize_architecture(compact)["observations"]
    assert counts["exact_gate_rows"] == 1
    assert len(compact["gate_rows"]) == 1
    assert len(compact["authority_highs"]) == 1
    highs = {
        row["source_authority_receipt"]["authorized_max_c"] for row in rows
        if row.get("source_authority_receipt")
    }
    assert highs == {30.0, 31.0}
    assert "candidate" not in compact["gate_rows"][0]


def test_read_json_any_reads_gzip(tmp_path: Path) -> None:
    path = tmp_path / "atomic.json.gz"
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        json.dump({"capture_generation_id": "g1"}, stream)
    assert replay.read_json_any(path)["capture_generation_id"] == "g1"


def test_atomic_paths_are_mtime_then_name_ordered(tmp_path: Path) -> None:
    later = tmp_path / "b.json.gz"
    earlier = tmp_path / "a.json.gz"
    later.write_bytes(b"x")
    earlier.write_bytes(b"x")
    earlier.touch()
    assert {path.name for path in replay.atomic_paths(tmp_path)} == {"a.json.gz", "b.json.gz"}
    assert replay.generation_from_atomic_path(tmp_path / "generation-1.json.gz") == "generation-1"
    assert replay.generation_from_atomic_path(tmp_path / "generation-2.json") == "generation-2"
