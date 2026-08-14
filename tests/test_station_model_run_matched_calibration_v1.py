from __future__ import annotations

from datetime import datetime, timezone

from scripts.build_station_model_run_matched_calibration_v1 import (
    build_rows,
    select_causal_run_pairs,
)


def model_row(
    model: str,
    *,
    cycle: str,
    generated: str,
    value: float,
    coverage: str,
    first: int,
    last: int,
) -> dict:
    return {
        "icao": "RCSS",
        "local_date": "2026-07-09",
        "model": model,
        "tz": "Asia/Taipei",
        "cycle_utc": cycle,
        "generated_at_utc": generated,
        "tmax_c": value,
        "coverage_status": coverage,
        "full_day_coverage": coverage == "full_day",
        "first_local_hour": first,
        "last_local_hour": last,
        "lead_count": 3 if coverage == "partial_day" else 8,
    }


def test_builder_reconstructs_only_coexisting_exact_run_pairs(tmp_path):
    rows = [
        model_row(
            "ifs", cycle="2026-07-08T18:00:00+00:00",
            generated="2026-07-09T01:00:00+00:00", value=31.0,
            coverage="full_day", first=2, last=23,
        ),
        model_row(
            "aifs", cycle="2026-07-08T18:00:00+00:00",
            generated="2026-07-09T02:00:00+00:00", value=32.0,
            coverage="full_day", first=2, last=20,
        ),
        model_row(
            "aifs", cycle="2026-07-09T00:00:00+00:00",
            generated="2026-07-09T08:00:00+00:00", value=33.0,
            coverage="partial_day", first=8, last=20,
        ),
        # Arrives after the station day ended and must never become training.
        model_row(
            "ifs", cycle="2026-07-09T18:00:00+00:00",
            generated="2026-07-09T16:01:00+00:00", value=99.0,
            coverage="partial_day", first=20, last=23,
        ),
    ]

    pairs = select_causal_run_pairs(rows)
    signatures = pairs[("RCSS", "2026-07-09")]

    assert set(signatures) == {
        "aifs:+2:full_day:2-20|ifs:+2:full_day:2-23",
        "aifs:+8:partial_day:8-20|ifs:+2:full_day:2-23",
    }
    assert all(
        pair["ifs"]["tmax_c"] != 99.0 for pair in signatures.values()
    )


def test_builder_joins_frozen_truth_without_changing_identity(tmp_path):
    pairs = select_causal_run_pairs([
        model_row(
            "ifs", cycle="2026-07-08T18:00:00+00:00",
            generated="2026-07-09T01:00:00+00:00", value=31.0,
            coverage="full_day", first=2, last=23,
        ),
        model_row(
            "aifs", cycle="2026-07-09T00:00:00+00:00",
            generated="2026-07-09T08:00:00+00:00", value=33.0,
            coverage="partial_day", first=8, last=20,
        ),
    ])
    truth_path = tmp_path / "RCSS_forecast_error_memory.csv"
    truth_path.write_text("frozen\n", encoding="utf-8")
    truth = {
        ("RCSS", "2026-07-09"): ({
            "actual_official_tmax_c": "35.0",
            "official_source_family": "wu_web_history_station_observations",
            "official_available_at_utc": "2026-07-10T04:00:00+00:00",
            "official_availability_basis": "frozen_truth",
            "official_source_payload_sha256": "a" * 64,
            "official_observation_ids": "RCSS",
            "official_observation_names": "Taipei/Songshan",
            "official_observation_count": "48",
            "station_timezone": "Asia/Taipei",
        }, truth_path, "b" * 64),
    }

    result = build_rows(pairs, truth)

    assert len(result["RCSS"]) == 1
    row = result["RCSS"][0]
    assert row["anchor_tmax_c"] == 32.0
    assert row["forecast_error_c"] == 3.0
    assert row["official_source_payload_sha256"] == "a" * 64
    assert row["truth_artifact_sha256"] == "b" * 64
    assert row["anchor_run"] == "exact_station_day_run_signature_v1"
