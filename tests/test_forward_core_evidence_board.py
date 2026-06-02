from __future__ import annotations

import json
from pathlib import Path

from scripts import forward_core_evidence_board as fce


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def append_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def core_edge_row(**overrides: object) -> dict:
    row = {
        "icao": "CYYZ",
        "city": "Toronto",
        "local_date": "2026-06-02",
        "target": "best",
        "bucket": 25,
        "market_verdict": "core_market_edge_strong_watch",
        "core_probability": 0.42,
        "market_yes_price": 0.12,
        "core_minus_yes_edge": 0.30,
        "core_confidence": "core_confidence_medium",
        "core_bucket_posture": "best_bucket_watch",
        "heating_path": "accelerating",
    }
    row.update(overrides)
    return row


def quote_row(price: float, ts: str) -> dict:
    return {
        "icao": "CYYZ",
        "local_date": "2026-06-02",
        "side": "YES",
        "bucket_c": 25,
        "price": price,
        "observed_at_utc": ts,
    }


def test_forward_core_evidence_appends_and_proves_clean_signal(tmp_path: Path) -> None:
    core = tmp_path / "core_vs_market.json"
    journal = tmp_path / "journal.jsonl"
    history = tmp_path / "history"
    write_json(core, {"generated_at_utc": "2026-06-02T12:00:00+00:00", "rows": [core_edge_row()]})
    append_jsonl(
        history / "2026-06-02.jsonl",
        [
            quote_row(0.12, "2026-06-02T12:00:00+00:00"),
            quote_row(0.84, "2026-06-02T13:00:00+00:00"),
        ],
    )

    payload = fce.build_payload(core_vs_market_json=core, journal_jsonl=journal, quote_history_dir=history)

    row = payload["rows"][0]
    assert payload["summary"]["new_signals_appended"] == 1
    assert row["outcome"] == "forward_core_clean"
    assert row["proved_before_move"] is True
    assert row["move_from_entry_to_max"] == 0.72


def test_forward_core_evidence_ignores_context_only_rows(tmp_path: Path) -> None:
    core = tmp_path / "core_vs_market.json"
    journal = tmp_path / "journal.jsonl"
    history = tmp_path / "history"
    write_json(core, {"rows": [core_edge_row(market_verdict="core_context_only")]})

    payload = fce.build_payload(core_vs_market_json=core, journal_jsonl=journal, quote_history_dir=history)

    assert payload["summary"]["signals"] == 0
    assert payload["summary"]["new_signals_appended"] == 0


def test_forward_core_evidence_marks_dead_signal(tmp_path: Path) -> None:
    core = tmp_path / "core_vs_market.json"
    journal = tmp_path / "journal.jsonl"
    history = tmp_path / "history"
    write_json(core, {"generated_at_utc": "2026-06-02T12:00:00+00:00", "rows": [core_edge_row()]})
    append_jsonl(
        history / "2026-06-02.jsonl",
        [
            quote_row(0.12, "2026-06-02T12:00:00+00:00"),
            quote_row(0.18, "2026-06-02T13:00:00+00:00"),
        ],
    )

    payload = fce.build_payload(core_vs_market_json=core, journal_jsonl=journal, quote_history_dir=history)

    assert payload["rows"][0]["outcome"] == "forward_core_died"
