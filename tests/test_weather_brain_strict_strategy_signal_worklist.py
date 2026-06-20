from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_strict_strategy_signal_worklist as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_strict_strategy_signal_worklist_reselects_bucket_from_observed_trace(tmp_path, monkeypatch) -> None:
    evidence = tmp_path / "evidence.json"
    source = tmp_path / "source.json"
    probability = tmp_path / "probability.json"
    alignment = tmp_path / "alignment.json"
    pre_flip = tmp_path / "pre_flip.json"
    out_json = tmp_path / "strategy.json"
    out_md = tmp_path / "strategy.md"
    out_csv = tmp_path / "strategy.csv"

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
                    "evidence_gaps": (
                        "brain_uncertain,source_warning,fallback_probability_surface,"
                        "missing_current_pre_helicopter_signal,strategy_contradicts_weather_brain"
                    ),
                    "strategy_decision": "lesson_only",
                    "strategy_blockers": "missing_current_pre_helicopter_signal",
                    "weather_brain_gate": "strategy_contradicts_weather_brain",
                    "strategy_bucket": 37,
                    "brain_primary_bucket": 35,
                    "brain_runner_buckets": [33, 34, 36],
                    "brain_verdict": "brain_uncertain",
                }
            ],
        },
    )
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "OPKC",
                    "local_date": "2026-06-20",
                    "strategy": "printed_bucket_market_lag_v2",
                    "observed_bucket": 31,
                    "observed_vs_strategy_bucket_delta": -6,
                    "nowcast_replay_readiness": "nowcast_replay_blocks_strategy_bucket",
                    "source_flags": "consensus_sparse_support|stale_metar",
                    "issues": "nowcast_conflict_advisory|preview_blocked",
                    "actual_bucket_unit": "C",
                    "day_max_c": 31.0,
                    "day_max_bucket": 31,
                    "day_max_vs_strategy_bucket_delta": -6,
                    "day_max_vs_observed_bucket_delta": 0,
                    "nowcast_replay_posture": "hotter_strategy_blocked_by_daymax_and_observed_trace",
                }
            ]
        },
    )
    write_json(
        probability,
        {
            "rows": [
                {
                    "icao": "OPKC",
                    "local_date": "2026-06-20",
                    "strategy": "printed_bucket_market_lag_v2",
                    "probability_surface_state": "herbie_current_surface",
                    "surface_repair_lane": "observed_trace_blocks_strategy_probability",
                    "probability_method": "herbie_probability_surface",
                    "herbie_surface_status": "matched_current_local_date",
                    "best_bucket": 34,
                }
            ]
        },
    )
    write_json(
        alignment,
        {
            "rows": [
                {
                    "icao": "OPKC",
                    "local_date": "2026-06-20",
                    "strategy": "printed_bucket_market_lag_v2",
                    "strategy_decision": "lesson_only",
                    "strategy_decision_reason": "local timing/heating path is late or spent",
                    "strategy_blockers": ["missing_current_pre_helicopter_signal"],
                    "weather_brain_gate": "strategy_contradicts_weather_brain",
                    "strategy_bucket": 37,
                    "brain_primary_bucket": 35,
                    "brain_runner_buckets": [33, 34, 36],
                    "brain_verdict": "brain_uncertain",
                }
            ]
        },
    )
    write_json(
        pre_flip,
        {
            "rows": [
                {
                    "icao": "OPKC",
                    "local_date": "2026-06-20",
                    "alert_status": "pre_flip_strong",
                    "entry_timing_state": "entry_window",
                    "brain_verdict": "brain_uncertain",
                    "signal_state": {
                        "status": "active",
                        "reasons": ["model_strategy_core_agree"],
                    },
                }
            ]
        },
    )

    monkeypatch.setattr(board, "EVIDENCE_JSON", evidence)
    monkeypatch.setattr(board, "SOURCE_FRESHNESS_JSON", source)
    monkeypatch.setattr(board, "PROBABILITY_JSON", probability)
    monkeypatch.setattr(board, "ALIGNMENT_JSON", alignment)
    monkeypatch.setattr(board, "PRE_FLIP_JSON", pre_flip)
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
    assert payload["summary"]["strategy_signal_rows"] == 1
    assert payload["summary"]["by_strategy_signal_lane"] == {
        "reselect_strategy_bucket_from_observed_trace": 1
    }
    assert payload["summary"]["by_reanchor_confirmation_state"] == {
        "blocked_by_nowcast_conflict": 1
    }

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert row["strategy_bucket"] == 37
    assert row["recommended_reanchor_bucket"] == 31
    assert row["reanchor_delta_from_strategy"] == -6
    assert row["reanchor_basis"] == "fresh_observed_trace_bucket"
    assert row["reanchor_guardrail"] == (
        "diagnostic_only_keep_strict_blocked_until_brain_source_probability_confirm"
    )
    assert row["reanchor_confirmation_state"] == "blocked_by_nowcast_conflict"
    assert row["reanchor_next_check"] == "replay nowcast against observed trace before paper review"
    assert row["brain_bucket_floor"] == 33
    assert row["brain_bucket_ceiling"] == 36
    assert row["observed_bucket"] == 31
    assert row["observed_vs_strategy_bucket_delta"] == -6
    assert row["observed_vs_brain_floor_delta"] == -2
    assert row["strategy_vs_brain_primary_delta"] == 2
    assert row["bucket_repair_state"] == "observed_below_and_strategy_above_weather_brain_band"
    assert row["brain_band_issue"] == "nowcast_conflict_band_above_observed_trace"
    assert row["brain_band_repair_lane"] == "replay_nowcast_against_observed_trace_before_band_promotion"
    assert row["probability_method"] == "herbie_probability_surface"
    assert row["herbie_surface_status"] == "matched_current_local_date"
    assert row["best_bucket"] == 34
    assert row["actual_bucket_unit"] == "C"
    assert row["day_max_c"] == 31.0
    assert row["day_max_bucket"] == 31
    assert row["day_max_vs_strategy_bucket_delta"] == -6
    assert row["day_max_vs_observed_bucket_delta"] == 0
    assert row["nowcast_replay_posture"] == "hotter_strategy_blocked_by_daymax_and_observed_trace"
    assert row["source_flags"] == "consensus_sparse_support|stale_metar"
    assert row["source_issues"] == "nowcast_conflict_advisory|preview_blocked"
    assert row["preflip_signal_status"] == "active"
    assert row["strategy_signal_lane"] == "reselect_strategy_bucket_from_observed_trace"
    assert row["next_safe_action"] == (
        "keep strict blocked and rebuild the strategy bucket from the fresh observed trace"
    )
    assert "observed bucket supports the strategy bucket" in row["unblock_checks"]
    assert out_json.exists()
    assert out_md.exists()
    assert out_csv.exists()


def test_strict_strategy_signal_worklist_reselects_when_trace_is_below_without_replay(tmp_path, monkeypatch) -> None:
    evidence = tmp_path / "evidence.json"
    source = tmp_path / "source.json"
    probability = tmp_path / "probability.json"
    alignment = tmp_path / "alignment.json"
    pre_flip = tmp_path / "pre_flip.json"
    out_json = tmp_path / "strategy.json"
    out_md = tmp_path / "strategy.md"
    out_csv = tmp_path / "strategy.csv"

    write_json(
        evidence,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "city": "Toronto",
                    "local_date": "2026-06-20",
                    "strategy": "pre_peak_stall_upper_NO",
                    "evidence_status": "not_promotable",
                    "evidence_gaps": "brain_uncertain,source_warning,fallback_probability_surface",
                    "strategy_decision": "watch_only",
                    "weather_brain_gate": "runner_visible_but_brain_uncertain",
                    "strategy_bucket": 24,
                    "brain_primary_bucket": 23,
                    "brain_runner_buckets": [21, 22, 24],
                    "brain_verdict": "brain_uncertain",
                }
            ],
        },
    )
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "local_date": "2026-06-20",
                    "strategy": "pre_peak_stall_upper_NO",
                    "observed_bucket": 19,
                    "observed_vs_strategy_bucket_delta": -5,
                    "observed_trace_state": "observed_bucket_below_strategy_bucket",
                    "nowcast_replay_readiness": "no_nowcast_replay_needed",
                    "source_flags": "consensus_sparse_support|stale_metar",
                    "issues": "medium_source_grade_C|preview_blocked",
                }
            ]
        },
    )
    write_json(
        probability,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "local_date": "2026-06-20",
                    "strategy": "pre_peak_stall_upper_NO",
                    "probability_surface_state": "herbie_current_surface",
                    "surface_repair_lane": "refresh_current_herbie_probability_surface",
                    "probability_method": "herbie_probability_surface",
                    "herbie_surface_status": "matched_current_local_date",
                    "best_bucket": 23,
                }
            ]
        },
    )
    write_json(
        alignment,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "local_date": "2026-06-20",
                    "strategy": "pre_peak_stall_upper_NO",
                    "strategy_decision": "watch_only",
                    "weather_brain_gate": "runner_visible_but_brain_uncertain",
                    "strategy_bucket": 24,
                    "brain_primary_bucket": 23,
                    "brain_runner_buckets": [21, 22, 24],
                    "brain_verdict": "brain_uncertain",
                }
            ]
        },
    )
    write_json(
        pre_flip,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "local_date": "2026-06-20",
                    "alert_status": "pre_flip_strong",
                    "entry_timing_state": "entry_window",
                    "signal_state": {"status": "active", "reasons": ["core_market_not_confirming_strategy"]},
                }
            ]
        },
    )

    monkeypatch.setattr(board, "EVIDENCE_JSON", evidence)
    monkeypatch.setattr(board, "SOURCE_FRESHNESS_JSON", source)
    monkeypatch.setattr(board, "PROBABILITY_JSON", probability)
    monkeypatch.setattr(board, "ALIGNMENT_JSON", alignment)
    monkeypatch.setattr(board, "PRE_FLIP_JSON", pre_flip)
    monkeypatch.setattr(board, "OUTPUT_JSON", out_json)
    monkeypatch.setattr(board, "OUTPUT_MD", out_md)
    monkeypatch.setattr(board, "OUTPUT_CSV", out_csv)

    payload = board.build_payload()

    assert payload["summary"]["by_strategy_signal_lane"] == {
        "reselect_strategy_bucket_from_observed_trace": 1
    }
    assert payload["summary"]["by_reanchor_confirmation_state"] == {
        "blocked_by_source_trust": 1
    }
    row = payload["rows"][0]
    assert row["observed_trace_state"] == "observed_bucket_below_strategy_bucket"
    assert row["nowcast_replay_readiness"] == "no_nowcast_replay_needed"
    assert row["strategy_signal_lane"] == "reselect_strategy_bucket_from_observed_trace"
    assert row["recommended_reanchor_bucket"] == 19
    assert row["reanchor_delta_from_strategy"] == -5
    assert row["reanchor_basis"] == "fresh_observed_trace_bucket"
    assert row["reanchor_guardrail"] == (
        "diagnostic_only_keep_strict_blocked_until_brain_source_probability_confirm"
    )
    assert row["reanchor_confirmation_state"] == "blocked_by_source_trust"
    assert row["reanchor_next_check"] == "clear stale/sparse source trust before paper review"
    assert row["brain_bucket_floor"] == 21
    assert row["brain_bucket_ceiling"] == 24
    assert row["observed_vs_brain_floor_delta"] == -2
    assert row["strategy_vs_brain_primary_delta"] == 1
    assert row["bucket_repair_state"] == "observed_below_weather_brain_floor"
    assert row["brain_band_issue"] == "low_trust_source_band_above_observed_trace"
    assert row["brain_band_repair_lane"] == "clear_source_trust_before_band_promotion"
