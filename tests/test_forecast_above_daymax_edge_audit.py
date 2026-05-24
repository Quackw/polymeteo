from __future__ import annotations

import json
from pathlib import Path

from scripts.forecast_above_daymax_edge_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_build_payload_splits_edge_candidate_from_hard_risk(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    corridor = tmp_path / "corridor.json"
    degraded = tmp_path / "degraded.json"
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "EFHK",
                    "city": "Helsinki",
                    "source_grade": "C",
                    "fastest_obs_age_min": 4,
                    "actual_bucket": "18",
                    "actual_bucket_scanned": True,
                    "scanned_strikes": "18|19|20",
                    "topology_status": "quote_rows_present",
                    "open_child_market_count": 3,
                    "source_flags": "closeout_mode|forecast_above_daymax_after_peak|forecast_stale",
                    "issues": "forecast_above_daymax_post_peak_edge|medium_source_grade_C_advisory",
                },
                {
                    "icao": "ZGSZ",
                    "city": "Shenzhen",
                    "source_grade": "C",
                    "fastest_obs_age_min": 5,
                    "actual_bucket": "31",
                    "actual_bucket_scanned": True,
                    "scanned_strikes": "31|32|33",
                    "topology_status": "quote_rows_present",
                    "open_child_market_count": 3,
                    "source_flags": "closeout_mode|forecast_above_daymax_after_peak|taf_conflict",
                    "issues": "source_conflict|medium_source_grade_C",
                },
            ]
        },
    )
    write_json(
        corridor,
        {
            "rows": [
                {
                    "icao": "EFHK",
                    "thermal_core_label": "post_peak_upper_NO",
                    "side": "NO",
                    "thermal_core_corridor_decision": "pass_shadow_corridor",
                }
            ]
        },
    )
    write_json(degraded, {"rows": [{"icao": "EFHK", "promotion_lane": "watch"}, {"icao": "ZGSZ", "promotion_lane": "source_degraded"}]})

    payload = build_payload(
        source_json=source,
        corridor_json=corridor,
        degraded_json=degraded,
        generated_at_utc="2026-05-24T13:30:00+00:00",
    )

    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert by_icao["EFHK"]["classification"] == "post_peak_upper_no_edge_candidate"
    assert by_icao["EFHK"]["shadow_rows"] == 1
    assert by_icao["ZGSZ"]["classification"] == "hard_forecast_above_source_risk"
    assert by_icao["ZGSZ"]["hard_blockers"] == "taf_conflict"
    assert payload["summary"]["edge_candidate_count"] == 1
    assert payload["summary"]["hard_risk_count"] == 1
