from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_core_pre_signal_evidence_journal import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")


def detector_row(icao: str = "CYYZ", *, verdict: str = "pre_helicopter_rehearsal_candidate", price: float = 0.12) -> dict:
    return {
        "verdict": verdict,
        "priority": "urgent",
        "score": 90,
        "icao": icao,
        "city": "Toronto",
        "local_date": "2026-06-01",
        "strategy": "printed_bucket_market_lag_v2",
        "side": "YES",
        "bucket_c": 18,
        "source_grade": "B",
        "current_price": price,
        "blockers": [],
    }


def test_pre_signal_journal_proves_signal_before_helicopter(tmp_path: Path) -> None:
    detector = tmp_path / "detector.json"
    journal = tmp_path / "journal.jsonl"
    history = tmp_path / "history"
    write_json(detector, {"generated_at_utc": "2026-06-01T12:00:00+00:00", "rows": [detector_row()]})
    write_jsonl(
        history / "2026-06-01.jsonl",
        [
            {"observed_at_utc": "2026-06-01T12:05:00+00:00", "icao": "CYYZ", "local_date": "2026-06-01", "side": "YES", "bucket_c": 18, "price": 0.14},
            {"observed_at_utc": "2026-06-01T12:35:00+00:00", "icao": "CYYZ", "local_date": "2026-06-01", "side": "YES", "bucket_c": 18, "price": 0.91},
        ],
    )

    payload = build_payload(detector_json=detector, journal_jsonl=journal, quote_history_dir=history)

    assert payload["summary"]["new_signals_appended"] == 1
    assert payload["summary"]["proven_pre_helicopter"] == 1
    assert payload["summary"]["forward_clean_evidence"] == 1
    assert payload["rows"][0]["outcome"] == "proven_pre_helicopter"
    assert payload["rows"][0]["proved_before_move"] is True


def test_pre_signal_journal_keeps_first_signal_only(tmp_path: Path) -> None:
    detector = tmp_path / "detector.json"
    journal = tmp_path / "journal.jsonl"
    history = tmp_path / "history"
    write_json(detector, {"generated_at_utc": "2026-06-01T12:00:00+00:00", "rows": [detector_row(price=0.12)]})
    first = build_payload(detector_json=detector, journal_jsonl=journal, quote_history_dir=history)
    write_json(detector, {"generated_at_utc": "2026-06-01T12:05:00+00:00", "rows": [detector_row(price=0.2)]})
    second = build_payload(detector_json=detector, journal_jsonl=journal, quote_history_dir=history)

    assert first["summary"]["new_signals_appended"] == 1
    assert second["summary"]["new_signals_appended"] == 0
    assert second["summary"]["signals"] == 1
    assert second["rows"][0]["entry_price_used"] == 0.12


def test_pre_signal_journal_marks_dead_when_future_never_moves(tmp_path: Path) -> None:
    detector = tmp_path / "detector.json"
    journal = tmp_path / "journal.jsonl"
    history = tmp_path / "history"
    write_json(detector, {"generated_at_utc": "2026-06-01T12:00:00+00:00", "rows": [detector_row()]})
    write_jsonl(
        history / "2026-06-01.jsonl",
        [
            {"observed_at_utc": "2026-06-01T12:05:00+00:00", "icao": "CYYZ", "local_date": "2026-06-01", "side": "YES", "bucket_c": 18, "price": 0.13},
            {"observed_at_utc": "2026-06-01T12:35:00+00:00", "icao": "CYYZ", "local_date": "2026-06-01", "side": "YES", "bucket_c": 18, "price": 0.15},
        ],
    )

    payload = build_payload(detector_json=detector, journal_jsonl=journal, quote_history_dir=history)

    assert payload["summary"]["died"] == 1
    assert payload["rows"][0]["outcome"] == "died"


def test_pre_signal_journal_ignores_blocked_detector_rows(tmp_path: Path) -> None:
    detector = tmp_path / "detector.json"
    journal = tmp_path / "journal.jsonl"
    history = tmp_path / "history"
    write_json(detector, {"generated_at_utc": "2026-06-01T12:00:00+00:00", "rows": [detector_row(verdict="blocked_pre_helicopter")]})

    payload = build_payload(detector_json=detector, journal_jsonl=journal, quote_history_dir=history)

    assert payload["summary"]["signals"] == 0
    assert payload["summary"]["new_signals_appended"] == 0


def test_pre_signal_journal_fast_mode_reuses_previous_closed_rows(tmp_path: Path) -> None:
    detector = tmp_path / "detector.json"
    journal = tmp_path / "journal.jsonl"
    history = tmp_path / "history"
    previous = tmp_path / "previous.json"
    row = detector_row()
    row["signal_key"] = "CYYZ|2026-06-01|printed_bucket_market_lag_v2|YES|18.0"
    row["detected_at_utc"] = "2026-06-01T12:00:00+00:00"
    scored = {
        **row,
        "future_quote_points": 2,
        "entry_price_used": 0.12,
        "max_future_price": 0.91,
        "min_future_price": 0.14,
        "last_future_price": 0.91,
        "move_from_entry_to_max": 0.79,
        "outcome": "proven_pre_helicopter",
        "proved_before_move": True,
    }
    write_json(detector, {"generated_at_utc": "2026-06-01T12:05:00+00:00", "rows": []})
    write_jsonl(journal, [row])
    write_json(previous, {"rows": [scored]})

    payload = build_payload(
        detector_json=detector,
        journal_jsonl=journal,
        quote_history_dir=history,
        previous_output_json=previous,
        fast_mode=True,
        fast_recheck_limit=0,
    )

    assert payload["summary"]["fast_mode"] is True
    assert payload["summary"]["reused_previous_rows"] == 1
    assert payload["summary"]["rescored_rows"] == 0
    assert payload["summary"]["proven_pre_helicopter"] == 1
    assert payload["rows"][0]["outcome"] == "proven_pre_helicopter"
