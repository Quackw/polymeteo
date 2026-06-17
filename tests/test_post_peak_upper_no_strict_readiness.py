from __future__ import annotations

import json
from pathlib import Path

from scripts.post_peak_upper_no_strict_readiness import build_payload, run_post_peak_upper_no_strict_readiness


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def exit_row(icao: str, *, label: str = "post_peak_upper_NO", pnl: float = 1.0) -> dict:
    return {
        "strategy": "upper_bucket_NO_lag_early",
        "icao": icao,
        "city": icao,
        "is_closed": True,
        "exit_status": "target_hit" if pnl > 0 else "stop_hit",
        "thermal_core_label": label,
        "paper_pnl_usd": pnl,
        "entry_price": 0.07,
        "timestamp_utc": "2026-05-25T10:00:00+00:00",
        "deadline_utc": "2026-05-25T12:00:00+00:00",
        "exit_timestamp_utc": "2026-05-25T10:30:00+00:00",
        "quote_found": True,
        "quote_sequence_count": 3,
        "quote_snapshot_age_min": 0.0,
    }


def actionable_row(icao: str = "KSEA", **kwargs) -> dict:
    row = {
        "early_executor_decision": "actionable_shadow",
        "icao": icao,
        "city": icao,
        "local_date": "2026-05-25",
        "thermal_core_label": "post_peak_upper_NO",
        "side": "NO",
        "bucket_c": 88,
        "candidate_side_price": 0.07,
        "actual_market_bucket": 84,
        "source_audit_status": "warning",
        "source_audit_grade": "B",
        "source_audit_issues": "preview_blocked",
        "thermal_core_actual_temp_age_min": 7,
        "model_spread_c": 0.9,
        "topology_status": "child_market_open",
        "token_bridge_status": "attached",
        "no_token_id": "no-token",
    }
    row.update(kwargs)
    return row


def base_files(tmp_path: Path) -> tuple[Path, Path, Path]:
    exit_json = tmp_path / "exit.json"
    executor_json = tmp_path / "executor.json"
    live_gap_json = tmp_path / "live_gap.json"
    rows = [exit_row(f"K{i:03d}") for i in range(8)] + [exit_row("RKSI", label="pre_peak_stall_upper_NO", pnl=-0.5)]
    write_json(exit_json, {"rows": rows})
    write_json(
        executor_json,
        {"rows": [actionable_row(), actionable_row("RKSI", thermal_core_label="pre_peak_stall_upper_NO")]},
    )
    write_json(live_gap_json, {"rows": []})
    return exit_json, executor_json, live_gap_json


def test_strict_readiness_filters_to_post_peak_label(tmp_path: Path) -> None:
    exit_json, executor_json, live_gap_json = base_files(tmp_path)

    payload = build_payload(
        exit_json=exit_json,
        executor_json=executor_json,
        live_gap_json=live_gap_json,
        generated_at_utc="2026-05-26T00:00:00+00:00",
    )

    assert payload["readiness_verdict"] == "blocked_from_manual_micro_live_review"
    assert payload["allowed_labels"] == ["post_peak_upper_NO"]
    assert payload["neighbor_labels_excluded"] == {"pre_peak_stall_upper_NO": 1}
    assert payload["summary"]["raw_post_peak"]["wins"] == 8
    assert payload["summary"]["cap_0_08_strict_fresh_post_peak"]["wins"] == 0
    assert payload["summary"]["issue_summary"] == {"post_peak_upper_no_entry_too_early_local": 8}
    assert payload["summary"]["allowed_rows"] == 1
    assert {row["label"] for row in payload["current_rows"]} == {"post_peak_upper_NO"}


def test_strict_readiness_waits_when_no_current_candidate(tmp_path: Path) -> None:
    exit_json, executor_json, live_gap_json = base_files(tmp_path)
    write_json(executor_json, {"rows": []})

    payload = build_payload(exit_json=exit_json, executor_json=executor_json, live_gap_json=live_gap_json)

    assert payload["readiness_verdict"] == "blocked_from_manual_micro_live_review"
    assert payload["current_signal_status"] == "waiting_for_clean_current_signal"
    assert payload["summary"]["allowed_rows"] == 0


def test_strict_readiness_persists_outputs(tmp_path: Path) -> None:
    exit_json, executor_json, live_gap_json = base_files(tmp_path)
    output_json = tmp_path / "readiness.json"
    output_md = tmp_path / "readiness.md"
    output_csv = tmp_path / "readiness.csv"

    payload = run_post_peak_upper_no_strict_readiness(
        exit_json=exit_json,
        executor_json=executor_json,
        live_gap_json=live_gap_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
    )

    assert payload["label"] == "post_peak_upper_NO"
    assert json.loads(output_json.read_text(encoding="utf-8"))["real_money_enabled"] is False
    assert "post_peak_upper_NO Strict Readiness" in output_md.read_text(encoding="utf-8")
    assert "corridor_gate" in output_csv.read_text(encoding="utf-8")
