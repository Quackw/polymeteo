import gzip
import json

from work.audit_mpmg_source_identity_v1 import audit


def _write(path, bundle):
    path.parent.mkdir(parents=True)
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        json.dump(bundle, stream)


def test_exact_reason_split_without_guessing_or_duplicate_selection(tmp_path) -> None:
    base_request = {
        "station": "MPMG", "local_date": "2026-08-14", "market_unit": "C",
        "native_unit": "C", "previous_max_native": 31, "new_max_native": 32,
        "request_id": "r1",
    }
    incomplete = {
        "request": base_request,
        "validation": {"status": "NO_EVIDENCE", "reasons": ["atomic_event_source_incomplete"]},
        "atomic_probability_passport": {"capture_generation_id": "g1", "events": [{
            "icao": "MPMG", "local_date": "2026-08-14", "capture_generation_id": "g1",
            "source_status": "source_missing", "source_missing": ["model_values"],
        }]},
    }
    missing = {
        "request": {**base_request, "request_id": "r2"},
        "validation": {"status": "NO_EVIDENCE", "reasons": ["exact_station_date_event_missing_or_duplicate"]},
        "atomic_probability_passport": {"capture_generation_id": "g2", "events": []},
        "ladder_summary": {"targets": 0},
    }
    _write(tmp_path / "a" / "evidence_bundle.json.gz", incomplete)
    _write(tmp_path / "b" / "evidence_bundle.json.gz", missing)
    result = audit(sorted(tmp_path.glob("*/evidence_bundle.json.gz")))
    assert result["reason_codes"] == {
        "MODEL_VALUES_NEVER_CAPTURED": 1,
        "ZERO_STATION_DATE_EVENTS": 1,
    }
    assert result["zero_event_count"] == 1
    assert result["ambiguous_event_count"] == 0
    assert result["usable_count"] == 0
