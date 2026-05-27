from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_upper_no_cap_sensitivity_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def row(icao: str, label: str, price: float, pnl: float, status: str = "target_hit") -> dict:
    return {
        "strategy": "upper_bucket_NO_lag_early",
        "thermal_core_label": label,
        "icao": icao,
        "city": icao,
        "local_date": "2026-05-25",
        "side": "NO",
        "entry_price": price,
        "exit_status": status,
        "is_closed": True,
        "paper_pnl_usd": pnl,
        "order_key": f"{icao}|{label}|{price}",
    }


def test_cap_sensitivity_shows_current_cap_excludes_expensive_losses(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    write_json(
        exit_json,
        {
            "summary": {"early_orders": 4, "closed": 4, "wins": 2, "losses_or_flat": 2},
            "rows": [
                row("KSEA", "post_peak_upper_NO", 0.026, 10.0),
                row("EDDM", "pre_peak_stall_upper_NO", 0.075, 5.0),
                row("LEMD", "post_peak_upper_NO", 0.335, -0.79, "stop_hit"),
                row("RKSI", "pre_peak_stall_upper_NO", 0.18, -0.55, "stop_hit"),
            ],
        },
    )

    payload = build_payload(
        exit_monitor_json=exit_json,
        caps=[0.05, 0.08, 0.18, 0.35],
        generated_at_utc="2026-05-25T19:00:00+00:00",
    )

    current = payload["current_cap_summary"]
    assert current["cap"] == 0.08
    assert current["rows"] == 2
    assert current["wins"] == 2
    assert current["losses_or_flat"] == 0
    assert current["excluded_losses_or_flat"] == 2
    assert payload["operator_takeaways"]["current_cap_excludes_all_known_losses"] is True


def test_cap_sensitivity_breaks_down_current_cap_by_label(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    write_json(
        exit_json,
        {
            "rows": [
                row("KSEA", "post_peak_upper_NO", 0.026, 10.0),
                row("EDDM", "pre_peak_stall_upper_NO", 0.075, 5.0),
            ]
        },
    )

    payload = build_payload(exit_monitor_json=exit_json, caps=[0.08])
    by_label = payload["current_cap_summary"]["by_label_detail"]

    assert by_label["post_peak_upper_NO"]["wins"] == 1
    assert by_label["pre_peak_stall_upper_NO"]["wins"] == 1
