from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_market_lag_detector import build_payload, run_thermal_core_market_lag_detector


def test_market_lag_detector_finds_strong_and_late_lag(tmp_path: Path) -> None:
    source = tmp_path / "corridor.json"
    source.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "actual_market_bucket": 20,
                        "bucket_c": 20,
                        "city": "Seoul",
                        "icao": "RKSI",
                        "local_date": "2026-05-22",
                        "market_unit": "C",
                        "opportunity_timing": "tradable_now",
                        "side": "YES",
                        "thermal_core_corridor_decision": "pass_live_corridor",
                        "thermal_core_corridor_permission": "live_micro_candidate",
                        "thermal_core_corridor_price": 0.12,
                        "thermal_core_label": "confirmed_bucket_lag",
                        "thermal_core_upper_neighbor_yes_probability": 0.45,
                    },
                    {
                        "bucket_c": 30,
                        "city": "Shenzhen",
                        "icao": "ZGSZ",
                        "opportunity_timing": "missed_repricing_too_late",
                        "side": "YES",
                        "thermal_core_corridor_decision": "block",
                        "thermal_core_corridor_price": 0.0,
                        "thermal_core_label": "confirmed_bucket_lag",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    payload = build_payload(input_json=source, generated_at_utc="2026-05-22T12:00:00+00:00")

    assert payload["summary"]["live_ready_lag"] == 1
    assert payload["summary"]["missed_too_late"] == 1
    assert payload["rows"][0]["lag_strength"] == "strong_lag"


def test_market_lag_detector_writes_reports(tmp_path: Path) -> None:
    source = tmp_path / "corridor.json"
    out_json = tmp_path / "out.json"
    out_md = tmp_path / "out.md"
    out_csv = tmp_path / "out.csv"
    source.write_text('{"rows":[]}', encoding="utf-8")

    payload = run_thermal_core_market_lag_detector(
        input_json=source,
        output_json=out_json,
        output_md=out_md,
        output_csv=out_csv,
    )

    assert payload["summary"]["rows"] == 0
    assert out_json.exists()
    assert out_md.exists()
    assert out_csv.exists()
