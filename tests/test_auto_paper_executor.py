from __future__ import annotations

import json
from pathlib import Path

from project_auto_paper_executor import run_auto_paper_executor
from scripts.polymeteo_2_0_intraday_auto_paper import run_intraday_auto_paper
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
