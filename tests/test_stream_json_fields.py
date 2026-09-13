import json

import pytest

from work.stream_json_fields import iter_mapping_fields, read_mapping_subset


def test_iter_mapping_fields_skips_large_unselected_values(tmp_path):
    path = tmp_path / "state.json"
    path.write_text(json.dumps({
        "active": {"a": {"value": 1}},
        "closed": [{"payload": "x" * 100_000}],
        "awaiting": {"b": {"value": 2}},
    }))
    assert list(iter_mapping_fields(path, {"active", "awaiting"})) == [
        ("active", "a", {"value": 1}),
        ("awaiting", "b", {"value": 2}),
    ]


def test_read_mapping_subset_keeps_metadata_and_selected_rows(tmp_path):
    path = tmp_path / "state.json"
    path.write_text(json.dumps({
        "schema_version": "v1",
        "station_days": {"A|2026-09-11": {"temp": 20}, "B|old": {"temp": 2}},
        "safety": {"paper_only": True},
        "history": ["x" * 100_000],
    }))
    assert read_mapping_subset(
        path,
        "station_days",
        {"A|2026-09-11"},
        value_fields={"schema_version", "safety"},
    ) == {
        "schema_version": "v1",
        "station_days": {"A|2026-09-11": {"temp": 20}},
        "safety": {"paper_only": True},
    }


def test_reader_rejects_truncated_json(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('{"active":{"a":{"value":1}},"closed":[')
    with pytest.raises(ValueError):
        list(iter_mapping_fields(path, {"active"}))


def test_reader_can_stop_after_requested_mapping(tmp_path):
    path = tmp_path / "state.json"
    path.write_text('{"active":{"a":{"value":1}},"closed":[')
    assert list(
        iter_mapping_fields(path, {"active"}, stop_after_fields=True)
    ) == [("active", "a", {"value": 1})]
