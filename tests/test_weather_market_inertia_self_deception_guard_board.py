from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_self_deception_guard_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_guard_does_not_trust_positive_raw_pnl_without_full_passport(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    fill = tmp_path / "fill.json"
    passport = tmp_path / "passport.json"
    paper = tmp_path / "paper.json"
    go = tmp_path / "go.json"
    strict = tmp_path / "strict.json"
    live = tmp_path / "live.json"
    vps = tmp_path / "vps.json"

    write_json(raw, {"summary": {"rows": 29, "wins": 27, "losses": 2, "paper_pnl_usd": 6755.5417}, "rows": []})
    write_json(
        fill,
        {
            "rows": [
                {
                    "evidence_status": "proven_direction_and_fill",
                    "closeout_status": "raw_watch_win",
                    "paper_pnl_usd": 57.8235,
                    "icao": "KLAX",
                }
            ]
        },
    )
    write_json(
        passport,
        {
            "summary": {"main_assessment_ready_rows": 0, "research_only_rows": 34},
            "rows": [{"assessment_lane": "research_only", "paper_pnl_usd": 57.8235, "icao": "KLAX"}],
        },
    )
    write_json(paper, {"summary": {"supported_closed_rows": 0}})
    write_json(go, {"summary": {"stage": "collecting_supported_rows", "go_no_go_verdict": "wait_supported_rows"}})
    write_json(strict, {"summary": {"strict_paper_signal_candidates": 0}})
    write_json(live, {"status": "not_ready"})
    write_json(vps, {"summary": {"overall_status": "critical"}})

    payload = build_payload(
        raw_closeout_json=raw,
        realistic_fill_json=fill,
        deal_passport_json=passport,
        paper_watcher_json=paper,
        go_no_go_json=go,
        strict_signal_json=strict,
        live_readiness_json=live,
        vps_health_json=vps,
        generated_at_utc="2026-07-08T18:40:00+00:00",
    )

    summary = payload["summary"]
    assert summary["verdict"] == "book_proof_only_not_full_passport"
    assert summary["research_raw_watch_pnl_usd"] == 6755.5417
    assert summary["book_proven_paper_pnl_usd"] == 57.8235
    assert summary["trusted_paper_pnl_usd"] == 0
    assert "raw_pnl_positive_but_no_full_passport_rows" in summary["anti_self_deception_flags"]
    assert "live_not_ready" in summary["anti_self_deception_flags"]
    assert "vps_not_healthy" in summary["anti_self_deception_flags"]


def test_guard_counts_full_passport_as_trusted_paper_only(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    fill = tmp_path / "fill.json"
    passport = tmp_path / "passport.json"
    empty = tmp_path / "empty.json"

    write_json(raw, {"summary": {"rows": 1, "wins": 1, "losses": 0, "paper_pnl_usd": 99.0}, "rows": []})
    write_json(fill, {"rows": []})
    write_json(
        passport,
        {
            "rows": [
                {
                    "assessment_lane": "main_assessment_ready",
                    "closeout_status": "raw_watch_win",
                    "paper_pnl_usd": 12.5,
                    "icao": "HKO",
                }
            ]
        },
    )
    write_json(empty, {"summary": {}})

    payload = build_payload(
        raw_closeout_json=raw,
        realistic_fill_json=fill,
        deal_passport_json=passport,
        paper_watcher_json=empty,
        go_no_go_json=empty,
        strict_signal_json=empty,
        live_readiness_json=empty,
        vps_health_json=empty,
        generated_at_utc="2026-07-08T18:40:00+00:00",
    )

    summary = payload["summary"]
    assert summary["verdict"] == "trust_full_passport_paper_only"
    assert summary["trusted_paper_pnl_usd"] == 12.5
    assert summary["full_passport_rows"] == 1
    assert payload["policy"]["full_passport_pnl_counts_as_live_pnl"] is False
