from __future__ import annotations

import json
from pathlib import Path

from scripts.printed_bucket_market_lag_v2_money_promotion_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def source_row(icao: str, *, source_grade: str = "B", settlement: str = "match", status: str = "contract_ok") -> dict:
    return {
        "icao": icao,
        "source_grade": source_grade,
        "settlement_match_status": settlement,
        "source_status": status,
        "settlement_source_family": "WU",
        "settlement_station": icao,
    }


def gate_row(icao: str, *, best_entry: float = 0.14, strategy: str = "printed_bucket_market_lag_v2") -> dict:
    return {
        "verdict": "paper_live_rehearsal",
        "icao": icao,
        "city": "Test City",
        "strategy": strategy,
        "side": "YES",
        "sample_bucket_c": 27,
        "primary_buyable": 1,
        "wins": 1,
        "losses_or_flat": 0,
        "win_rate": 1.0,
        "paper_pnl_usd": 4.5,
        "best_entry": best_entry,
    }


def test_money_promotion_marks_clean_low_entry_as_manual_candidate(tmp_path: Path) -> None:
    gate = tmp_path / "gate.json"
    source = tmp_path / "source.json"
    hard = tmp_path / "hard.json"
    write_json(gate, {"rows": [gate_row("RKSI", best_entry=0.14)]})
    write_json(source, {"rows": [source_row("RKSI")]})
    write_json(hard, {"summary": {"hard_source_icaos": []}})

    payload = build_payload(
        promotion_gate_json=gate,
        source_passport_json=source,
        hard_source_json=hard,
        generated_at_utc="2026-06-01T00:00:00+00:00",
    )

    assert payload["summary"]["manual_money_candidates"] == 1
    assert payload["rows"][0]["verdict"] == "manual_money_candidate"
    assert payload["rows"][0]["blockers"] == []


def test_money_promotion_keeps_wider_clean_entry_in_extended_review(tmp_path: Path) -> None:
    gate = tmp_path / "gate.json"
    source = tmp_path / "source.json"
    hard = tmp_path / "hard.json"
    write_json(gate, {"rows": [gate_row("WSSS", best_entry=0.22)]})
    write_json(source, {"rows": [source_row("WSSS")]})
    write_json(hard, {"summary": {"hard_source_icaos": []}})

    payload = build_payload(promotion_gate_json=gate, source_passport_json=source, hard_source_json=hard)

    assert payload["summary"]["extended_manual_review"] == 1
    assert payload["rows"][0]["verdict"] == "extended_manual_review"


def test_money_promotion_blocks_hard_source_city(tmp_path: Path) -> None:
    gate = tmp_path / "gate.json"
    source = tmp_path / "source.json"
    hard = tmp_path / "hard.json"
    write_json(gate, {"rows": [gate_row("ZGSZ", best_entry=0.12)]})
    write_json(source, {"rows": [source_row("ZGSZ")]})
    write_json(hard, {"summary": {"hard_source_icaos": ["ZGSZ"]}})

    payload = build_payload(promotion_gate_json=gate, source_passport_json=source, hard_source_json=hard)

    assert payload["summary"]["blocked_for_money"] == 1
    assert payload["rows"][0]["verdict"] == "blocked_for_money"
    assert "hard_source_live_blocked" in payload["rows"][0]["blockers"]


def test_money_promotion_ignores_other_strategies(tmp_path: Path) -> None:
    gate = tmp_path / "gate.json"
    source = tmp_path / "source.json"
    hard = tmp_path / "hard.json"
    write_json(gate, {"rows": [gate_row("RJTT", strategy="post_peak_upper_NO")]})
    write_json(source, {"rows": [source_row("RJTT")]})
    write_json(hard, {"summary": {"hard_source_icaos": []}})

    payload = build_payload(promotion_gate_json=gate, source_passport_json=source, hard_source_json=hard)

    assert payload["summary"]["rows"] == 0
