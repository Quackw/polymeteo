from __future__ import annotations

from scripts import run_red_city_repair_batch as red_batch


def test_seoul_closeout_rca_rows_extract_only_mismatches() -> None:
    rows = red_batch.seoul_closeout_rca_rows(
        [
            {
                "local_date": "2026-03-01",
                "closeout_status": "matched_iem_market",
                "market_winning_bucket": "22°",
                "iem_rksi_bucket": "22",
            },
            {
                "local_date": "2026-03-02",
                "closeout_status": "closeout_mismatch_review",
                "market_winning_bucket": "23°",
                "iem_rksi_bucket": "22",
                "iem_rksi_max_c": "22.4",
                "iem_rksi_observation_count": "24",
            },
        ]
    )

    assert len(rows) == 1
    assert rows[0]["local_date"] == "2026-03-02"
    assert rows[0]["classification"] == "market_iem_closeout_mismatch"
    assert rows[0]["review_priority"] == "P0"


def test_thin_base_gap_rows_require_onboarding_artifacts(monkeypatch) -> None:
    monkeypatch.setattr(red_batch, "artifact_exists", lambda _path: False)
    rows = red_batch.thin_base_gap_rows(
        audit_rows=[
            {
                "icao": "KATL",
                "in_station_config": "true",
                "in_ui_active": "true",
                "source_url_has_icao": "true",
                "wu_location_matches_icao": "true",
                "daily_rows": "25",
                "forecast_error_rows": "24",
                "runtime_snapshot_days": "0",
                "closeout_evidence_status": "not_required_for_current_audit",
            }
        ],
        board_rows=[
            {
                "icao": "KATL",
                "source_proof_status": "missing_closeout_proof",
            }
        ],
    )

    atlanta = next(row for row in rows if row["icao"] == "KATL")
    assert atlanta["config_ok"] == "true"
    assert atlanta["daily_rows"] == "25"
    assert "market_history" in atlanta["missing_artifacts"]
    assert "shadow_journal" in atlanta["missing_artifacts"]
    assert atlanta["next_actions"].startswith("backfill_daily_and_forecast_history_to_30_plus")
