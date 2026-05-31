from __future__ import annotations

import json
from pathlib import Path

from scripts.printed_bucket_v2_micro_live_rehearsal_gate import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_rehearsal_gate_allows_clean_printed_bucket_v2_win(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    promotion = tmp_path / "promotion.json"
    write_json(
        paper,
        {
            "rows": [
                {
                    "icao": "RKSI",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket_c": 27,
                    "source_grade": "B",
                    "entry_price": 0.245,
                    "exit_price": 0.9,
                    "paper_pnl_usd": 2.6735,
                    "future_quote_points": 5,
                    "realistic_entry": True,
                    "trade_quality": "paper_win",
                    "outcome": "helicopter",
                }
            ]
        },
    )
    write_json(
        promotion,
        {
            "rows": [
                {
                    "icao": "RKSI",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "promotion_bucket": "watch_priority",
                }
            ]
        },
    )

    payload = build_payload(paper_first_json=paper, promotion_json=promotion, generated_at_utc="2026-05-31T00:00:00+00:00")

    assert payload["summary"]["ready_rehearsal"] == 1
    assert payload["summary"]["ready_icaos"] == ["RKSI"]
    assert payload["rows"][0]["verdict"] == "ready_rehearsal"
    assert payload["rows"][0]["blockers"] == []


def test_rehearsal_gate_blocks_weak_source(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    promotion = tmp_path / "promotion.json"
    write_json(
        paper,
        {
            "rows": [
                {
                    "icao": "ZUCK",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "source_grade": "D",
                    "entry_price": 0.2,
                    "paper_pnl_usd": 3.0,
                    "future_quote_points": 5,
                    "realistic_entry": True,
                    "trade_quality": "paper_win",
                }
            ]
        },
    )
    write_json(
        promotion,
        {"rows": [{"icao": "ZUCK", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "promotion_bucket": "watch_priority"}]},
    )

    payload = build_payload(paper_first_json=paper, promotion_json=promotion)

    assert payload["summary"]["ready_rehearsal"] == 0
    assert payload["rows"][0]["verdict"] == "source_blocked"
    assert payload["rows"][0]["blockers"] == ["source_grade_not_allowed:D"]


def test_rehearsal_gate_keeps_dust_entry_as_watch_price_shape(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    promotion = tmp_path / "promotion.json"
    write_json(
        paper,
        {
            "rows": [
                {
                    "icao": "ZBAA",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "source_grade": "B",
                    "entry_price": 0.005,
                    "paper_pnl_usd": 100.0,
                    "future_quote_points": 5,
                    "realistic_entry": False,
                    "trade_quality": "not_realistic_entry",
                }
            ]
        },
    )
    write_json(
        promotion,
        {"rows": [{"icao": "ZBAA", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "promotion_bucket": "watch_priority"}]},
    )

    payload = build_payload(paper_first_json=paper, promotion_json=promotion)

    assert payload["summary"]["ready_rehearsal"] == 0
    assert payload["rows"][0]["verdict"] == "watch_price_shape"
    assert "entry_too_dusty:0.0050<0.05" in payload["rows"][0]["blockers"]


def test_rehearsal_gate_ignores_other_strategies(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    promotion = tmp_path / "promotion.json"
    write_json(
        paper,
        {
            "rows": [
                {
                    "icao": "RJTT",
                    "strategy": "post_peak_upper_NO",
                    "side": "NO",
                    "source_grade": "B",
                    "entry_price": 0.1,
                    "paper_pnl_usd": 8.0,
                    "future_quote_points": 5,
                    "realistic_entry": True,
                    "trade_quality": "paper_win",
                }
            ]
        },
    )
    write_json(promotion, {"rows": []})

    payload = build_payload(paper_first_json=paper, promotion_json=promotion)

    assert payload["summary"]["rows"] == 0
