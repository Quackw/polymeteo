from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.polymeteo_autonomous_status import run_autonomous_status


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")


def healthy_minute_snapshot(now: datetime) -> dict:
    return {
        "overall_status": "healthy",
        "cycle": {
            "last_successful_cycle_at": now.isoformat(),
            "cycle_status": "success",
            "cycle_age_seconds": 20,
            "cycle_duration_sec": 18.1,
        },
        "counts": {
            "cities_fresh": 15,
            "cities_total": 15,
            "cities_failed": 0,
            "sources_failed": 0,
        },
        "issues": {
            "cycle_missing": False,
            "stale_cities": [],
            "partial_cities": [],
            "failed_cities": [],
            "stale_sources": [],
            "partial_sources": [],
            "failed_sources": [],
        },
    }


def base_files(tmp_path: Path) -> dict[str, Path]:
    return {
        "env_file": tmp_path / ".env",
        "minute_snapshot_json": tmp_path / "runtime/polymeteo_minute_state.json",
        "loop_jsonl": tmp_path / "logs/intraday_auto_paper_loop.jsonl",
        "auto_bot_json": tmp_path / "reports/auto_bot.json",
        "live_readiness_json": tmp_path / "reports/live_readiness.json",
        "shortlist_json": tmp_path / "reports/shortlist.json",
        "yes_ladder_json": tmp_path / "reports/yes_ladder.json",
        "ledger_jsonl": tmp_path / "data/auto_bot_orders.jsonl",
        "entries_jsonl": tmp_path / "data/micro_live_entries.jsonl",
        "output_json": tmp_path / "reports/status.json",
        "output_md": tmp_path / "reports/status.md",
    }


def test_autonomous_status_ready_for_paper_loop(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    paths = base_files(tmp_path)
    paths["env_file"].write_text(
        "\n".join(
            [
                "POLYMETEO_AUTO_BOT_ENABLED=true",
                "POLYMETEO_AUTO_BOT_MODE=paper",
                "POLYMETEO_LIVE_TRADING_ENABLED=false",
            ]
        ),
        encoding="utf-8",
    )
    write_json(paths["minute_snapshot_json"], healthy_minute_snapshot(now))
    write_jsonl(paths["loop_jsonl"], [{"timestamp_utc": now.isoformat(), "status": "ok", "summary": {"ok": 14}}])
    write_json(
        paths["auto_bot_json"],
        {
            "generated_at_utc": now.isoformat(),
            "config": {"enabled": True, "mode": "paper", "live_trading_enabled": False},
            "summary": {"selected": 1, "paper_orders": 1, "live_orders": 0},
            "live_budget_usage": {"live_orders_today": 0, "live_stake_today_usd": 0},
        },
    )
    write_json(paths["live_readiness_json"], {"status": "not_ready", "blockers": ["missing_credentials"]})
    write_json(paths["shortlist_json"], {"generated_at_utc": now.isoformat(), "rows": [{"side": "NO", "priority": "high"}]})
    write_json(
        paths["yes_ladder_json"],
        {"generated_at_utc": now.isoformat(), "summary": {"rows": 2, "future_micro_candidates": 1}, "rows": []},
    )

    payload = run_autonomous_status(**paths)

    assert payload["status"] == "ready"
    assert payload["components"]["live"]["paper_only"] is True
    assert payload["components"]["runtime"]["cities_fresh"] == 15
    assert payload["components"]["yes_ladder"]["future_micro_candidates"] == 1
    assert paths["output_md"].exists()


def test_autonomous_status_flags_stale_loop(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    paths = base_files(tmp_path)
    paths["env_file"].write_text("POLYMETEO_AUTO_BOT_MODE=paper\n", encoding="utf-8")
    write_json(paths["minute_snapshot_json"], healthy_minute_snapshot(now))
    stale = now - timedelta(hours=2)
    write_jsonl(paths["loop_jsonl"], [{"timestamp_utc": stale.isoformat(), "status": "ok", "summary": {}}])

    payload = run_autonomous_status(**paths)

    assert payload["status"] == "attention"
    assert any("autobot_loop_stale" in item for item in payload["blockers"])


def test_autonomous_status_live_mode_requires_readiness(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    paths = base_files(tmp_path)
    paths["env_file"].write_text(
        "\n".join(
            [
                "POLYMETEO_AUTO_BOT_MODE=live",
                "POLYMETEO_LIVE_TRADING_ENABLED=true",
                "POLYMETEO_LIVE_TRADING_CONFIRM=I_ACCEPT_REAL_MONEY_RISK",
            ]
        ),
        encoding="utf-8",
    )
    write_json(paths["minute_snapshot_json"], healthy_minute_snapshot(now))
    write_jsonl(paths["loop_jsonl"], [{"timestamp_utc": now.isoformat(), "status": "ok", "summary": {}}])
    write_json(paths["live_readiness_json"], {"status": "not_ready", "blockers": ["POLYMETEO_POLYMARKET_PRIVATE_KEY"]})

    payload = run_autonomous_status(**paths)

    assert payload["status"] == "attention"
    assert "live:POLYMETEO_POLYMARKET_PRIVATE_KEY" in payload["blockers"]
    assert "live_mode_but_executor_not_ready" in payload["blockers"]
