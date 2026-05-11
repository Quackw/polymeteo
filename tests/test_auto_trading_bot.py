from __future__ import annotations

import json
from pathlib import Path

from project_auto_trading_bot import AutoBotConfig, run_auto_trading_bot


def write_shortlist(path: Path) -> None:
    payload = {
        "generated_at_utc": "2026-05-11T09:32:47+00:00",
        "mode": "shadow_only",
        "rows": [
            {
                "bucket_c": 27,
                "city": "Shanghai",
                "city_status": "search_no",
                "confidence": "medium",
                "edge_pct": -29.67,
                "icao": "ZSPD",
                "local_date": "2026-05-11",
                "no_price": 0.665,
                "operator_action": "NO review",
                "polymarket_url": "https://polymarket.com/event/test",
                "priority": "high",
                "priority_score": 36.67,
                "reason": "edge -29.7pp против YES",
                "side": "NO",
                "yes_probability": 0.335,
            }
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_auto_trading_bot_paper_mode_records_micro_and_ledger(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_shortlist(shortlist)

    payload = run_auto_trading_bot(
        config=AutoBotConfig(mode="paper"),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
    )

    assert payload["summary"]["selected"] == 1
    assert payload["summary"]["paper_orders"] == 1
    assert payload["summary"]["live_orders"] == 0
    assert entries.exists()
    assert ledger.exists()
    entry = json.loads(entries.read_text(encoding="utf-8").splitlines()[0])
    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    assert entry["source"] == "auto_trading_bot"
    assert entry["mode"] == "auto_bot_paper"
    assert entry["real_polymarket_order_sent"] is False
    assert order["execution_status"] == "paper_recorded"
    assert order["real_polymarket_order_sent"] is False


def test_auto_trading_bot_live_mode_blocks_without_live_flags(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    ledger = tmp_path / "ledger.jsonl"
    entries = tmp_path / "entries.jsonl"
    report = tmp_path / "report.json"
    write_shortlist(shortlist)

    payload = run_auto_trading_bot(
        config=AutoBotConfig(mode="live", live_trading_enabled=False),
        shortlist_json=shortlist,
        state_json=state,
        ledger_jsonl=ledger,
        entries_jsonl=entries,
        report_json=report,
    )

    assert payload["summary"]["selected"] == 1
    assert payload["summary"]["blocked"] == 1
    assert payload["summary"]["live_orders"] == 0
    assert not entries.exists()
    order = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    assert order["execution_status"] == "live_blocked"
    assert order["real_polymarket_order_sent"] is False
    assert "POLYMETEO_LIVE_TRADING_ENABLED" in order["execution"]["block_reason"]


def test_auto_trading_bot_disabled_does_nothing(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    report = tmp_path / "report.json"
    write_shortlist(shortlist)

    payload = run_auto_trading_bot(
        config=AutoBotConfig(enabled=False),
        shortlist_json=shortlist,
        report_json=report,
    )

    assert payload["mode"] == "auto_bot_disabled"
    assert payload["summary"]["selected"] == 0
    assert payload["summary"]["executed"] == 0
