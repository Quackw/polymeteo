from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_strict_probability_surface_worklist as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_strict_probability_surface_worklist_keeps_fallback_observed_gap_blocked(tmp_path, monkeypatch) -> None:
    evidence = tmp_path / "evidence.json"
    source = tmp_path / "source.json"
    bucket = tmp_path / "bucket.json"
    market = tmp_path / "market.json"
    out_json = tmp_path / "probability.json"
    out_md = tmp_path / "probability.md"
    out_csv = tmp_path / "probability.csv"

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
                    "evidence_gaps": "fallback_probability_surface,core_probability_too_low,source_warning",
                    "strategy_bucket": 37,
                    "probability_method": "fallback_forecast_bucket_normal",
                    "core_confidence": "core_confidence_low",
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
                    "strategy_bucket": 37,
                    "observed_vs_strategy_bucket_delta": -6,
                    "nowcast_replay_readiness": "nowcast_replay_blocks_strategy_bucket",
                }
            ]
        },
    )
    write_json(
        bucket,
        {
            "rows": [
                {
                    "icao": "OPKC",
                    "local_date": "2026-06-20",
                    "probability_method": "fallback_forecast_bucket_normal",
                    "herbie_surface_status": "stale_local_date_available",
                    "herbie_surface_local_date": "2026-06-19",
                    "best_bucket": 34,
                    "best_probability": 0.34,
                    "probabilities": {"34": 0.34, "36": 0.075},
                    "surface_concentration": "surface_neighbor_blur",
                    "surface_entropy": 0.9,
                    "surface_width": 5,
                    "core_confidence": "core_confidence_low",
                    "probability_summary": "34:34.0% / 36:7.5%",
                }
            ]
        },
    )
    write_json(
        market,
        {
            "rows": [
                {
                    "icao": "OPKC",
                    "local_date": "2026-06-20",
                    "bucket": 37,
                    "core_probability": 0.0,
                    "market_verdict": "core_probability_too_low",
                    "market_yes_price": 0.4,
                }
            ]
        },
    )

    monkeypatch.setattr(board, "EVIDENCE_JSON", evidence)
    monkeypatch.setattr(board, "SOURCE_FRESHNESS_JSON", source)
    monkeypatch.setattr(board, "BUCKET_PROBABILITY_JSON", bucket)
    monkeypatch.setattr(board, "CORE_VS_MARKET_JSON", market)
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
    assert payload["summary"]["probability_rows"] == 1
    assert payload["summary"]["by_probability_surface_state"] == {"fallback_stale_herbie_surface": 1}
    assert payload["summary"]["by_surface_repair_lane"] == {"observed_trace_blocks_strategy_probability": 1}
    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert row["strategy_bucket"] == 37
    assert row["observed_bucket"] == 31
    assert row["strategy_bucket_probability"] == 0.0
    assert row["strategy_probability_gap"] == 0.34
    assert row["next_safe_action"] == "keep strict blocked until observed bucket catches up or strategy bucket is re-selected"
    assert out_json.exists()
    assert out_md.exists()
    assert out_csv.exists()
