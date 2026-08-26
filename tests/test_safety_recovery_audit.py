from pathlib import Path

from trading.project_auto_trading_bot import AutoBotConfig
from scripts.safety_recovery_audit import build_payload, run_safety_recovery_audit


def write_json(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_safety_recovery_audit_holds_when_kill_loss_and_budget_block(tmp_path: Path, monkeypatch) -> None:
    kill_switch = tmp_path / "kill"
    kill_switch.write_text("stop\n", encoding="utf-8")
    replay = tmp_path / "replay.json"
    ledger = tmp_path / "orders.jsonl"
    write_json(
        replay,
        """
        {
          "summary": {
            "real_live": {
              "entries": 7,
              "closed": 6,
              "open": 1,
              "by_outcome": {"NO_lose": 6, "pending": 1},
              "open_entries": [{"icao":"LLBG","micro_outcome":"pending"}],
              "recent_closed_entries": [
                {"real_polymarket_order_sent": true, "micro_outcome":"NO_lose", "pnl_usd": -1, "timestamp_utc":"2026-05-20T01:00:00+00:00"},
                {"real_polymarket_order_sent": true, "micro_outcome":"NO_lose", "pnl_usd": -1, "timestamp_utc":"2026-05-20T02:00:00+00:00"},
                {"real_polymarket_order_sent": true, "micro_outcome":"NO_lose", "pnl_usd": -1, "timestamp_utc":"2026-05-20T03:00:00+00:00"},
                {"real_polymarket_order_sent": true, "micro_outcome":"NO_lose", "pnl_usd": -1, "timestamp_utc":"2026-05-20T04:00:00+00:00"},
                {"real_polymarket_order_sent": true, "micro_outcome":"NO_lose", "pnl_usd": -1, "timestamp_utc":"2026-05-20T05:00:00+00:00"},
                {"real_polymarket_order_sent": true, "micro_outcome":"NO_lose", "pnl_usd": -1, "timestamp_utc":"2026-05-20T06:00:00+00:00"}
              ]
            }
          }
        }
        """,
    )
    ledger.write_text(
        "\n".join(
            [
                '{"real_polymarket_order_sent":true,"stake_usd":2.75,"timestamp_utc":"2026-05-20T01:00:00+00:00"}',
                '{"real_polymarket_order_sent":true,"stake_usd":17.27,"timestamp_utc":"2026-05-19T01:00:00+00:00"}',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("scripts.safety_recovery_audit.MICRO_LIVE_REPLAY_JSON", replay)
    monkeypatch.setattr("scripts.safety_recovery_audit.LIVE_TRADE_AUTOPSY_JSON", tmp_path / "autopsy.json")
    monkeypatch.setattr("scripts.safety_recovery_audit.AUTO_BOT_JSON", tmp_path / "auto_bot.json")
    monkeypatch.setattr("scripts.safety_recovery_audit.AUTONOMOUS_STATUS_JSON", tmp_path / "status.json")
    monkeypatch.setattr("scripts.safety_recovery_audit.AUTO_BOT_LEDGER_JSONL", ledger)

    payload = build_payload(
        config=AutoBotConfig(
            mode="live",
            live_kill_switch_path=kill_switch,
            live_loss_streak_report_path=replay,
            live_daily_budget_usd=3.0,
            live_total_budget_usd=20.0,
            live_base_stake_usd=2.75,
        ),
        refresh_corridor=False,
        generated_at_utc="2026-05-20T12:00:00+00:00",
    )

    assert payload["summary"]["verdict"] == "hold_live_blocked"
    assert "loss_streak_tripped:6>=5" in payload["summary"]["blockers"]
    assert any(str(item).startswith("kill_switch_active:") for item in payload["summary"]["blockers"])
    assert "open_live_positions_pending:1" in payload["summary"]["blockers"]
    assert payload["budget"]["next_base_order_fits_total"] is False


def test_safety_recovery_audit_writes_outputs(tmp_path: Path, monkeypatch) -> None:
    replay = tmp_path / "replay.json"
    ledger = tmp_path / "orders.jsonl"
    write_json(replay, '{"summary":{"real_live":{"entries":0,"closed":0,"open":0,"by_outcome":{},"recent_closed_entries":[]}}}')
    ledger.write_text("", encoding="utf-8")
    monkeypatch.setattr("scripts.safety_recovery_audit.MICRO_LIVE_REPLAY_JSON", replay)
    monkeypatch.setattr("scripts.safety_recovery_audit.LIVE_TRADE_AUTOPSY_JSON", tmp_path / "autopsy.json")
    monkeypatch.setattr("scripts.safety_recovery_audit.AUTO_BOT_JSON", tmp_path / "auto_bot.json")
    monkeypatch.setattr("scripts.safety_recovery_audit.AUTONOMOUS_STATUS_JSON", tmp_path / "status.json")
    monkeypatch.setattr("scripts.safety_recovery_audit.AUTO_BOT_LEDGER_JSONL", ledger)

    payload = run_safety_recovery_audit(
        config=AutoBotConfig(mode="live", live_kill_switch_path=tmp_path / "missing", live_loss_streak_report_path=replay),
        refresh_corridor=False,
        output_json=tmp_path / "safety.json",
        output_md=tmp_path / "safety.md",
    )

    assert payload["summary"]["verdict"] == "hold_live_blocked"
    assert (tmp_path / "safety.json").exists()
    assert "Safety Recovery Audit" in (tmp_path / "safety.md").read_text(encoding="utf-8")
