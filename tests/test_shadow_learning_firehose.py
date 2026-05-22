from __future__ import annotations

import csv
import json
from pathlib import Path

from scripts.polymeteo_shadow_learning_firehose import run_shadow_learning_firehose


def write_shortlist(path: Path, *, edge: float = -24.0) -> None:
    payload = {
        "generated_at_utc": "2026-05-19T12:00:00+00:00",
        "rows": [
            {
                "bucket_c": 27,
                "city": "Tel Aviv",
                "city_status": "search_no",
                "confidence": "medium",
                "edge_pct": edge,
                "icao": "LLBG",
                "local_date": "2026-05-19",
                "no_price": 0.68,
                "operator_action": "NO review upper-neighbor",
                "polymarket_url": "https://polymarket.com/event/test",
                "priority": "high",
                "priority_score": 38,
                "reason": "market overprices upper neighbor",
                "rule_match": "upper_neighbor_no",
                "side": "NO",
                "trust_level": "medium",
                "yes_probability": 0.32,
            },
            {
                "bucket_c": 28,
                "city": "Madrid",
                "confidence": "low",
                "edge_pct": 4,
                "icao": "LEMD",
                "local_date": "2026-05-19",
                "operator_action": "WAIT",
                "priority": "low",
                "side": "WAIT",
            },
        ],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


def write_preview(path: Path) -> None:
    rows = [
        {
            "icao": "LLBG",
            "preview_verdict": "needs_review",
            "preview_status": "blocked",
            "blocking_reason": "temperature_stalled",
            "updated_at_utc": "2026-05-19T12:01:00+00:00",
        }
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def write_auto_bot_report(path: Path) -> None:
    payload = {
        "skipped": [
            {
                "bucket_c": 27,
                "icao": "LLBG",
                "local_date": "2026-05-19",
                "reason": "good_trade_detector:block",
                "side": "NO",
            }
        ]
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_shadow_learning_firehose_records_and_dedupes_near_misses(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    preview = tmp_path / "preview.csv"
    auto_bot = tmp_path / "auto_bot.json"
    ledger = tmp_path / "ledger.jsonl"
    state = tmp_path / "state.json"
    report = tmp_path / "report.json"
    report_md = tmp_path / "report.md"
    write_shortlist(shortlist)
    write_preview(preview)
    write_auto_bot_report(auto_bot)

    first = run_shadow_learning_firehose(
        shortlist_json=shortlist,
        preview_gate_csv=preview,
        auto_bot_report_json=auto_bot,
        ledger_jsonl=ledger,
        state_json=state,
        report_json=report,
        report_md=report_md,
    )

    assert first["summary"]["observed_rows"] == 3
    assert first["summary"]["appended_rows"] == 3
    rows = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["mode"] == "shadow_learning"
    assert rows[0]["real_polymarket_order_sent"] is False
    assert rows[0]["learning_class"] == "NO_upper_neighbor_overpriced"
    assert rows[0]["non_trade_reason"] == "auto_bot:good_trade_detector:block"
    assert rows[0]["pressure_class"] == "near_miss_high_value"

    second = run_shadow_learning_firehose(
        shortlist_json=shortlist,
        preview_gate_csv=preview,
        auto_bot_report_json=auto_bot,
        ledger_jsonl=ledger,
        state_json=state,
        report_json=report,
        report_md=report_md,
    )

    assert second["summary"]["appended_rows"] == 0
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 3

    write_shortlist(shortlist, edge=-30.0)
    third = run_shadow_learning_firehose(
        shortlist_json=shortlist,
        preview_gate_csv=preview,
        auto_bot_report_json=auto_bot,
        ledger_jsonl=ledger,
        state_json=state,
        report_json=report,
        report_md=report_md,
    )

    assert third["summary"]["appended_rows"] == 1
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 4


def test_shadow_learning_firehose_preserves_edge_radar_watchlist_label(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    preview = tmp_path / "preview.csv"
    auto_bot = tmp_path / "auto_bot.json"
    ledger = tmp_path / "ledger.jsonl"
    state = tmp_path / "state.json"
    report = tmp_path / "report.json"
    report_md = tmp_path / "report.md"
    payload = {
        "generated_at_utc": "2026-05-20T12:00:00+00:00",
        "rows": [
            {
                "bucket_c": 24,
                "city": "Paris",
                "confidence": "medium",
                "edge_pct": -61,
                "edge_radar_best_closed": 5,
                "edge_radar_best_win_rate": 0.8,
                "edge_radar_labels": [
                    "cheap_tail_NO|city_edge_market|edge_-80_to_-60pp|market_95_100|all_boundaries|all_confidence"
                ],
                "edge_radar_recommendation": "shadow_watchlist",
                "edge_radar_watchlist": True,
                "icao": "LFPG",
                "local_date": "2026-05-20",
                "no_price": 0.04,
                "operator_action": "NO micro-probe",
                "priority": "medium",
                "shadow_closeout_side": "NO",
                "side": "NO",
                "strategy": "cheap_tail_NO",
                "strategy_code": "EDGE_RADAR_WATCHLIST",
                "yes_probability": 0.96,
            }
        ],
    }
    shortlist.write_text(json.dumps(payload), encoding="utf-8")
    preview.write_text("icao,updated_at_utc\nLFPG,2026-05-20T12:00:00+00:00\n", encoding="utf-8")
    auto_bot.write_text(json.dumps({"skipped": []}), encoding="utf-8")

    run_shadow_learning_firehose(
        shortlist_json=shortlist,
        preview_gate_csv=preview,
        auto_bot_report_json=auto_bot,
        ledger_jsonl=ledger,
        state_json=state,
        report_json=report,
        report_md=report_md,
    )

    row = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    assert row["learning_class"] == "EDGE_RADAR_shadow_watchlist"
    assert row["edge_radar_watchlist"] is True
    assert row["edge_radar_recommendation"] == "shadow_watchlist"
    assert row["shadow_closeout_side"] == "NO"
    assert row["strategy"] == "cheap_tail_NO"
    assert row["strategy_code"] == "EDGE_RADAR_WATCHLIST"
