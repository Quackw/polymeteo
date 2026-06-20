from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_strict_source_freshness_worklist as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_nowcast_replay_posture_marks_bucket_scale_mismatch() -> None:
    assert (
        board.nowcast_replay_posture(
            verdict="observed_trace_blocks_hotter_strategy_bucket",
            day_max_bucket=19,
            observed_bucket=64,
            strategy_bucket=92,
        )
        == "hotter_strategy_blocked_by_bucket_scale_mismatch"
    )


def test_day_max_bucket_uses_market_unit() -> None:
    assert board.nearest_market_bucket(19.0, "F") == 66
    assert (
        board.nowcast_replay_posture(
            verdict="observed_trace_blocks_hotter_strategy_bucket",
            day_max_bucket=66,
            observed_bucket=64,
            strategy_bucket=92,
        )
        == "hotter_strategy_blocked_but_observed_bucket_needs_daymax_recheck"
    )


def test_strict_source_freshness_worklist_targets_source_warning_rows(tmp_path, monkeypatch) -> None:
    evidence = tmp_path / "evidence.json"
    source_conflict = tmp_path / "source_conflict.json"
    source_reliability = tmp_path / "source_reliability.json"
    source_response = tmp_path / "source_response.json"
    out_json = tmp_path / "worklist.json"
    out_md = tmp_path / "worklist.md"
    out_csv = tmp_path / "worklist.csv"

    write_json(
        evidence,
        {
            "generated_at_utc": "2026-06-20T04:27:06+00:00",
            "rows": [
                {
                    "icao": "OPKC",
                    "city": "Karachi",
                    "local_date": "2026-06-20",
                    "strategy": "printed_bucket_market_lag_v2",
                    "evidence_status": "not_promotable",
                    "evidence_gaps": "brain_uncertain,source_warning,fallback_probability_surface",
                    "source_status": "warning",
                    "source_trust": "low_or_watch_weather_trust",
                    "strategy_bucket": 37,
                },
                {
                    "icao": "CLEAN",
                    "local_date": "2026-06-20",
                    "strategy": "probe",
                    "evidence_status": "review_only",
                    "evidence_gaps": "brain_uncertain",
                    "source_status": "ok",
                },
            ],
        },
    )
    write_json(
        source_conflict,
        {
            "rows": [
                {
                    "icao": "OPKC",
                    "city": "Karachi",
                    "status": "warning",
                    "conflict_class": "advisory_nowcast_conflict",
                    "source_flags": "consensus_sparse_support|nowcast_conflict",
                    "issues": "nowcast_conflict_advisory|preview_blocked",
                    "freshest_age_min": None,
                    "primary_observed_source": "metar",
                    "backup_observed_sources": ["wu", "pws"],
                    "day_max_c": 32.0,
                    "scanned_strikes": "29|30|31|32|33",
                    "expected_peak_window_local": "12:00-17:00",
                }
            ]
        },
    )
    write_json(source_reliability, {"rows": []})
    write_json(
        source_response,
        {
            "rows": [
                {
                    "icao": "OPKC",
                    "actual_bucket": 31,
                    "fastest_obs_age_min": 5,
                    "metar_observation_key": "04:00Z|31.0",
                    "wu_observation_key": "1781928275|31.0",
                    "thermal_movement": "post_peak_or_stalling",
                    "temperature_phase": "morning_build",
                    "warm60_c_h": 1.29,
                    "source_consistency_score": 0.92,
                    "observation_trust_score": 0.95,
                }
            ]
        },
    )

    monkeypatch.setattr(board, "EVIDENCE_JSON", evidence)
    monkeypatch.setattr(board, "SOURCE_CONFLICT_JSON", source_conflict)
    monkeypatch.setattr(board, "SOURCE_RELIABILITY_JSON", source_reliability)
    monkeypatch.setattr(board, "SOURCE_RESPONSE_JSON", source_response)
    monkeypatch.setattr(board, "OUTPUT_JSON", out_json)
    monkeypatch.setattr(board, "OUTPUT_MD", out_md)
    monkeypatch.setattr(board, "OUTPUT_CSV", out_csv)

    payload = board.build_payload()
    board.write_outputs(payload)

    assert payload["read_only"] is True
    assert payload["paper_only"] is True
    assert payload["orders_sent"] == 0
    assert payload["telegram_sent"] == 0
    assert payload["live_flags_changed"] is False
    assert payload["risk_limits_changed"] is False
    assert payload["trading_logic_changed"] is False
    assert payload["gate_changes"] is False
    assert payload["summary"]["source_warning_rows"] == 1
    assert payload["summary"]["by_priority"] == {"P1": 1}
    assert payload["summary"]["by_repair_lane"] == {"reconcile_nowcast_vs_observed_trace": 1}
    assert payload["summary"]["by_observed_trace_state"] == {"observed_bucket_below_strategy_bucket": 1}
    assert payload["summary"]["by_nowcast_replay_readiness"] == {"nowcast_replay_blocks_strategy_bucket": 1}
    assert payload["summary"]["by_nowcast_replay_verdict"] == {
        "observed_trace_blocks_hotter_strategy_bucket": 1
    }
    assert payload["summary"]["by_nowcast_replay_posture"] == {
        "hotter_strategy_blocked_but_observed_bucket_needs_daymax_recheck": 1
    }
    row = payload["rows"][0]
    assert row["icao"] == "OPKC"
    assert row["freshness_state"] == "fresh_enough"
    assert row["conflict_state"] == "nowcast_conflict_advisory"
    assert row["observed_bucket"] == 31
    assert row["strategy_bucket"] == 37
    assert row["observed_vs_strategy_bucket_delta"] == -6
    assert row["observed_trace_state"] == "observed_bucket_below_strategy_bucket"
    assert row["nowcast_replay_readiness"] == "nowcast_replay_blocks_strategy_bucket"
    assert row["nowcast_replay_verdict"] == "observed_trace_blocks_hotter_strategy_bucket"
    assert row["nowcast_replay_target_bucket"] == 31
    assert row["nowcast_replay_next_check"] == (
        "keep strategy bucket blocked and replay nowcast around the observed lower bucket"
    )
    assert row["actual_bucket_unit"] == "C"
    assert row["day_max_bucket"] == 32
    assert row["day_max_vs_strategy_bucket_delta"] == -5
    assert row["day_max_vs_observed_bucket_delta"] == 1
    assert (
        row["nowcast_replay_posture"]
        == "hotter_strategy_blocked_but_observed_bucket_needs_daymax_recheck"
    )
    assert "fresh observed-source age" in row["unblock_checks"]
    assert out_json.exists()
    assert out_md.exists()
    assert out_csv.exists()
