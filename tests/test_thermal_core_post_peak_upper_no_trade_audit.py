from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_post_peak_upper_no_trade_audit import build_payload, run_thermal_core_post_peak_upper_no_trade_audit


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def row(
    icao: str,
    label: str,
    entry: float,
    pnl: float,
    *,
    micro_live_eligible: bool = False,
    quote_age: float = 0.0,
) -> dict:
    return {
        "icao": icao,
        "city": icao,
        "local_date": "2026-05-25",
        "label": label,
        "entry_price": entry,
        "price_band": "0.00-0.08_micro_live" if entry <= 0.08 else "0.18+_research_only",
        "exit_status": "target_hit" if pnl > 0 else "timeout",
        "paper_pnl_usd": pnl,
        "quote_snapshot_age_min": quote_age,
        "micro_live_eligible": micro_live_eligible,
        "exclusion_reasons": [] if micro_live_eligible else [f"entry_above_cap:{entry:.3f}>0.08"],
    }


def base_files(tmp_path: Path) -> tuple[Path, Path]:
    entry_quality_json = tmp_path / "entry_quality.json"
    exit_monitor_json = tmp_path / "exit.json"
    rows = [
        row("EFHK", "post_peak_upper_NO", 0.01, 86.0, micro_live_eligible=True),
        row("EDDM", "post_peak_upper_NO", 0.01, 71.0, micro_live_eligible=True),
        row("LEMD", "post_peak_upper_NO", 0.335, -0.5),
        row("RKSI", "pre_peak_stall_upper_NO", 0.18, -0.2),
    ]
    write_json(entry_quality_json, {"diagnostic_rows": rows})
    write_json(exit_monitor_json, {"summary": {"by_label": {"post_peak_upper_NO": 3}}})
    return entry_quality_json, exit_monitor_json


def test_trade_audit_filters_to_post_peak_and_identifies_strict_layer(tmp_path: Path) -> None:
    entry_quality_json, exit_monitor_json = base_files(tmp_path)

    payload = build_payload(entry_quality_json=entry_quality_json, exit_monitor_json=exit_monitor_json)

    assert payload["all_post_peak_summary"]["rows"] == 3
    assert payload["all_post_peak_summary"]["losses_or_flat"] == 1
    assert payload["strict_candidate_summary"]["rows"] == 2
    assert payload["strict_candidate_summary"]["losses_or_flat"] == 0
    assert payload["non_strict_summary"]["rows"] == 1
    assert payload["readiness_gap_closed_cases"] == 6
    assert payload["verdict"] == "manual_review_candidate_layer_stable_wait_more_evidence"


def test_trade_audit_lists_loss_rows_and_excludes_neighbor_label(tmp_path: Path) -> None:
    entry_quality_json, exit_monitor_json = base_files(tmp_path)

    payload = build_payload(entry_quality_json=entry_quality_json, exit_monitor_json=exit_monitor_json)

    assert len(payload["loss_flat_rows"]) == 1
    assert payload["loss_flat_rows"][0]["icao"] == "LEMD"
    assert {row["label"] for row in payload["trade_rows"]} == {"post_peak_upper_NO"}


def test_trade_audit_persists_json_md_csv(tmp_path: Path) -> None:
    entry_quality_json, exit_monitor_json = base_files(tmp_path)
    output_json = tmp_path / "audit.json"
    output_md = tmp_path / "audit.md"
    output_csv = tmp_path / "audit.csv"

    payload = run_thermal_core_post_peak_upper_no_trade_audit(
        entry_quality_json=entry_quality_json,
        exit_monitor_json=exit_monitor_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
    )

    assert payload["mode"] == "thermal_core_post_peak_upper_no_trade_audit"
    assert json.loads(output_json.read_text(encoding="utf-8"))["real_money_enabled"] is False
    assert "Strict Cities" in output_md.read_text(encoding="utf-8")
    assert "strict_candidate" in output_csv.read_text(encoding="utf-8")
