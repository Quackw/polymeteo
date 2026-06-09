from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_core_paper_first_simulator import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_paper_first_simulates_watch_priority_win(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence.json"
    promotion = tmp_path / "promotion.json"
    write_json(
        evidence,
        {
            "rows": [
                {
                    "evidence_id": "rksi",
                    "icao": "RKSI",
                    "local_date": "2026-05-31",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket_c": 27,
                    "source_grade": "B",
                    "outcome": "helicopter",
                    "entry_price_used": 0.2,
                    "max_future_price": 0.99,
                    "last_future_price": 0.99,
                    "move_from_entry_to_max": 0.79,
                    "future_quote_points": 5,
                }
            ]
        },
    )
    write_json(
        promotion,
        {"rows": [{"icao": "RKSI", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "promotion_bucket": "watch_priority"}]},
    )

    payload = build_payload(evidence_json=evidence, promotion_json=promotion, generated_at_utc="2026-05-31T00:00:00+00:00")

    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["realistic_entries"] == 1
    assert payload["summary"]["wins"] == 1
    assert payload["rows"][0]["exit_policy"] == "take_profit"
    assert payload["rows"][0]["paper_pnl_usd"] == 3.5


def test_paper_first_keeps_late_entry_as_not_realistic(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence.json"
    promotion = tmp_path / "promotion.json"
    write_json(
        evidence,
        {
            "rows": [
                {
                    "evidence_id": "late",
                    "icao": "RJTT",
                    "strategy": "post_peak_upper_NO",
                    "side": "NO",
                    "bucket_c": 28,
                    "outcome": "helicopter",
                    "entry_price_used": 0.53,
                    "max_future_price": 0.99,
                    "future_quote_points": 4,
                }
            ]
        },
    )
    write_json(promotion, {"rows": [{"icao": "RJTT", "strategy": "post_peak_upper_NO", "side": "NO", "promotion_bucket": "watch_priority"}]})

    payload = build_payload(evidence_json=evidence, promotion_json=promotion)

    assert payload["summary"]["realistic_entries"] == 0
    assert payload["rows"][0]["trade_quality"] == "not_realistic_entry"


def test_paper_first_keeps_sub_tick_dust_as_not_realistic(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence.json"
    promotion = tmp_path / "promotion.json"
    write_json(
        evidence,
        {
            "rows": [
                {
                    "evidence_id": "dust",
                    "icao": "ZBAA",
                    "strategy": "post_peak_upper_NO",
                    "side": "NO",
                    "bucket_c": 36,
                    "outcome": "helicopter",
                    "entry_price_used": 0.0005,
                    "max_future_price": 0.99,
                    "future_quote_points": 4,
                }
            ]
        },
    )
    write_json(promotion, {"rows": [{"icao": "ZBAA", "strategy": "post_peak_upper_NO", "side": "NO", "promotion_bucket": "watch_priority"}]})

    payload = build_payload(evidence_json=evidence, promotion_json=promotion)

    assert payload["summary"]["realistic_entries"] == 0
    assert payload["rows"][0]["trade_quality"] == "not_realistic_entry"


def test_paper_first_ignores_non_promoted_pair(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence.json"
    promotion = tmp_path / "promotion.json"
    write_json(evidence, {"rows": [{"icao": "KLGA", "strategy": "printed_bucket_market_lag", "side": "YES", "entry_price_used": 0.1}]})
    write_json(promotion, {"rows": [{"icao": "RKSI", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "promotion_bucket": "watch_priority"}]})

    payload = build_payload(evidence_json=evidence, promotion_json=promotion)

    assert payload["summary"]["rows"] == 0


def test_paper_first_backfills_historical_early_strategy_without_current_promotion_pair(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence.json"
    promotion = tmp_path / "promotion.json"
    write_json(
        evidence,
        {
            "rows": [
                {
                    "evidence_id": "sbgr-early",
                    "icao": "SBGR",
                    "local_date": "2026-06-03",
                    "strategy": "pre_peak_stall_upper_NO",
                    "side": "NO",
                    "bucket_c": 26,
                    "outcome": "helicopter",
                    "entry_price_used": 0.09,
                    "max_future_price": 0.95,
                    "last_future_price": 0.95,
                    "move_from_entry_to_max": 0.86,
                    "future_quote_points": 6,
                }
            ]
        },
    )
    write_json(promotion, {"rows": []})

    payload = build_payload(evidence_json=evidence, promotion_json=promotion)

    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["by_selection_reason"]["historical_strategy_backfill"] == 1
    assert payload["rows"][0]["selection_reason"] == "historical_strategy_backfill"
