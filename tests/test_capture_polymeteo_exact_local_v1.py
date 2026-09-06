from __future__ import annotations

import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "capture_polymeteo_exact_local_v1",
    ROOT / "work/capture_polymeteo_exact_local_v1.py",
)
module = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(module)
exact = module.exact
CONTRACT = json.loads((ROOT / "config/polymeteo_exact_local_v1.json").read_text())


def atomic_payload() -> dict:
    rows = []
    probabilities = []
    for token, label, low, high, probability, ask in (
        ("yes-29", "29", 28.5, 29.5, 0.20, 0.10),
        ("yes-30", "30", 29.5, 30.5, 0.55, 0.30),
        ("yes-31", "31", 30.5, 31.5, 0.20, 0.10),
    ):
        rows.append({
            "side": "YES", "token_id": token, "bucket_label": label,
            "bucket_interval_c": {"low": low, "high": high},
            "captured_at_utc": "2026-09-07T08:30:00+00:00",
            "book_hash": f"book-{token}", "order_min_size": 5,
            "asks_top": [{"price": ask, "size": 100}],
        })
        probabilities.append({"bucket_label": label, "probability": probability})
    return {
        "capture_generation_id": "generation",
        "captured_at_utc": "2026-09-07T08:30:00+00:00",
        "events": [{
            "icao": "TEST", "city": "Test City", "local_date": "2026-09-07",
            "captured_at_utc": "2026-09-07T08:30:00+00:00",
            "model": {
                "forecast_models": ["ifs", "aifs"],
                "calibration_method": "run_matched_all_time",
                "calibration_sample_size": 25,
                "calibration_source_sha256": "sha",
                "calibration_compatibility": {
                    "status": "PROVEN", "forecast_run_signature": "signature",
                },
            },
            "probability_surface": {
                "status": "available", "interval_topology": "complete", "rows": probabilities,
            },
            "market_ladder": rows,
        }],
    }


def test_atomic_adapter_joins_calibrated_surface_and_books() -> None:
    registry = {"TEST": {"source_status": "PROVEN", "station_timezone": "UTC"}}
    snapshots = exact.adapt_atomic_passport(atomic_payload(), registry)
    assert len(snapshots) == 1
    snapshot = snapshots[0]
    assert snapshot["calibration_status"] == "PROVEN"
    assert snapshot["independent_model_families"] == 2
    assert snapshot["buckets"][1]["model_probability"] == 0.55
    assert snapshot["buckets"][1]["quote"]["asks_top"][0]["price"] == 0.30


def test_archive_is_windowed_deduplicated_and_settled() -> None:
    registry = {"TEST": {"source_status": "PROVEN", "station_timezone": "UTC"}}
    incoming = exact.adapt_atomic_passport(atomic_payload(), registry)
    archive, counts = module.update_archive(
        {}, incoming, CONTRACT,
        {"yes-29": (0.0, "2026-09-08T00:00:00+00:00"),
         "yes-30": (1.0, "2026-09-08T00:00:00+00:00"),
         "yes-31": (0.0, "2026-09-08T00:00:00+00:00")},
    )
    assert counts == {"observed": 1, "in_frozen_window": 1, "added": 1, "settled": 1}
    again, repeated = module.update_archive(archive, incoming, CONTRACT, {})
    assert repeated["added"] == 0
    assert len(again["snapshots"]) == 1
    assert again["snapshots"][0]["official_settlement"]["winning_token_id"] == "yes-30"
