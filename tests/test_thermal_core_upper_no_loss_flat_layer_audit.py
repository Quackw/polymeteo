from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_upper_no_loss_flat_layer_audit import build_payload, run_thermal_core_upper_no_loss_flat_layer_audit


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


def base_files(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    entry_quality_json = tmp_path / "entry_quality.json"
    exit_monitor_json = tmp_path / "exit.json"
    live_readiness_json = tmp_path / "readiness.json"
    executor_json = tmp_path / "executor.json"
    loss_rows = [
        row("LEMD", "post_peak_upper_NO", 0.335, -0.5),
        row("EDDM", "post_peak_upper_NO", 0.330, -0.1),
        row("RKSI", "pre_peak_stall_upper_NO", 0.180, -0.2),
    ]
    stable_rows = [
        row("EFHK", "post_peak_upper_NO", 0.01, 86.0, micro_live_eligible=True),
        row("EDDM", "post_peak_upper_NO", 0.01, 71.0, micro_live_eligible=True),
    ]
    write_json(
        entry_quality_json,
        {
            "loss_rows": loss_rows,
            "diagnostic_rows": loss_rows + stable_rows,
        },
    )
    write_json(exit_monitor_json, {"summary": {"losses_or_flat": 3}, "rows": []})
    write_json(
        live_readiness_json,
        {"summary": {"losses": 6, "current_corridor_candidates": 9}},
    )
    write_json(
        executor_json,
        {
            "rows": [
                {
                    "early_executor_decision": "blocked",
                    "thermal_core_label": "post_peak_upper_NO",
                    "icao": "ZGSZ",
                    "city": "Shenzhen",
                    "candidate_no_price": 0.39,
                    "early_executor_blockers": ["candidate_no_above_early_cap:0.390>0.350"],
                }
            ]
        },
    )
    return entry_quality_json, exit_monitor_json, live_readiness_json, executor_json


def test_loss_flat_audit_reconciles_requested_nine_with_current_candidates(tmp_path: Path) -> None:
    entry_quality_json, exit_monitor_json, live_readiness_json, executor_json = base_files(tmp_path)

    payload = build_payload(
        entry_quality_json=entry_quality_json,
        exit_monitor_json=exit_monitor_json,
        live_readiness_json=live_readiness_json,
        executor_json=executor_json,
    )

    assert payload["operator_referenced_rows"] == 9
    assert payload["observed_counts"]["entry_quality_loss_rows"] == 3
    assert payload["observed_counts"]["live_readiness_losses"] == 6
    assert payload["observed_counts"]["live_readiness_current_corridor_candidates"] == 9
    assert "referenced 9 matches current corridor candidates" in payload["count_reconciliation"]


def test_loss_flat_audit_shows_strict_excludes_losses_and_keeps_stable_layer(tmp_path: Path) -> None:
    entry_quality_json, exit_monitor_json, live_readiness_json, executor_json = base_files(tmp_path)

    payload = build_payload(
        entry_quality_json=entry_quality_json,
        exit_monitor_json=exit_monitor_json,
        live_readiness_json=live_readiness_json,
        executor_json=executor_json,
    )

    assert payload["strict_exclusion_summary"]["strict_excluded"] == 3
    assert payload["strict_exclusion_summary"]["strict_survivors"] == 0
    stable = payload["stable_live_candidate_layer"]
    assert stable["name"] == "post_peak_upper_NO_cap0.08_fresh_strict"
    assert stable["summary"]["wins"] == 2
    assert stable["summary"]["losses_or_flat"] == 0
    assert stable["verdict"] == "stable_layer_identified_not_live_ready"


def test_loss_flat_audit_persists_outputs(tmp_path: Path) -> None:
    entry_quality_json, exit_monitor_json, live_readiness_json, executor_json = base_files(tmp_path)
    output_json = tmp_path / "audit.json"
    output_md = tmp_path / "audit.md"
    output_csv = tmp_path / "audit.csv"

    payload = run_thermal_core_upper_no_loss_flat_layer_audit(
        entry_quality_json=entry_quality_json,
        exit_monitor_json=exit_monitor_json,
        live_readiness_json=live_readiness_json,
        executor_json=executor_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
    )

    assert payload["mode"] == "thermal_core_upper_no_loss_flat_layer_audit"
    assert json.loads(output_json.read_text(encoding="utf-8"))["real_money_enabled"] is False
    assert "Stable Live-Candidate Layer" in output_md.read_text(encoding="utf-8")
    assert "strict_exclusion_reasons" in output_csv.read_text(encoding="utf-8")
