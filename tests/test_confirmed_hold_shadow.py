from __future__ import annotations

import json
import gzip
import shutil
from pathlib import Path

from work.build_confirmed_hold_shadow import build, write


ROOT = Path(__file__).resolve().parents[1]


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def append_rows(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row) + "\n")


def candidate(token: str = "token-1") -> dict:
    return {
        "status": "closed_tp_25_depth_proven",
        "token_id": token,
        "bucket": "31°C",
        "date": "2026-08-05",
        "station": "EHAM",
        "city": "Amsterdam",
        "side": "YES",
        "opened_at_utc": "2026-08-05T10:00:00Z",
        "tp_25_exit_at_utc": "2026-08-05T12:00:00Z",
        "entry_shares": 10.0,
        "entry_cash_usd": 2.0,
        "exit_proceeds_usd": 4.0,
        "exit_fee_usd": 0.1,
        "realized_pnl_usd": 1.9,
        "event_url": "https://polymarket.com/event/amsterdam-test",
    }


def fact(maximum: float) -> dict:
    return {
        "captured_with_book": True,
        "fresh": True,
        "date_aligned": True,
        "verification_ready": True,
        "observed_max_c": maximum,
    }


def setup(tmp_path: Path) -> Path:
    outputs = tmp_path / "outputs"
    write_json(outputs / "weather_causal_candidates_one.json", {
        "rows": [candidate()],
    })
    write_json(outputs / "pair_market_settlement_cache.json", {})
    append_rows(outputs / "temperature_ladder_books/books_2026-08-05.jsonl", [
        {
            "token_id": "other",
            "captured_at_utc": "2026-08-05T11:00:00Z",
        },
        {
            "token_id": "token-1",
            "captured_at_utc": "2026-08-05T12:00:00Z",
            "weather_facts": fact(31.0),
            "bids_top": [{"price": 0.4, "size": 100}],
        },
        {
            "token_id": "token-1",
            "captured_at_utc": "2026-08-05T12:05:00Z",
            "weather_facts": fact(31.0),
            "bids_top": [{"price": 0.95, "size": 100}],
        },
    ])
    return outputs


def test_first_cycle_matches_confirmation_and_exit_economics(tmp_path: Path) -> None:
    outputs = setup(tmp_path)
    report, state = build(outputs, {})
    row = report["rows"][0]
    assert row["confirmation_at_tp"] == "TARGET_REACHED_NOT_GUARANTEED"
    assert row["treatment_status"] == "CLOSED_75_PERCENT"
    assert row["remainder_exit_price"] == 0.95
    assert row["treatment_25_75_pnl_usd"] == 6.082187
    assert report["summary"]["incremental_index"]["full_scan_tokens_this_cycle"] == 1
    assert state["safety"]["decision_influence"] is False


def test_unchanged_second_cycle_reads_no_historical_rows(tmp_path: Path) -> None:
    outputs = setup(tmp_path)
    first, state = build(outputs, {})
    second, second_state = build(outputs, state)
    assert second["rows"] == first["rows"]
    assert second["summary"]["incremental_index"]["matched_rows_this_cycle"] == 0
    assert second["summary"]["incremental_index"]["full_scan_tokens_this_cycle"] == 0
    assert second_state["path_offsets"] == state["path_offsets"]


def test_appended_rows_are_processed_once(tmp_path: Path) -> None:
    outputs = setup(tmp_path)
    _, state = build(outputs, {})
    append_rows(outputs / "temperature_ladder_books/books_2026-08-05.jsonl", [{
        "token_id": "token-1",
        "captured_at_utc": "2026-08-05T12:10:00Z",
        "weather_facts": fact(31.0),
        "bids_top": [{"price": 0.96, "size": 100}],
    }])
    report, state = build(outputs, state)
    assert report["summary"]["incremental_index"]["matched_rows_this_cycle"] == 1
    repeated, _ = build(outputs, state)
    assert repeated["summary"]["incremental_index"]["matched_rows_this_cycle"] == 0


def test_new_candidate_gets_one_time_backfill_without_rescanning_old_candidate(
    tmp_path: Path,
) -> None:
    outputs = setup(tmp_path)
    _, state = build(outputs, {})
    write_json(outputs / "weather_causal_candidates_two.json", {
        "rows": [candidate("token-2")],
    })
    append_rows(outputs / "temperature_ladder_books/books_2026-08-05.jsonl", [{
        "token_id": "token-2",
        "captured_at_utc": "2026-08-05T12:00:00Z",
        "weather_facts": fact(31.0),
        "bids_top": [{"price": 0.4, "size": 100}],
    }])
    report, _ = build(outputs, state)
    assert len(report["rows"]) == 2
    assert report["summary"]["incremental_index"]["full_scan_tokens_this_cycle"] == 1


def test_missing_archived_source_retains_cached_evaluation(tmp_path: Path) -> None:
    outputs = setup(tmp_path)
    first, state = build(outputs, {})
    (outputs / "temperature_ladder_books/books_2026-08-05.jsonl").unlink()
    second, _ = build(outputs, state)
    assert second["rows"] == first["rows"]
    assert second["summary"]["incremental_index"]["source_missing_paths"] == 2
    assert second["safety"]["orders_sent"] is False


def test_systemd_contract_is_incremental_paper_only_and_hardened() -> None:
    service = (
        ROOT / "deploy/systemd/polymeteo-confirmed-hold-shadow.service"
    ).read_text(encoding="utf-8")
    timer = (
        ROOT / "deploy/systemd/polymeteo-confirmed-hold-shadow.timer"
    ).read_text(encoding="utf-8")
    assert "build_confirmed_hold_shadow.py" in service
    assert "--state /opt/weather-hunt/new-chat/outputs/confirmed_hold_shadow/state.json" in service
    assert "MemoryMax=300M" in service
    assert "NoNewPrivileges=true" in service
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs" in service
    assert "OnUnitInactiveSec=30min" in timer


def test_canary_output_can_be_separated_from_source_outputs(tmp_path: Path) -> None:
    source_outputs = setup(tmp_path)
    report, state = build(source_outputs, {})
    canary = tmp_path / "canary"
    state_path = canary / "state.json"
    write(report, state, canary, state_path)
    assert (canary / "CONFIRMED_HOLD_SHADOW.json").exists()
    assert (canary / "CONFIRMED_HOLD_SHADOW.md").exists()
    assert state_path.exists()
    assert not (source_outputs / "CONFIRMED_HOLD_SHADOW.json").exists()


def test_partial_trailing_jsonl_record_is_retried_not_lost(tmp_path: Path) -> None:
    outputs = tmp_path / "outputs"
    write_json(outputs / "weather_causal_candidates_one.json", {
        "rows": [candidate()],
    })
    write_json(outputs / "pair_market_settlement_cache.json", {})
    book = outputs / "temperature_ladder_books/books_2026-08-05.jsonl"
    book.parent.mkdir(parents=True)
    complete = json.dumps({
        "token_id": "token-1",
        "captured_at_utc": "2026-08-05T12:00:00Z",
        "weather_facts": fact(31.0),
        "bids_top": [{"price": 0.4, "size": 100}],
    })
    split = len(complete) // 2
    book.write_text(complete[:split], encoding="utf-8")

    first, state = build(outputs, {})
    assert first["rows"][0]["confirmation_at_tp"] is None
    assert state["path_offsets"][str(book.resolve())]["offset"] == 0

    with book.open("a", encoding="utf-8") as stream:
        stream.write(complete[split:] + "\n")
    second, _ = build(outputs, state)
    assert second["rows"][0]["confirmation_at_tp"] == (
        "TARGET_REACHED_NOT_GUARANTEED"
    )


def test_first_candidate_backfill_reads_verified_cold_gzip_archive(
    tmp_path: Path,
) -> None:
    outputs = setup(tmp_path)
    hot = outputs / "temperature_ladder_books/books_2026-08-05.jsonl"
    archive = (
        tmp_path
        / "archive/cold/temperature_ladder_books/2026/08"
        / "books_2026-08-05.jsonl.gz"
    )
    archive.parent.mkdir(parents=True)
    with hot.open("rb") as source, gzip.open(archive, "wb") as destination:
        shutil.copyfileobj(source, destination)
    hot.unlink()

    report, state = build(outputs, {})
    row = report["rows"][0]
    assert row["confirmation_at_tp"] == "TARGET_REACHED_NOT_GUARANTEED"
    assert row["treatment_status"] == "CLOSED_75_PERCENT"
    logical = str(hot.resolve())
    assert state["path_offsets"][logical]["compressed"] is True
    assert state["path_offsets"][logical]["physical_path"] == str(archive)
    assert any(
        item["status"] == "scanned_archive" for item in state["last_scans"]
    )
    repeated, repeated_state = build(outputs, state)
    assert repeated["rows"] == report["rows"]
    assert repeated["summary"]["incremental_index"]["matched_rows_this_cycle"] == 0
    assert any(
        item["status"] == "archive_unchanged_cached"
        for item in repeated_state["last_scans"]
    )


def test_non_candidate_lines_are_skipped_before_json_decoding(tmp_path: Path) -> None:
    outputs = setup(tmp_path)
    book = outputs / "temperature_ladder_books/books_2026-08-05.jsonl"
    with book.open("a", encoding="utf-8") as stream:
        stream.write('{"token_id":"not-a-candidate",BROKEN_JSON\n')
    report, _ = build(outputs, {})
    assert report["rows"][0]["confirmation_at_tp"] == (
        "TARGET_REACHED_NOT_GUARANTEED"
    )
