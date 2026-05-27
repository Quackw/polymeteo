from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_upper_no_early_backfill import build_rows, run_backfill


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8",
    )


def legacy_upper_no_row(**kwargs) -> dict:
    row = {
        "timestamp_utc": "2026-05-22T10:00:00+00:00",
        "entry_key": "2026-05-22T10:00:00+00:00|KSEA|2026-05-22|23|NO",
        "side": "NO",
        "price": 0.24,
        "bucket_c": 23,
        "bucket_display": "23C",
        "icao": "KSEA",
        "city": "Seattle",
        "local_date": "2026-05-22",
        "thermal_core_label": "post_peak_upper_NO",
    }
    row.update(kwargs)
    return row


def test_backfill_normalizes_legacy_upper_no_rows_and_dedupes(tmp_path: Path) -> None:
    micro_live = tmp_path / "micro_live_entries.jsonl"
    auto_bot = tmp_path / "auto_bot_orders.jsonl"
    write_jsonl(
        micro_live,
        [
            legacy_upper_no_row(),
            legacy_upper_no_row(side="YES", entry_key="ignore-yes"),
            legacy_upper_no_row(thermal_core_label="confirmed_bucket_lag", entry_key="ignore-label"),
        ],
    )
    write_jsonl(auto_bot, [legacy_upper_no_row()])

    rows = build_rows(
        source_paths=[micro_live, auto_bot],
        generated_at_utc="2026-05-25T09:00:00+00:00",
    )

    assert len(rows) == 1
    row = rows[0]
    assert row["mode"] == "upper_bucket_no_lag_early_historical_backfill"
    assert row["historical_backfill"] is True
    assert row["native_executor_journal"] is False
    assert row["real_polymarket_order_sent"] is False
    assert row["thermal_core_label"] == "post_peak_upper_NO"
    assert row["simulated_shares"] == 4.1667
    assert row["legacy_source_file"] == str(micro_live)


def test_backfill_writes_summary_as_historical_context_only(tmp_path: Path) -> None:
    source = tmp_path / "micro_live_entries.jsonl"
    output_jsonl = tmp_path / "backfill.jsonl"
    output_summary = tmp_path / "backfill_summary.json"
    write_jsonl(
        source,
        [
            legacy_upper_no_row(icao="KSEA"),
            legacy_upper_no_row(icao="KLAX", entry_key="klax-key", real_polymarket_order_sent=True),
        ],
    )

    summary = run_backfill(
        source_paths=[source],
        output_jsonl=output_jsonl,
        output_summary_json=output_summary,
        generated_at_utc="2026-05-25T09:00:00+00:00",
    )

    assert summary["rows"] == 2
    assert summary["real_orders_sent"] == 1
    assert summary["by_icao"] == {"KLAX": 1, "KSEA": 1}
    assert summary["policy"] == "Historical context only; do not merge into native executor journal."
    assert output_jsonl.exists()
    assert json.loads(output_summary.read_text(encoding="utf-8"))["rows"] == 2
