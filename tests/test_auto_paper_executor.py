from __future__ import annotations

import json
from pathlib import Path

from project_auto_paper_executor import run_auto_paper_executor
from scripts.polymeteo_2_0_intraday_auto_live import live_auto_bot_config, live_loop_steps, run_intraday_auto_live
from scripts.polymeteo_2_0_intraday_auto_paper import paper_auto_bot_config, run_intraday_auto_paper
from scripts.polymeteo_2_0_strategy_risk_nightly import Step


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
                "priority": "high",
                "priority_score": 36.67,
                "reason": "edge -29.7pp против YES",
                "side": "NO",
                "yes_probability": 0.335,
            },
            {
                "bucket_c": 19,
                "city": "Seoul",
                "city_status": "search_no",
                "confidence": "medium",
                "edge_pct": -15.15,
                "icao": "RKSI",
                "local_date": "2026-05-11",
                "no_price": 0.635,
                "operator_action": "WAIT / avoid bad YES",
                "priority": "medium",
                "side": "WAIT",
            },
            {
                "bucket_c": 21,
                "city": "Istanbul",
                "city_status": "search_yes",
                "confidence": "high",
                "edge_pct": 18.0,
                "icao": "LTFM",
                "local_date": "2026-05-11",
                "operator_action": "YES watch",
                "priority": "high",
                "side": "YES",
                "yes_probability": 0.55,
            },
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_auto_paper_executor_selects_only_safe_no_rows(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    report = tmp_path / "report.json"
    write_shortlist(shortlist)

    payload = run_auto_paper_executor(
        shortlist_json=shortlist,
        state_json=state,
        report_json=report,
        append=False,
    )

    assert payload["summary"]["selected"] == 1
    assert payload["summary"]["by_side"] == {"YES": 0, "NO": 1}
    assert payload["entries"][0]["mode"] == "auto_paper"
    assert payload["entries"][0]["side"] == "NO"
    assert payload["entries"][0]["bucket_c"] == 27.0
    assert payload["entries"][0]["price"] == 0.665
    assert payload["entries"][0]["no_auto_execution"] is True
    assert payload["entries"][0]["real_polymarket_order_sent"] is False
    assert payload["summary"]["skipped_reasons"]["not_yes_no"] == 1
    assert payload["summary"]["skipped_reasons"]["yes_auto_paper_disabled"] == 1


def test_auto_paper_executor_deduplicates_seen_signals(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    report = tmp_path / "report.json"
    entries = tmp_path / "entries.jsonl"
    write_shortlist(shortlist)

    first = run_auto_paper_executor(
        shortlist_json=shortlist,
        entries_jsonl=entries,
        state_json=state,
        report_json=report,
        append=True,
    )
    second = run_auto_paper_executor(
        shortlist_json=shortlist,
        entries_jsonl=entries,
        state_json=state,
        report_json=report,
        append=True,
    )

    assert first["summary"]["selected"] == 1
    assert second["summary"]["selected"] == 0
    assert second["summary"]["skipped_reasons"]["duplicate_signal"] == 1
    assert state.exists()
    assert entries.exists()
    assert len(entries.read_text(encoding="utf-8").splitlines()) == 1


def test_auto_paper_executor_allows_only_yes_lr_hot(tmp_path: Path) -> None:
    shortlist = tmp_path / "shortlist.json"
    state = tmp_path / "state.json"
    report = tmp_path / "report.json"
    payload = {
        "generated_at_utc": "2026-05-13T09:32:47+00:00",
        "mode": "shadow_only",
        "rows": [
            {
                "bucket_c": 22,
                "city": "Busan",
                "confidence": "high",
                "edge_pct": 18.0,
                "icao": "RKPK",
                "local_date": "2026-05-13",
                "operator_action": "YES LR HOT",
                "priority": "high",
                "side": "YES",
                "strategy_code": "YES_LR",
                "yes_lr_state": "YES_HOT",
                "yes_probability": 0.24,
            },
            {
                "bucket_c": 23,
                "city": "Busan",
                "confidence": "medium",
                "edge_pct": 22.0,
                "icao": "RKPK",
                "local_date": "2026-05-13",
                "operator_action": "YES LR NEXT: сбор фактов",
                "priority": "medium",
                "side": "YES",
                "strategy_code": "YES_LR",
                "yes_lr_state": "YES_NEXT",
                "yes_probability": 0.12,
            },
        ],
    }
    shortlist.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    result = run_auto_paper_executor(
        shortlist_json=shortlist,
        state_json=state,
        report_json=report,
        append=False,
    )

    assert result["summary"]["selected"] == 1
    assert result["summary"]["by_side"] == {"YES": 1, "NO": 0}
    assert result["entries"][0]["side"] == "YES"
    assert result["entries"][0]["price"] == 0.24
    assert result["entries"][0]["auto_paper_reason"] == "yes_lr_hot"
    assert result["summary"]["skipped_reasons"]["yes_auto_paper_disabled"] == 1


def test_intraday_auto_paper_runner_accepts_injected_steps(tmp_path: Path) -> None:
    def ok_step() -> dict:
        return {"summary": {"selected": 1}}

    payload = run_intraday_auto_paper(
        steps=[Step("auto_paper_executor", ok_step)],
        output_json=tmp_path / "run.json",
        output_md=tmp_path / "run.md",
    )

    assert payload["mode"] == "shadow_only_auto_paper_intraday"
    assert payload["summary"]["status"] == "ok"
    assert payload["summary"]["ok"] == 1
    assert "auto_paper_executor" in (tmp_path / "run.md").read_text(encoding="utf-8")


def test_intraday_auto_live_runner_accepts_injected_steps(tmp_path: Path) -> None:
    def ok_step() -> dict:
        return {"summary": {"live_orders": 0}}

    payload = run_intraday_auto_live(
        steps=[Step("auto_trading_bot_live", ok_step)],
        output_json=tmp_path / "live_run.json",
        output_md=tmp_path / "live_run.md",
    )

    assert payload["mode"] == "explicit_auto_live_intraday"
    assert payload["summary"]["status"] == "ok"
    assert payload["summary"]["ok"] == 1
    assert "auto_trading_bot_live" in (tmp_path / "live_run.md").read_text(encoding="utf-8")


def test_intraday_auto_live_loop_uses_minimal_steps() -> None:
    assert [step.name for step in live_loop_steps()] == [
        "city_trust_radar",
        "today_strategy_desk",
        "daily_shortlist",
        "live_readiness",
        "auto_trading_bot_live",
        "micro_live_replay",
    ]


def test_intraday_auto_configs_have_explicit_modes(monkeypatch) -> None:
    monkeypatch.setenv("POLYMETEO_AUTO_BOT_MODE", "live")
    monkeypatch.setenv("POLYMETEO_LIVE_TRADING_ENABLED", "true")
    monkeypatch.setenv("POLYMETEO_LIVE_TRADING_CONFIRM", "I_ACCEPT_REAL_MONEY_RISK")

    paper_cfg = paper_auto_bot_config()
    live_cfg = live_auto_bot_config()

    assert paper_cfg.mode == "paper"
    assert paper_cfg.live_trading_enabled is False
    assert paper_cfg.live_confirm == ""
    assert live_cfg.mode == "live"
    assert live_cfg.live_trading_enabled is True
