from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from scripts.thermal_core_confirmed_lag_learning_closeout import (
    build_payload,
    run_thermal_core_confirmed_lag_learning_closeout,
)


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows) + "\n",
        encoding="utf-8",
    )


def observation(icao: str, lane: str, **kwargs) -> dict:
    row = {
        "observation_key": f"obs-{icao}-{lane}",
        "generated_at_utc": "2026-05-27T13:00:00+00:00",
        "strategy": "confirmed_bucket_lag",
        "learning_lane": lane,
        "learning_pressure": "background_confirmed_lag_learning",
        "counts_toward_core_strategy_pnl": lane == "v2_forward_paper",
        "city_tier": "v2_whitelist" if lane == "v2_forward_paper" else "hard_exclude",
        "source_permission": "watch_only",
        "source_reason": "fixture",
        "icao": icao,
        "city": icao,
        "local_date": "2026-05-26",
        "side": "YES",
        "bucket_c": 26,
        "entry_price": 0.25,
        "entry_price_band": 0.25,
    }
    row.update(kwargs)
    return row


def closeout(icao: str, status: str, outcome: str, **kwargs) -> dict:
    row = {
        "label": "confirmed_bucket_lag",
        "icao": icao,
        "city": icao,
        "local_date": "2026-05-26",
        "bucket_c": 26,
        "side": "YES",
        "status": status,
        "outcome": outcome,
        "actual_max_c": 26.2,
        "actual_market_bucket": 26,
        "resolution_basis": "fixture",
    }
    row.update(kwargs)
    return row


def test_learning_closeout_classifies_core_and_blocked_rows(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.jsonl"
    closeout_json = tmp_path / "closeout.json"
    closeout_csv = tmp_path / "missing.csv"
    write_jsonl(
        ledger,
        [
            observation("EHAM", "v2_forward_paper", entry_price=0.10),
            observation("LLBG", "v2_forward_paper", entry_price=0.40),
            observation("NZWN", "source_repair_watch", entry_price=0.20),
            observation("LIMC", "hard_exclude_evidence_only", entry_price=0.35),
            observation("EFHK", "collect_watch_only", local_date="2026-05-27"),
        ],
    )
    write_json(
        closeout_json,
        {
            "rows": [
                closeout("EHAM", "win", "YES_win"),
                closeout("LLBG", "loss", "YES_lose", actual_market_bucket=27),
                closeout("NZWN", "win", "YES_win"),
                closeout("LIMC", "loss", "YES_lose", actual_market_bucket=27),
            ]
        },
    )

    payload = build_payload(
        ledger_jsonl=ledger,
        closeout_json=closeout_json,
        closeout_csv=closeout_csv,
        generated_at_utc="2026-05-27T14:00:00+00:00",
        reference_date=date(2026, 5, 28),
    )

    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert payload["summary"]["learning_observations"] == 5
    assert payload["summary"]["closed"] == 4
    assert payload["summary"]["wins"] == 2
    assert payload["summary"]["losses"] == 2
    assert payload["summary"]["by_blocker_quality"] == {
        "blocked_or_noncore_correctly_rejected": 1,
        "blocked_or_noncore_would_have_won": 1,
        "core_candidate_bad": 1,
        "core_candidate_good": 1,
        "pending_learning_closeout": 1,
    }
    assert by_icao["EHAM"]["blocker_quality"] == "core_candidate_good"
    assert by_icao["LLBG"]["blocker_quality"] == "core_candidate_bad"
    assert by_icao["NZWN"]["blocker_quality"] == "blocked_or_noncore_would_have_won"
    assert by_icao["LIMC"]["blocker_quality"] == "blocked_or_noncore_correctly_rejected"
    assert by_icao["EFHK"]["closeout_status"] == "no_closeout_match"


def test_learning_closeout_marks_current_day_without_match_as_pending(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.jsonl"
    closeout_json = tmp_path / "closeout.json"
    closeout_csv = tmp_path / "missing.csv"
    write_jsonl(ledger, [observation("EFHK", "collect_watch_only", local_date="2026-05-27")])
    write_json(closeout_json, {"rows": []})

    payload = build_payload(
        ledger_jsonl=ledger,
        closeout_json=closeout_json,
        closeout_csv=closeout_csv,
        reference_date=date(2026, 5, 27),
    )

    assert payload["rows"][0]["closeout_status"] == "pending_closeout"
    assert payload["rows"][0]["blocker_quality"] == "pending_learning_closeout"


def test_learning_closeout_falls_back_to_csv(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.jsonl"
    closeout_json = tmp_path / "empty.json"
    closeout_csv = tmp_path / "closeout.csv"
    write_jsonl(ledger, [observation("LFPB", "v2_forward_paper", entry_price=0.30)])
    write_json(closeout_json, {})
    closeout_csv.write_text(
        "label,icao,city,local_date,bucket_c,side,status,outcome,actual_market_bucket\n"
        "confirmed_bucket_lag,LFPB,Paris,2026-05-26,26,YES,win,YES_win,26\n",
        encoding="utf-8",
    )

    payload = build_payload(ledger_jsonl=ledger, closeout_json=closeout_json, closeout_csv=closeout_csv)

    assert payload["summary"]["closed"] == 1
    assert payload["summary"]["wins"] == 1
    assert payload["rows"][0]["blocker_quality"] == "core_candidate_good"


def test_learning_closeout_writes_reports(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.jsonl"
    closeout_json = tmp_path / "closeout.json"
    closeout_csv = tmp_path / "closeout.csv"
    output_json = tmp_path / "report.json"
    output_md = tmp_path / "report.md"
    output_csv = tmp_path / "report.csv"
    write_jsonl(ledger, [observation("EHAM", "v2_forward_paper")])
    write_json(closeout_json, {"rows": [closeout("EHAM", "win", "YES_win")]})

    payload = run_thermal_core_confirmed_lag_learning_closeout(
        ledger_jsonl=ledger,
        closeout_json=closeout_json,
        closeout_csv=closeout_csv,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
    )

    assert payload["summary"]["wins"] == 1
    assert output_json.exists()
    assert output_md.read_text(encoding="utf-8").startswith("# Thermal Core Confirmed-Lag Learning Closeout")
    assert "core_candidate_good" in output_csv.read_text(encoding="utf-8")
