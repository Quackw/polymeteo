from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path

from scripts.micro_live_closeout_resolver import build_payload, run_resolver


def write_daily(path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["icao", "city", "local_date", "daily_max_c", "obs_count", "regime"])
        writer.writeheader()
        writer.writerow(
            {
                "icao": "RJTT",
                "city": "Tokyo",
                "local_date": "2026-05-13",
                "daily_max_c": "26.0",
                "obs_count": "68",
                "regime": "weather_cap",
            }
        )


def test_resolver_closes_missing_no_from_local_daily_fact(tmp_path: Path) -> None:
    daily = tmp_path / "daily.csv"
    write_daily(daily)
    payload = build_payload(
        {
            "rows": [
                {
                    "bucket_c": 25,
                    "city": "Tokyo",
                    "icao": "RJTT",
                    "local_date": "2026-05-13",
                    "micro_outcome": "missing_closeout",
                    "price": 0.76,
                    "side": "NO",
                    "stake_usd": 1,
                }
            ]
        },
        daily_fact_csv=daily,
        reference_date=date(2026, 5, 19),
        generated_at_utc="2026-05-19T00:00:00+00:00",
    )

    assert payload["summary"]["resolved_from_local_daily_fact"] == 1
    assert payload["summary"]["resolved_wins"] == 1
    row = payload["resolved_rows"][0]
    assert row["resolved_micro_outcome"] == "NO_win"
    assert row["fact"]["actual_bucket_c"] == 26.0


def test_resolver_leaves_current_day_pending(tmp_path: Path) -> None:
    daily = tmp_path / "daily.csv"
    write_daily(daily)
    payload = build_payload(
        {
            "rows": [
                {
                    "bucket_c": 14,
                    "city": "Wellington",
                    "icao": "NZWN",
                    "local_date": "2026-05-19",
                    "micro_outcome": "pending",
                    "price": 0.57,
                    "side": "NO",
                    "stake_usd": 1,
                }
            ]
        },
        daily_fact_csv=daily,
        reference_date=date(2026, 5, 19),
        generated_at_utc="2026-05-19T00:00:00+00:00",
    )

    assert payload["summary"]["resolved_from_local_daily_fact"] == 0
    assert payload["summary"]["still_unresolved"] == 1
    assert payload["unresolved_rows"][0]["resolver_status"] == "still_open_day"


def test_resolver_falls_back_to_day_state_when_daily_csv_missing(tmp_path: Path) -> None:
    missing_daily = tmp_path / "missing.csv"
    day_state = tmp_path / "day_state.json"
    day_state.write_text(
        json.dumps(
            {
                "LLBG": {
                    "date": "2026-05-20",
                    "day_max": 26.0,
                    "day_max_time_local": "10:52",
                    "last_day_state_info": {"state": "PEAK_LOCKED"},
                }
            }
        ),
        encoding="utf-8",
    )

    payload = build_payload(
        {
            "rows": [
                {
                    "bucket_c": 26,
                    "city": "Tel Aviv",
                    "icao": "LLBG",
                    "local_date": "2026-05-20",
                    "micro_outcome": "pending",
                    "price": 0.07,
                    "side": "NO",
                    "stake_usd": 2.75,
                }
            ]
        },
        daily_fact_csv=missing_daily,
        day_state_json=day_state,
        source_closeout_jsonl=tmp_path / "missing_source_closeout.jsonl",
        day_max_regression_jsonl=tmp_path / "missing_day_max_regression.jsonl",
        reference_date=date(2026, 5, 21),
        generated_at_utc="2026-05-21T00:00:00+00:00",
    )

    assert payload["summary"]["resolved_from_local_daily_fact"] == 1
    row = payload["resolved_rows"][0]
    assert row["resolved_micro_outcome"] == "NO_lose"
    assert row["fact"]["source"] == str(day_state)


def test_resolver_uses_source_closeout_and_regression_fallback(tmp_path: Path) -> None:
    missing_daily = tmp_path / "missing.csv"
    missing_day_state = tmp_path / "missing_day_state.json"
    source_closeout = tmp_path / "source_closeout.jsonl"
    regression = tmp_path / "day_max_regression.jsonl"
    source_closeout.write_text(
        json.dumps(
            {
                "audit_status": "finalized",
                "icao": "LFPG",
                "date_local": "2026-05-20",
                "has_day_max": True,
                "day_max": 20.4,
                "timestamp_utc": "2026-05-20T22:00:00+00:00",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    regression.write_text(
        json.dumps(
            {
                "icao": "NZWN",
                "date": "2026-05-20",
                "saved_max": 14.6,
                "timestamp_utc": "2026-05-20T23:00:00+00:00",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    payload = build_payload(
        {
            "rows": [
                {
                    "bucket_c": 20,
                    "city": "Paris",
                    "icao": "LFPB",
                    "local_date": "2026-05-20",
                    "micro_outcome": "pending",
                    "price": 0.20,
                    "side": "YES",
                },
                {
                    "bucket_c": 15,
                    "city": "Wellington",
                    "icao": "NZWN",
                    "local_date": "2026-05-20",
                    "micro_outcome": "pending",
                    "price": 0.30,
                    "side": "NO",
                },
            ]
        },
        daily_fact_csv=missing_daily,
        day_state_json=missing_day_state,
        source_closeout_jsonl=source_closeout,
        day_max_regression_jsonl=regression,
        reference_date=date(2026, 5, 21),
        generated_at_utc="2026-05-21T00:00:00+00:00",
    )

    assert payload["summary"]["resolved_from_local_daily_fact"] == 2
    by_icao = {row["icao"]: row for row in payload["resolved_rows"]}
    assert by_icao["LFPB"]["resolved_micro_outcome"] == "YES_win"
    assert by_icao["LFPB"]["fact"]["source_layer"] == "source_closeout_audit"
    assert by_icao["NZWN"]["resolved_micro_outcome"] == "NO_lose"
    assert by_icao["NZWN"]["fact"]["source_layer"] == "day_max_regression_audit_fallback"


def test_run_resolver_writes_reports(tmp_path: Path) -> None:
    daily = tmp_path / "daily.csv"
    replay = tmp_path / "replay.json"
    output_json = tmp_path / "resolver.json"
    output_md = tmp_path / "resolver.md"
    write_daily(daily)
    replay.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "bucket_c": 25,
                        "city": "Tokyo",
                        "icao": "RJTT",
                        "local_date": "2026-05-13",
                        "micro_outcome": "missing_closeout",
                        "price": 0.76,
                        "side": "NO",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    payload = run_resolver(
        replay_json=replay,
        daily_fact_csv=daily,
        output_json=output_json,
        output_md=output_md,
        reference_date=date(2026, 5, 19),
    )

    assert payload["summary"]["resolved_from_local_daily_fact"] == 1
    assert output_json.exists()
    assert "Micro-Live Closeout Resolver" in output_md.read_text(encoding="utf-8")
