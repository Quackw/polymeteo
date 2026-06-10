from __future__ import annotations

from pathlib import Path

from experiments.project_ankara_manual_pilot_policy import build_ankara_manual_pilot_policy, decide_policy_state, risk_rules


def test_policy_allows_manual_pilot_only_when_evidence_clean() -> None:
    decision = decide_policy_state(
        {
            "settlement_status": "CONFIRMED",
            "station_status": "CONFIRMED_SOURCE_LTAC",
            "matches": 94,
            "comparable_rows": 94,
            "mismatches": 0,
            "repair_casebook_rows": 0,
        }
    )

    assert decision["policy_state"] == "MANUAL_PILOT_ALLOWED"
    assert decision["automation_allowed"] is False
    assert decision["max_daily_risk_units"] == 1.0
    assert decision["max_market_risk_units"] == 0.5
    assert decision["max_single_outcome_risk_units"] == 0.25


def test_policy_blocks_when_casebook_not_clean() -> None:
    decision = decide_policy_state(
        {
            "settlement_status": "CONFIRMED",
            "station_status": "CONFIRMED_SOURCE_LTAC",
            "matches": 94,
            "comparable_rows": 94,
            "mismatches": 0,
            "repair_casebook_rows": 1,
        }
    )

    assert decision["policy_state"] == "OBSERVE_ONLY"
    assert decision["max_daily_risk_units"] == 0.0


def test_risk_rules_have_hard_minimum_edge_and_no_automation() -> None:
    rows = risk_rules()
    by_rule = {row["rule_id"]: row for row in rows}

    assert by_rule["ANK-PILOT-001"]["rule"] == "manual_only"
    assert by_rule["ANK-PILOT-005"]["threshold"] == ">= 10 percentage points after fees/slippage"
    assert by_rule["ANK-PILOT-012"]["rule"] == "no_scale_without_log"


def test_policy_writer_uses_report_evidence(tmp_path: Path) -> None:
    analysis = tmp_path / "reports/analysis"
    analysis.mkdir(parents=True)
    (analysis / "ankara_settlement_contract.md").write_text(
        "# Ankara Settlement Contract\n\n"
        "- Status: `CONFIRMED`.\n"
        "- Settlement station evidence: `CONFIRMED_SOURCE_LTAC`.\n"
        "- Closed events found: `94`.\n"
        "- Comparable LTAC rows: `94`.\n"
        "- Bucket matches: `94`.\n"
        "- Bucket mismatches: `0`.\n"
        "- Match rate: `1.0`.\n",
        encoding="utf-8",
    )
    (analysis / "ankara_recent_ltac_archive_repair.md").write_text(
        "# Repair\n\n"
        "- Added local dates: `11`.\n"
        "Casebook rows after repair: `0`.\n",
        encoding="utf-8",
    )

    decision = build_ankara_manual_pilot_policy(tmp_path)

    assert decision["policy_state"] == "MANUAL_PILOT_ALLOWED"
    assert (analysis / "ankara_manual_pilot_sizing_policy.md").exists()
    assert (analysis / "ankara_manual_pilot_risk_rules.csv").exists()
    assert (analysis / "ankara_manual_pilot_go_no_go_checklist.md").exists()
    assert (analysis / "ankara_manual_pilot_decision.json").exists()
