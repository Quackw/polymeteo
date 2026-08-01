from work.build_degree_transition_reconciliation import (
    build_reconciliation,
)


def cohort(*, official_closed=0, gate_met=False):
    return {
        "entries": 30,
        "open": 30 - official_closed,
        "awaiting_official_settlement": 0,
        "closed": official_closed,
        "officially_settled_closed": official_closed,
        "provisional_replacement_closed": 0,
        "pnl_after_costs": {
            "fast_tp25": 1.0,
            "partial_25_75": 2.0,
            "hold": 3.0,
        },
        "pnl_without_largest_winner": {
            "fast_tp25": 0.2,
            "partial_25_75": 0.4,
            "hold": 0.6,
        },
        "comparison_portfolios": {"roles": {}},
        "entry_passports": {"positions_complete": 30},
        "cohort_code_versions": {"single_version": True},
        "evidence_gate": {
            "independent_closed": official_closed,
            "required_independent_closed": 20,
            "independent_days": 1 if official_closed else 0,
            "required_independent_days": 3,
            "met": gate_met,
        },
        "decision": (
            "keep" if gate_met else "insufficient_new_closed_cases"
        ),
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "orders_sent": False,
            "telegram_sent": False,
        },
    }


def audit(status="PASS", warnings=None):
    return {
        "status": status,
        "errors": [] if status != "FAIL" else ["broken"],
        "warnings": warnings or [],
        "positions": {"total": 30},
        "details": {
            "adapter_version_classification": "single_exact_version"
        },
    }


def census():
    return {
        "census_event_count": 999,
        "execution_status_counts": {
            "executable": 477,
            "rejected": 522,
        },
        "all_signals_closed_scored": 0,
        "all_signals_unscored_or_open": 999,
        "financial_claims_ready": False,
        "financial_claims_blockers": ["full_order_book_walk_not_verified"],
        "normalized_one_usd_pnl": 999999,
    }


def test_open_observations_never_become_financial_claim():
    report = build_reconciliation(cohort(), audit(), census())

    assert report["status"] == "WAITING_FOR_FIRST_OFFICIAL_CLOSE"
    assert report["financial_claims_allowed"] is False
    assert report["selected_positions"]["pnl_after_costs"]["hold"] == 0
    assert report["observation_census"]["event_count"] == 999
    assert report["observation_census"]["pnl_is_authoritative"] is False
    assert "normalized_one_usd_pnl" not in report["observation_census"]


def test_official_cohort_pnl_is_preserved_and_census_is_not_added():
    report = build_reconciliation(
        cohort(official_closed=2),
        audit("WARN"),
        census(),
    )

    assert report["status"] == "COLLECTING_MORE_OFFICIAL_CLOSES"
    assert report["financial_claims_allowed"] is True
    assert report["selected_positions"]["pnl_after_costs"]["hold"] == 3.0
    assert (
        report["selected_positions"]["pnl_without_largest_winner"]["hold"]
        == 0.6
    )


def test_integrity_failure_blocks_even_official_pnl():
    report = build_reconciliation(
        cohort(official_closed=20, gate_met=True),
        audit("FAIL"),
        census(),
    )

    assert report["status"] == "INTEGRITY_FAILED"
    assert report["financial_claims_allowed"] is False
    assert report["selected_positions"]["pnl_after_costs"]["hold"] == 0


def test_gate_met_is_explicit():
    report = build_reconciliation(
        cohort(official_closed=20, gate_met=True),
        audit(),
        census(),
    )

    assert report["status"] == "EVIDENCE_GATE_MET"
    assert report["financial_claims_allowed"] is True


def test_unreviewed_adapter_mix_blocks_financial_claim_not_collection():
    report = build_reconciliation(
        cohort(official_closed=2),
        audit(
            "WARN",
            ["multiple_exact_adapter_versions_unreviewed"],
        ),
        census(),
    )

    assert report["status"] == "VERSION_REVIEW_REQUIRED"
    assert report["financial_claims_allowed"] is False
    assert report["selected_positions"]["entries"] == 30
    assert report["selected_positions"]["pnl_after_costs"]["hold"] == 0


def test_frozen_version_partition_allows_only_selected_cohort():
    frozen = cohort(official_closed=2)
    frozen["frozen_evidence_cohort"] = {
        "version_locked": True,
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
        "entries": 5,
        "open": 3,
        "awaiting_official_settlement": 0,
        "closed": 2,
        "officially_settled_closed": 2,
        "provisional_replacement_closed": 0,
        "excluded_historical_positions": 25,
    }
    report = build_reconciliation(
        frozen,
        audit(
            "WARN",
            ["multiple_historical_adapter_versions_partitioned"],
        ),
        census(),
    )

    assert report["status"] == "COLLECTING_MORE_OFFICIAL_CLOSES"
    assert report["financial_claims_allowed"] is True
    assert report["selected_positions"]["entries"] == 5
    assert report["selected_positions"]["open"] == 3
    assert report["selected_positions"]["closed"] == 2
    assert report["selected_positions"]["pnl_after_costs"]["hold"] == 3.0
    assert report["selected_positions"]["entry_passports"] == {
        "scope": "frozen_evidence_cohort",
        "positions_by_status": {"complete": 5},
        "positions_complete": 5,
        "positions_total": 5,
    }


def test_reconciliation_surfaces_interim_exit_evidence():
    cohort_audit = audit()
    cohort_audit["details"]["frozen_open_exit_evidence"] = {
        "status": "interim_open_evidence_not_realized_pnl",
        "positions_considered": 16,
        "selected_position": {"tp25_depth_proven": 2},
    }

    report = build_reconciliation(cohort(), cohort_audit, census())

    evidence = report["selected_positions"]["open_exit_evidence"]
    assert evidence["positions_considered"] == 16
    assert evidence["selected_position"]["tp25_depth_proven"] == 2


def test_reconciliation_surfaces_passport_coverage():
    cohort_audit = audit()
    cohort_audit["details"]["frozen_passport_coverage"] = {
        "passports_checked": 16,
        "core_weather_complete": 16,
        "core_model_complete": 16,
        "core_book_complete": 16,
    }

    report = build_reconciliation(cohort(), cohort_audit, census())

    coverage = report["selected_positions"]["passport_coverage"]
    assert coverage["passports_checked"] == 16
    assert coverage["core_weather_complete"] == 16


def test_post_repair_gate_controls_completion_without_changing_legacy_gate():
    cohort_report = cohort(official_closed=20, gate_met=True)
    cohort_audit = audit()
    cohort_audit["details"]["post_repair_evidence_gate"] = {
        "independent_closed": 2,
        "required_independent_closed": 20,
        "independent_days": 1,
        "required_independent_days": 3,
        "met": False,
        "reporting_only": True,
    }

    reconciled = build_reconciliation(cohort_report, cohort_audit, census())

    assert reconciled["status"] == "COLLECTING_MORE_OFFICIAL_CLOSES"
    selected = reconciled["selected_positions"]
    assert selected["evidence_gate"]["met"] is True
    assert selected["post_repair_evidence_gate"]["met"] is False


def test_reconciliation_excludes_damaged_hko_from_twenty_case_gate():
    cohort_report = cohort(official_closed=20, gate_met=True)
    cohort_audit = audit("WARN", ["frozen_hko_source_contract_invalid"])
    cohort_audit["details"]["frozen_hko_source_contract"] = {
        "applicable": True,
        "eligible_officially_settled_closed": 19,
        "eligible_independent_closed": 19,
        "eligible_independent_days": 3,
        "invalid_officially_closed_hko_positions": ["HKO|2026-08-01"],
        "eligible_pnl_after_costs": {
            "fast_tp25": 0.5,
            "partial_25_75": 1.0,
            "hold": 1.5,
        },
        "eligible_pnl_without_largest_winner": {
            "fast_tp25": 0.1,
            "partial_25_75": 0.2,
            "hold": 0.3,
        },
        "history_rewritten": False,
    }

    reconciled = build_reconciliation(cohort_report, cohort_audit, census())

    assert reconciled["status"] == "COLLECTING_MORE_OFFICIAL_CLOSES"
    selected = reconciled["selected_positions"]
    assert selected["raw_officially_settled_closed"] == 20
    assert selected["officially_settled_closed"] == 19
    assert selected["evidence_gate"]["met"] is False
    assert selected["pnl_after_costs"]["hold"] == 1.5
