from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_upper_no_shadow_integrity_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def row(
    order_key: str,
    price: float,
    pnl: float,
    status: str = "target_hit",
    exit_time: str = "2026-05-25T12:30:00+00:00",
    deadline: str = "2026-05-25T13:00:00+00:00",
    quote_age: float = 0.0,
) -> dict:
    return {
        "strategy": "upper_bucket_NO_lag_early",
        "thermal_core_label": "post_peak_upper_NO",
        "icao": "KSEA",
        "city": "Seattle",
        "local_date": "2026-05-25",
        "side": "NO",
        "entry_price": price,
        "exit_status": status,
        "is_closed": True,
        "paper_pnl_usd": pnl,
        "order_key": order_key,
        "timestamp_utc": "2026-05-25T20:00:00+00:00",
        "deadline_utc": deadline,
        "exit_timestamp_utc": exit_time,
        "quote_found": True,
        "quote_sequence_count": 3,
        "quote_snapshot_age_min": quote_age,
    }


def test_shadow_integrity_marks_late_target_stop_as_non_ecological(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    write_json(
        exit_json,
        {
            "rows": [
                row("clean", 0.04, 10.0),
                row(
                    "late-loss",
                    0.18,
                    -0.5,
                    "stop_hit",
                    exit_time="2026-05-25T13:15:00+00:00",
                ),
            ]
        },
    )

    payload = build_payload(exit_monitor_json=exit_json, generated_at_utc="2026-05-25T14:00:00+00:00")

    assert payload["raw_shadow_summary"]["rows"] == 2
    assert payload["raw_shadow_summary"]["losses_or_flat"] == 1
    assert payload["deadline_strict_summary"]["rows"] == 1
    assert payload["issue_summary"]["target_or_stop_after_deadline"] == 1
    assert payload["verdict"]["raw_42_2_is_fully_ecological"] is False


def test_shadow_integrity_reports_cap_0_08_strict_fresh_subset(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    write_json(
        exit_json,
        {
            "rows": [
                row("cap-clean", 0.04, 10.0),
                row("cap-stale", 0.05, 5.0, quote_age=200.0),
                row("expensive-clean", 0.18, 8.0),
            ]
        },
    )

    payload = build_payload(exit_monitor_json=exit_json)

    assert payload["cap_0_08_raw_summary"]["rows"] == 2
    assert payload["cap_0_08_ecological_strict_fresh_summary"]["rows"] == 1
    assert payload["cap_0_08_ecological_strict_fresh_summary"]["wins"] == 1
    assert payload["issue_summary"]["quote_age_over_120m"] == 1


def test_shadow_integrity_detects_duplicate_keys_and_positive_stop(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    write_json(
        exit_json,
        {
            "rows": [
                row("dup", 0.03, 1.0, "stop_hit"),
                row("dup", 0.04, 2.0),
            ]
        },
    )

    payload = build_payload(exit_monitor_json=exit_json)

    assert payload["issue_summary"]["duplicate_order_key"] == 2
    assert payload["issue_summary"]["stop_hit_positive_pnl"] == 1
    assert payload["verdict"]["raw_42_2_is_stored_not_duplicate_artifact"] is False


def test_shadow_integrity_excludes_post_peak_rows_before_local_post_peak_window(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    early = row("austin-morning", 0.01, -0.4, "stop_hit")
    early["icao"] = "KAUS"
    early["timestamp_utc"] = "2026-05-28T12:01:37+00:00"
    early["exit_timestamp_utc"] = "2026-05-28T12:01:37+00:00"
    early["deadline_utc"] = "2026-05-28T14:01:37+00:00"
    clean = row("austin-afternoon", 0.01, 10.0, "target_hit")
    clean["icao"] = "KAUS"
    clean["timestamp_utc"] = "2026-05-28T20:01:37+00:00"
    clean["exit_timestamp_utc"] = "2026-05-28T20:31:37+00:00"
    clean["deadline_utc"] = "2026-05-28T22:01:37+00:00"
    write_json(exit_json, {"rows": [early, clean]})

    payload = build_payload(exit_monitor_json=exit_json)

    assert payload["cap_0_08_raw_summary"]["rows"] == 2
    assert payload["cap_0_08_ecological_strict_fresh_summary"]["rows"] == 1
    assert payload["cap_0_08_ecological_strict_fresh_summary"]["wins"] == 1
    assert payload["issue_summary"]["post_peak_upper_no_entry_too_early_local"] == 1
