from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "work/build_wu_transition_evidence.py"


def append(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row) + "\n")


def book(at: str, ask: float) -> dict:
    return {
        "icao": "OEJN",
        "local_date": "2026-08-04",
        "bucket_label": "37",
        "side": "YES",
        "fetch_status": "ok",
        "captured_at_utc": at,
        "token_id": "yes-37",
        "best_ask": ask,
        "best_bid": ask - .02,
        "book_hash": f"h-{at}",
    }


def run(outputs: Path) -> dict:
    subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--outputs",
            str(outputs),
            "--days",
            "1",
            "--now",
            "2026-08-04T12:10:00+00:00",
            "--bootstrap-bytes",
            "1048576",
        ],
        check=True,
        cwd="/tmp",
        capture_output=True,
        text=True,
    )
    return json.loads((outputs / "WU_TRANSITION_EVIDENCE.json").read_text())


def test_incremental_index_preserves_causal_before_and_after_quotes(tmp_path: Path) -> None:
    outputs = tmp_path / "outputs"
    append(outputs / "wu_fast_current_snapshots_2026-08-04.jsonl", [{
        "station": "OEJN",
        "city": "Jeddah",
        "market_date": "2026-08-04",
        "observed_local_date": "2026-08-04",
        "effective_local_day_max_native": 37,
        "effective_local_day_max_first_seen_utc": "2026-08-04T12:00:00+00:00",
        "effective_local_day_max_source": "wu_history",
        "observed_at_utc": "2026-08-04T11:59:00+00:00",
    }])
    books = outputs / "temperature_ladder_books/books_2026-08-04.jsonl"
    append(books, [
        book("2026-08-04T11:59:00+00:00", .30),
        book("2026-08-04T12:01:00+00:00", .42),
    ])

    first = run(outputs)
    row = first["rows"][0]
    assert row["last_quote_before_wu"]["best_ask"] == .30
    assert row["first_quote_after_wu"]["best_ask"] == .42
    assert row["first_causal_entry_ask"] == .42
    first_bytes = first["bytes_scanned_this_cycle"]

    second = run(outputs)
    assert second["bytes_scanned_this_cycle"] == 0
    append(books, [book("2026-08-04T12:05:00+00:00", .60)])
    third = run(outputs)
    assert 0 < third["bytes_scanned_this_cycle"] < first_bytes
    assert third["rows"][0]["first_causal_entry_ask"] == .42
    assert third["paper_only"] is True
    assert third["order_permission"] is False
