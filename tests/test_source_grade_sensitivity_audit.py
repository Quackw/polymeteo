from __future__ import annotations

import json
from pathlib import Path

from scripts.source_grade_sensitivity_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_build_payload_splits_grade_advisory_from_hard_grade(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    degraded = tmp_path / "degraded.json"
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "LTAC",
                    "city": "Ankara",
                    "source_grade": "C",
                    "fastest_obs_age_min": 3,
                    "actual_bucket": "16",
                    "actual_bucket_scanned": True,
                    "scanned_strikes": "15|16|17",
                    "topology_status": "quote_rows_present",
                    "open_child_market_count": 3,
                    "source_flags": "closeout_mode|forecast_stale|model_cycle_stale|nowcast_conflict",
                    "issues": "medium_source_grade_C_advisory|nowcast_conflict_advisory",
                },
                {
                    "icao": "LLBG",
                    "city": "Tel Aviv",
                    "source_grade": "C",
                    "fastest_obs_age_min": 1,
                    "actual_bucket": "25",
                    "actual_bucket_scanned": True,
                    "scanned_strikes": "24|25|26",
                    "topology_status": "quote_rows_present",
                    "open_child_market_count": 3,
                    "source_flags": "closeout_mode|pws_metar_divergence|forecast_stale",
                    "issues": "medium_source_grade_C|source_conflict",
                },
                {
                    "icao": "EDDM",
                    "city": "Munich",
                    "source_grade": "C",
                    "fastest_obs_age_min": 4,
                    "actual_bucket": "30",
                    "actual_bucket_scanned": True,
                    "scanned_strikes": "28|29|30",
                    "topology_status": "tokenized_but_closed_or_paused",
                    "open_child_market_count": 0,
                    "source_flags": "closeout_mode|forecast_above_daymax_after_peak",
                    "issues": "medium_source_grade_C_advisory|forecast_above_daymax_post_peak_edge",
                },
            ]
        },
    )
    write_json(
        degraded,
        {
            "rows": [
                {"icao": "LTAC", "promotion_lane": "watch"},
                {"icao": "LLBG", "promotion_lane": "source_degraded"},
                {"icao": "EDDM", "promotion_lane": "market_closed"},
            ]
        },
    )

    payload = build_payload(
        source_json=source,
        degraded_json=degraded,
        generated_at_utc="2026-05-24T13:00:00+00:00",
    )

    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert by_icao["LTAC"]["classification"] == "grade_c_advisory"
    assert by_icao["LLBG"]["classification"] == "hard_grade_c"
    assert by_icao["EDDM"]["classification"] == "grade_c_advisory"
    assert "pws_metar_divergence" in by_icao["LLBG"]["blockers"]
    assert payload["summary"]["grade_advisory_or_candidate_count"] == 2
    assert payload["summary"]["hard_grade_count"] == 1
