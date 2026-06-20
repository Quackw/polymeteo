from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_strict_evidence_quality_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_strict_evidence_quality_board_joins_open_entry_evidence(tmp_path, monkeypatch) -> None:
    blocker = tmp_path / "blocker.json"
    strict = tmp_path / "strict.json"
    decision = tmp_path / "decision.json"
    source = tmp_path / "source.json"
    core = tmp_path / "core.json"
    alignment = tmp_path / "alignment.json"
    pre_flip = tmp_path / "pre_flip.json"
    out_json = tmp_path / "evidence.json"
    out_md = tmp_path / "evidence.md"
    out_csv = tmp_path / "evidence.csv"

    write_json(
        blocker,
        {
            "generated_at_utc": "2026-06-20T04:18:06+00:00",
            "summary": {"actual_entry_window_rows": 2},
            "rows": [
                {
                    "rank": 1,
                    "icao": "OPKC",
                    "city": "Karachi",
                    "local_date": "2026-06-20",
                    "strategy": "printed_bucket_market_lag_v2",
                    "city_timing_status": "entry_window",
                    "window_blocker_class": "strategy_not_selected",
                    "paper_permission": "paper_blocked_by_weather_brain",
                    "paper_outcome": "paper_pending_truth",
                    "strategy_bucket": 37,
                },
                {
                    "rank": 2,
                    "icao": "VILK",
                    "city": "Lucknow",
                    "local_date": "2026-06-20",
                    "strategy": "printed_bucket_market_lag_v2",
                    "city_timing_status": "entry_window",
                    "window_blocker_class": "strategy_not_selected",
                    "paper_permission": "paper_blocked_by_signal_state",
                    "paper_outcome": "paper_pending_truth",
                    "strategy_bucket": 37,
                },
            ],
        },
    )
    write_json(
        strict,
        {
            "generated_at_utc": "2026-06-20T04:21:40+00:00",
            "summary": {"strict_paper_signal_candidates": 0},
            "rows": [
                {
                    "icao": "OPKC",
                    "local_date": "2026-06-20",
                    "strategy": "printed_bucket_market_lag_v2",
                    "current_brain_verdict": "brain_uncertain",
                    "current_source_trust": "low_or_watch_weather_trust",
                    "preflip_candidate_core_confidence": "core_confidence_low",
                    "preflip_candidate_probability_method": "fallback_forecast_bucket_normal",
                    "preflip_candidate_market_verdict": "core_probability_too_low",
                    "weather_brain_gate": "strategy_contradicts_weather_brain",
                    "strategy_decision": "blocked_by_strategy_rule",
                    "strategy_blockers": [
                        "not_paper_live_rehearsal:blocked_for_money",
                        "missing_current_pre_helicopter_signal",
                    ],
                    "preflip_model_quality_only": True,
                },
                {
                    "icao": "VILK",
                    "local_date": "2026-06-20",
                    "strategy": "printed_bucket_market_lag_v2",
                    "current_brain_verdict": "brain_uncertain",
                    "current_source_trust": "medium_weather_trust",
                    "preflip_candidate_core_confidence": "core_confidence_medium",
                    "preflip_candidate_probability_method": "fallback_forecast_bucket_normal",
                    "preflip_candidate_market_verdict": "core_probability_too_low",
                    "weather_brain_gate": "runner_visible_but_brain_uncertain",
                    "strategy_decision": "blocked_by_strategy_rule",
                    "strategy_blockers": ["missing_current_pre_helicopter_signal"],
                },
            ],
        },
    )
    write_json(
        decision,
        {
            "rows": [
                {
                    "icao": "OPKC",
                    "local_date": "2026-06-20",
                    "brain_verdict": "brain_uncertain",
                    "source_trust": "low_or_watch_weather_trust",
                    "core_confidence": "core_confidence_low",
                    "probability_method": "fallback_forecast_bucket_normal",
                    "primary_bucket": 35,
                    "runner_up_buckets": [{"bucket": 36}],
                },
                {
                    "icao": "VILK",
                    "local_date": "2026-06-20",
                    "brain_verdict": "brain_uncertain",
                    "source_trust": "medium_weather_trust",
                    "core_confidence": "core_confidence_medium",
                    "probability_method": "fallback_forecast_bucket_normal",
                    "primary_bucket": 39,
                    "runner_up_buckets": [{"bucket": 37}],
                },
            ]
        },
    )
    write_json(
        source,
        {
            "rows": [
                {"icao": "OPKC", "status": "warning", "next_action": "review source"},
                {"icao": "VILK", "status": "warning", "next_action": "review source"},
            ]
        },
    )
    write_json(
        core,
        {
            "rows": [
                {
                    "icao": "OPKC",
                    "local_date": "2026-06-20",
                    "probability_method": "fallback_forecast_bucket_normal",
                    "market_verdict": "core_probability_too_low",
                    "core_confidence": "core_confidence_low",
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
                    "brain_verdict": "brain_uncertain",
                    "weather_brain_gate": "strategy_contradicts_weather_brain",
                    "strategy_decision": "blocked_by_strategy_rule",
                    "strategy_blockers": ["missing_current_pre_helicopter_signal"],
                    "brain_primary_bucket": 35,
                    "brain_runner_buckets": [33, 34, 36],
                    "strategy_bucket": 37,
                }
            ]
        },
    )
    write_json(
        pre_flip,
        {
            "rows": [
                {"icao": "OPKC", "local_date": "2026-06-20", "brain_verdict": "brain_uncertain", "primary_bucket": 35},
                {"icao": "VILK", "local_date": "2026-06-20", "brain_verdict": "brain_uncertain", "primary_bucket": 39},
            ]
        },
    )

    monkeypatch.setattr(board, "BLOCKER_JSON", blocker)
    monkeypatch.setattr(board, "STRICT_JSON", strict)
    monkeypatch.setattr(board, "DECISION_JSON", decision)
    monkeypatch.setattr(board, "SOURCE_JSON", source)
    monkeypatch.setattr(board, "CORE_VS_MARKET_JSON", core)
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
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert payload["summary"]["evidence_rows"] == 2
    assert payload["summary"]["by_evidence_status"] == {"not_promotable": 2}
    assert payload["summary"]["by_evidence_gap"]["brain_uncertain"] == 2
    assert payload["summary"]["by_evidence_gap"]["source_warning"] == 2
    assert payload["summary"]["by_evidence_gap"]["fallback_probability_surface"] == 2
    assert payload["summary"]["by_evidence_gap"]["missing_current_pre_helicopter_signal"] == 2
    assert payload["rows"][0]["evidence_status"] == "not_promotable"
    assert "strategy_contradicts_weather_brain" in payload["rows"][0]["evidence_gaps"]
    assert out_json.exists()
    assert out_md.exists()
    assert out_csv.exists()
