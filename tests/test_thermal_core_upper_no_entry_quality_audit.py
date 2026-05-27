from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_upper_no_entry_quality_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def row(
    icao: str,
    price: float,
    pnl: float,
    *,
    status: str = "target_hit",
    label: str = "post_peak_upper_NO",
    quote_age: float = 0.0,
) -> dict:
    return {
        "order_key": f"{icao}|{label}|{price}",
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
        "quote_snapshot_age_min": quote_age,
    }


def test_entry_quality_keeps_only_cap_fresh_clean_rows(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    write_json(
        exit_json,
        {
            "rows": [
                row("KSEA", 0.04, 10.0),
                row("KLGA", 0.07, 5.0, status="timeout"),
                row("LEMD", 0.18, -0.5, status="timeout"),
                row("NZWN", 0.03, 1.0, status="timeout", quote_age=300.0),
            ]
        },
    )

    payload = build_payload(exit_monitor_json=exit_json, generated_at_utc="2026-05-25T20:00:00+00:00")

    assert payload["all_rows_summary"]["rows"] == 4
    assert payload["micro_live_candidate_summary"]["rows"] == 2
    assert payload["micro_live_candidate_summary"]["wins"] == 2
    assert payload["micro_live_candidate_summary"]["losses_or_flat"] == 0
    assert payload["exclusion_reason_counts"]["entry_above_cap"] == 1
    assert payload["exclusion_reason_counts"]["quote_not_fresh"] == 1


def test_entry_quality_breaks_down_price_bands_and_loss_rows(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    write_json(
        exit_json,
        {
            "rows": [
                row("KSEA", 0.04, 10.0),
                row("LEMD", 0.18, -0.5, status="timeout", label="pre_peak_stall_upper_NO"),
            ]
        },
    )

    payload = build_payload(exit_monitor_json=exit_json)

    assert payload["by_price_band"]["0.00-0.08_micro_live"]["wins"] == 1
    assert payload["by_price_band"]["0.12-0.18_research_shadow"]["losses_or_flat"] == 1
    assert payload["loss_rows"][0]["icao"] == "LEMD"
    assert "entry_above_cap:0.180>0.08" in payload["loss_rows"][0]["exclusion_reasons"]


def test_entry_quality_cap_fresh_summary_keeps_cheap_stop_losses_visible(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    write_json(
        exit_json,
        {
            "rows": [
                row("LEMD", 0.04, 10.0),
                row("RKSI", 0.025, -0.98, status="stop_hit"),
            ]
        },
    )

    payload = build_payload(exit_monitor_json=exit_json)

    assert payload["micro_live_candidate_summary"]["rows"] == 1
    assert payload["micro_live_candidate_summary"]["losses_or_flat"] == 0
    assert payload["micro_live_cap_fresh_summary"]["rows"] == 2
    assert payload["micro_live_cap_fresh_summary"]["losses_or_flat"] == 1
    assert payload["operator_takeaways"]["keep_cap_0_08"] is False
    assert payload["micro_live_cap_fresh_loss_rows"][0]["icao"] == "RKSI"
