from __future__ import annotations

import csv
import json
from pathlib import Path

from scripts.decision_coverage_audit import run_decision_coverage_audit


def write_runtime(path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                "STATIONS = {",
                "    'LLBG': {'name': 'Tel Aviv'},",
                "    'LEMD': {'name': 'Madrid'},",
                "}",
                "TELEGRAM_ACTIVE_ICAOS = ('LLBG', 'LEMD')",
                "TELEGRAM_ALERT_ICAOS = ('LLBG',)",
                "",
            ]
        ),
        encoding="utf-8",
    )


def write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


def write_preview(path: Path) -> None:
    rows = [
        {
            "icao": "LLBG",
            "decision": "NO_TRADE",
            "contract_label": "27",
            "preview_verdict": "block_preview",
            "preview_status": "blocked",
            "updated_at_utc": "2026-05-19T12:00:00+00:00",
        }
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def test_decision_coverage_audit_flags_learning_and_closeout_gaps(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime.py"
    safety = tmp_path / "safety.json"
    minute = tmp_path / "minute.json"
    signals = tmp_path / "signals.json"
    shortlist = tmp_path / "shortlist.json"
    preview = tmp_path / "preview.csv"
    replay = tmp_path / "replay.json"
    resolver = tmp_path / "resolver.json"
    learning = tmp_path / "learning.jsonl"
    output_json = tmp_path / "audit.json"
    output_csv = tmp_path / "audit.csv"
    output_md = tmp_path / "audit.md"

    write_runtime(runtime)
    write_json(
        minute,
        {
            "cities": {
                "LLBG": {"status": "fresh", "age_seconds": 12},
                "LEMD": {"status": "fresh", "age_seconds": 15},
            }
        },
    )
    write_json("unused" if False else safety, {"cities": [{"icao": "LLBG"}, {"icao": "LEMD"}]})
    write_json(signals, {"cities": [{"icao": "LLBG", "decision": "WAIT"}]})
    write_json(
        shortlist,
        {
            "rows": [
                {
                    "icao": "LLBG",
                    "city": "Tel Aviv",
                    "side": "NO",
                    "bucket_c": 27,
                    "polymarket_url": "https://polymarket.com/event/test",
                }
            ]
        },
    )
    write_preview(preview)
    learning.write_text(
        json.dumps({"icao": "LLBG", "timestamp_utc": "2026-05-19T12:01:00+00:00"}) + "\n",
        encoding="utf-8",
    )
    write_json(replay, {"rows": []})
    write_json(
        resolver,
        {
            "unresolved_rows": [{"icao": "LLBG", "local_date": "2026-05-19", "side": "NO"}],
            "resolved_rows": [],
        },
    )

    payload = run_decision_coverage_audit(
        runtime_path=runtime,
        temperature_dashboard_json=safety,
        minute_state_json=minute,
        polytrade_signals_json=signals,
        daily_shortlist_json=shortlist,
        preview_gate_csv=preview,
        micro_live_replay_json=replay,
        closeout_resolver_json=resolver,
        shadow_learning_jsonl=learning,
        output_json=output_json,
        output_csv=output_csv,
        output_md=output_md,
    )

    rows = {row["icao"]: row for row in payload["rows"]}
    assert rows["LLBG"]["has_market"] is True
    assert rows["LLBG"]["has_decision"] is True
    assert rows["LLBG"]["has_learning_row"] is True
    assert rows["LLBG"]["coverage_status"] == "warning_closeout_gap"
    assert "open_closeout_gap" in rows["LLBG"]["issues"]

    assert rows["LEMD"]["has_runtime_data"] is True
    assert rows["LEMD"]["coverage_status"] == "warning_learning_gap"
    assert "no_learning_row" in rows["LEMD"]["issues"]
    assert "no_decision_row" in rows["LEMD"]["issues"]
    assert output_json.exists()
    assert output_csv.exists()
    assert output_md.exists()
