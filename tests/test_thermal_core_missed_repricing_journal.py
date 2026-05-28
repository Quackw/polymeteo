from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_missed_repricing_journal import build_payload


def write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_missed_repricing_journal_creates_printed_yes_paper_trigger(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    bucket_json = tmp_path / "bucket.json"
    journal_jsonl = tmp_path / "journal.jsonl"
    paper_jsonl = tmp_path / "paper.jsonl"
    write_json(
        corridor_json,
        {
            "rows": [
                {
                    "timestamp_utc": "2026-05-28T12:01:00+00:00",
                    "icao": "EGLC",
                    "city": "London",
                    "region": "Europe",
                    "local_date": "2026-05-28",
                    "strategy_label": "printed_bucket_market_lag",
                    "thermal_core_corridor_decision": "block_live_corridor",
                    "candidate_yes_price": 0.35,
                    "fresh_yes_price": 0.999,
                    "actual_market_bucket": 31,
                    "market_unit": "C",
                    "corridor_blockers": [
                        "market_repriced_before_corridor: printed_bucket_market_lag: 0.350 -> 0.999"
                    ],
                }
            ]
        },
    )
    write_json(bucket_json, {"rows": []})

    payload = build_payload(
        live_corridor_json=Path(corridor_json),
        bucket_flip_watch_json=Path(bucket_json),
        journal_jsonl=journal_jsonl,
        paper_trigger_jsonl=paper_jsonl,
        generated_at_utc="2026-05-28T12:05:00+00:00",
    )

    assert payload["summary"]["new_journal_rows_appended"] == 1
    assert payload["summary"]["new_paper_triggers_appended"] == 1
    row = payload["rows"][0]
    assert row["repricing_class"] == "printed_bucket_market_lag_early"
    assert row["paper_trigger_eligible"] is True
    assert row["live_allowed"] is False
    trigger = payload["paper_trigger_rows"][0]
    assert trigger["side"] == "YES"
    assert trigger["real_polymarket_order_sent"] is False


def test_missed_repricing_journal_creates_upper_no_paper_trigger(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    bucket_json = tmp_path / "bucket.json"
    journal_jsonl = tmp_path / "journal.jsonl"
    paper_jsonl = tmp_path / "paper.jsonl"
    write_json(
        corridor_json,
        {
            "rows": [
                {
                    "timestamp_utc": "2026-05-28T13:01:00+00:00",
                    "icao": "UUWW",
                    "city": "Moscow",
                    "local_date": "2026-05-28",
                    "strategy_label": "post_peak_upper_NO",
                    "candidate_no_price": 0.22,
                    "fresh_no_price": 0.9995,
                    "target_bucket_c": 11,
                    "market_unit": "C",
                    "corridor_blockers": ["market_repriced_before_corridor: post_peak_upper_NO: 0.220 -> 0.999"],
                }
            ]
        },
    )
    write_json(bucket_json, {"rows": []})

    payload = build_payload(
        live_corridor_json=corridor_json,
        bucket_flip_watch_json=bucket_json,
        journal_jsonl=journal_jsonl,
        paper_trigger_jsonl=paper_jsonl,
        generated_at_utc="2026-05-28T13:05:00+00:00",
    )

    assert payload["summary"]["by_class"] == {"upper_bucket_NO_repricing_early": 1}
    assert payload["summary"]["new_paper_triggers_appended"] == 1
    trigger = payload["paper_trigger_rows"][0]
    assert trigger["side"] == "NO"
    assert trigger["entry_price"] == 0.22
    assert trigger["live_allowed"] is False


def test_missed_repricing_journal_records_completed_after_fact_without_trigger(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    bucket_json = tmp_path / "bucket.json"
    journal_jsonl = tmp_path / "journal.jsonl"
    paper_jsonl = tmp_path / "paper.jsonl"
    write_json(corridor_json, {"rows": []})
    write_json(
        bucket_json,
        {
            "rows": [
                {
                    "action": "completed_bucket_flip_learn",
                    "icao": "EHAM",
                    "city": "Amsterdam",
                    "region": "Europe",
                    "local_date": "2026-05-28",
                    "actual_market_bucket": 25,
                    "market_unit": "C",
                    "printed_yes": 0.998,
                    "upper_yes": 0.001,
                    "upper_no": 0.999,
                    "upper_bucket_label": "26",
                }
            ]
        },
    )

    payload = build_payload(
        live_corridor_json=corridor_json,
        bucket_flip_watch_json=bucket_json,
        journal_jsonl=journal_jsonl,
        paper_trigger_jsonl=paper_jsonl,
        generated_at_utc="2026-05-28T14:05:00+00:00",
    )

    assert payload["summary"]["new_journal_rows_appended"] == 1
    assert payload["summary"]["new_paper_triggers_appended"] == 0
    assert payload["rows"][0]["event_type"] == "completed_after_fact"
    assert payload["rows"][0]["permission"] == "learn_only_completed_after_fact"
