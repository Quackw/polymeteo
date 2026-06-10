from __future__ import annotations

import csv
import json
from pathlib import Path

from experiments.project_ankara_pilot_log import initialize_ankara_pilot_log, summarize_log, validate_log_row


def test_initialize_creates_empty_log_and_gate_files(tmp_path: Path) -> None:
    analysis = tmp_path / "reports/analysis"
    analysis.mkdir(parents=True)
    (analysis / "ankara_manual_pilot_decision.json").write_text(
        json.dumps(
            {
                "policy_state": "MANUAL_PILOT_ALLOWED",
                "automation_allowed": False,
                "max_daily_risk_units": 1.0,
                "max_market_risk_units": 0.5,
                "max_single_outcome_risk_units": 0.25,
            }
        ),
        encoding="utf-8",
    )

    summary = initialize_ankara_pilot_log(tmp_path)

    assert summary["logged_decisions"] == 0
    assert summary["promotion_gate_ready"] is False
    assert (analysis / "ankara_pilot_log.csv").exists()
    assert (analysis / "ankara_pilot_log_template.md").exists()
    assert (analysis / "ankara_pilot_promotion_gate.md").exists()


def test_summarize_requires_ten_clean_decisions() -> None:
    policy = {"policy_state": "MANUAL_PILOT_ALLOWED", "automation_allowed": False, "max_daily_risk_units": 1.0}
    rows = [
        {
            "decision": "PASS",
            "risk_pru": "0",
            "result_status": "pass_reviewed",
            "process_breach": "no",
            "settlement_surprise": "no",
        }
        for _ in range(10)
    ]

    summary = summarize_log(rows, policy)

    assert summary["clean_decisions"] == 10
    assert summary["promotion_gate_ready"] is True


def test_process_breach_blocks_promotion_gate() -> None:
    policy = {"policy_state": "MANUAL_PILOT_ALLOWED", "automation_allowed": False, "max_daily_risk_units": 1.0}
    rows = [
        {
            "decision": "PASS",
            "risk_pru": "0",
            "result_status": "pass_reviewed",
            "process_breach": "no",
            "settlement_surprise": "no",
        }
        for _ in range(9)
    ]
    rows.append(
        {
            "decision": "PASS",
            "risk_pru": "0",
            "result_status": "pass_reviewed",
            "process_breach": "yes",
            "settlement_surprise": "no",
        }
    )

    summary = summarize_log(rows, policy)

    assert summary["clean_decisions"] == 9
    assert summary["process_breaches"] == 1
    assert summary["promotion_gate_ready"] is False


def test_validate_entry_requires_edge_and_risk_limits() -> None:
    policy = {
        "max_market_risk_units": 0.5,
        "max_single_outcome_risk_units": 0.25,
    }
    row = {
        "decision": "YES",
        "risk_pru": "0.3",
        "edge_pp": "9",
        "spread_pp": "4",
        "thesis": "LTAC path supports bucket.",
        "invalidation": "Next observation breaks line.",
    }

    errors = validate_log_row(row, policy)

    assert "risk_pru exceeds max one-bucket/outcome PRU" in errors
    assert "entry decision requires edge_pp >= 10" in errors


def test_pass_must_have_zero_risk() -> None:
    errors = validate_log_row({"decision": "PASS", "risk_pru": "0.1"}, {})

    assert "PASS decision risk_pru must be 0" in errors


def test_log_csv_header_is_usable(tmp_path: Path) -> None:
    initialize_ankara_pilot_log(tmp_path)
    with (tmp_path / "reports/analysis/ankara_pilot_log.csv").open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert "decision_id" in (reader.fieldnames or [])
        assert "risk_pru" in (reader.fieldnames or [])
        assert "result_status" in (reader.fieldnames or [])
