from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_core_forward_closeout_v2 import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def ladder_row(icao: str = "ZUCK") -> dict:
    return {
        "ladder": "manual_micro_ready",
        "score": 92,
        "icao": icao,
        "city": "Test City",
        "strategy": "printed_bucket_market_lag_v2",
        "side": "YES",
        "sample_bucket_c": 25,
        "best_entry": 0.12,
        "paper_pnl_usd": 5.0,
        "evidence_blockers": [],
    }


def test_forward_closeout_marks_clean_pre_signal(tmp_path: Path) -> None:
    ladder = tmp_path / "ladder.json"
    pre = tmp_path / "pre.json"
    write_json(ladder, {"rows": [ladder_row()]})
    write_json(
        pre,
        {
            "rows": [
                {
                    "icao": "ZUCK",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "verdict": "pre_helicopter_rehearsal_candidate",
                    "priority": "urgent",
                    "score": 90,
                    "blockers": [],
                    "current_price": 0.14,
                }
            ]
        },
    )

    payload = build_payload(ladder_json=ladder, pre_helicopter_json=pre)

    assert payload["summary"]["forward_clean"] == 1
    assert payload["rows"][0]["status"] == "forward_clean"
    assert payload["rows"][0]["blockers"] == []


def test_forward_closeout_marks_after_fact_signal_as_late(tmp_path: Path) -> None:
    ladder = tmp_path / "ladder.json"
    pre = tmp_path / "pre.json"
    write_json(ladder, {"rows": [ladder_row()]})
    write_json(
        pre,
        {
            "rows": [
                {
                    "icao": "ZUCK",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "verdict": "blocked_pre_helicopter",
                    "priority": "blocked",
                    "score": 40,
                    "blockers": ["after_fact_price:0.998>=0.80"],
                    "current_price": 0.998,
                }
            ]
        },
    )

    payload = build_payload(ladder_json=ladder, pre_helicopter_json=pre)

    assert payload["summary"]["late_after_fact"] == 1
    assert payload["rows"][0]["status"] == "late_after_fact"


def test_forward_closeout_reports_missing_signal(tmp_path: Path) -> None:
    ladder = tmp_path / "ladder.json"
    pre = tmp_path / "pre.json"
    write_json(ladder, {"rows": [ladder_row()]})
    write_json(pre, {"rows": []})

    payload = build_payload(ladder_json=ladder, pre_helicopter_json=pre)

    assert payload["summary"]["missing_forward_signal"] == 1
    assert payload["rows"][0]["status"] == "missing_forward_signal"
