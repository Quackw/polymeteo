from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_upper_no_combined_live_candidate_audit import (
    build_payload,
    run_thermal_core_upper_no_combined_live_candidate_audit,
)


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def row(icao: str, label: str, pnl: float = 1.0) -> dict:
    return {
        "icao": icao,
        "city": icao,
        "local_date": "2026-05-27",
        "label": label,
        "entry_price": 0.01,
        "exit_status": "target_hit" if pnl > 0 else "timeout",
        "paper_pnl_usd": pnl,
        "quote_snapshot_age_min": 0.0,
        "micro_live_eligible": True,
    }


def test_combined_layer_is_ready_at_eight_and_zero_losses(tmp_path: Path) -> None:
    entry_quality_json = tmp_path / "entry.json"
    shadow_json = tmp_path / "shadow.json"
    rows = [row(f"P{i}", "post_peak_upper_NO") for i in range(5)] + [
        row(f"S{i}", "pre_peak_stall_upper_NO") for i in range(3)
    ]
    write_json(entry_quality_json, {"diagnostic_rows": rows})
    write_json(shadow_json, {"cap_0_08_ecological_strict_fresh_summary": {"wins": 8, "losses_or_flat": 0}})

    payload = build_payload(entry_quality_json=entry_quality_json, shadow_integrity_json=shadow_json)

    assert payload["allowed_labels"] == ["post_peak_upper_NO", "pre_peak_stall_upper_NO"]
    assert payload["manual_micro_live_ready"] is True
    assert payload["verdict"] == "ready_for_manual_micro_live_review_not_auto_live"
    assert payload["combined_strict_summary"]["wins"] == 8
    assert payload["combined_strict_summary"]["losses_or_flat"] == 0


def test_combined_layer_blocks_on_loss_even_with_eight_rows(tmp_path: Path) -> None:
    entry_quality_json = tmp_path / "entry.json"
    shadow_json = tmp_path / "shadow.json"
    rows = [row(f"P{i}", "post_peak_upper_NO") for i in range(7)] + [row("BAD", "pre_peak_stall_upper_NO", pnl=0.0)]
    write_json(entry_quality_json, {"diagnostic_rows": rows})
    write_json(shadow_json, {})

    payload = build_payload(entry_quality_json=entry_quality_json, shadow_integrity_json=shadow_json)

    assert payload["manual_micro_live_ready"] is False
    assert payload["verdict"] == "collect_more_strict_evidence"
    assert payload["combined_strict_summary"]["losses_or_flat"] == 1


def test_combined_layer_persists_outputs(tmp_path: Path) -> None:
    entry_quality_json = tmp_path / "entry.json"
    shadow_json = tmp_path / "shadow.json"
    output_json = tmp_path / "audit.json"
    output_md = tmp_path / "audit.md"
    output_csv = tmp_path / "audit.csv"
    rows = [row(f"P{i}", "post_peak_upper_NO") for i in range(5)] + [
        row(f"S{i}", "pre_peak_stall_upper_NO") for i in range(3)
    ]
    write_json(entry_quality_json, {"diagnostic_rows": rows})
    write_json(shadow_json, {})

    payload = run_thermal_core_upper_no_combined_live_candidate_audit(
        entry_quality_json=entry_quality_json,
        shadow_integrity_json=shadow_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
    )

    assert payload["mode"] == "thermal_core_upper_no_combined_live_candidate_audit"
    assert json.loads(output_json.read_text(encoding="utf-8"))["real_money_enabled"] is False
    assert "Combined Upper NO Strict-Fresh" in output_md.read_text(encoding="utf-8")
    assert "pre_peak_stall_upper_NO" in output_csv.read_text(encoding="utf-8")
