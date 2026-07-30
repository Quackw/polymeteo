from work.audit_degree_transition_cohort import audit_cohort


def passport(adapter: str = "a", contract: str = "c"):
    return {
        "adapter_code_sha256": adapter * 64,
        "contract_code_sha256": contract * 64,
    }


def position(*, city="City", market_date="2026-07-30"):
    return {
        "city": city,
        "market_date": market_date,
        "entry_passport_status": "complete",
        "entry_passport": passport(),
        "comparison_tracks": {
            "current_yes": {},
            "current_no": {},
            "higher_step_1_yes": {},
            "higher_step_2_yes": {},
        },
    }


def report(*, entries=1, open_positions=1, closed=0):
    return {
        "entries": entries,
        "open": open_positions,
        "awaiting_official_settlement": 0,
        "closed": closed,
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "telegram_sent": False,
            "orders_sent": False,
            "live_flags_changed": False,
            "risk_limits_changed": False,
        },
    }


def test_clean_open_cohort_passes():
    state = {
        "active": {"one": position()},
        "awaiting_settlement": {},
        "closed": {},
    }

    audit = audit_cohort(state, report())

    assert audit["status"] == "PASS"
    assert audit["errors"] == []
    assert audit["positions"]["total"] == 1


def test_mixed_adapter_is_warning_but_mixed_contract_is_error():
    first = position(city="One")
    second = position(city="Two")
    second["entry_passport"] = passport(adapter="b", contract="d")
    state = {
        "active": {"one": first, "two": second},
        "awaiting_settlement": {},
        "closed": {},
    }

    audit = audit_cohort(
        state,
        report(entries=2, open_positions=2),
    )

    assert audit["status"] == "FAIL"
    assert (
        "multiple_exact_adapter_versions_unreviewed"
        in audit["warnings"]
    )
    assert "mixed_trading_contract_versions" in audit["errors"]


def test_known_reporting_only_adapter_change_keeps_same_mechanics():
    first = position(city="One")
    second = position(city="Two")
    first["entry_passport"]["adapter_code_sha256"] = (
        "59274f61d9df992be9e1be9ffc96020ad6c938808d446290b7caeb69747e42f2"
    )
    second["entry_passport"]["adapter_code_sha256"] = (
        "7b38847e198c325b091d7c8c9f3b9b58a02a6890cecaa2e1272ac4da026b46af"
    )
    state = {
        "active": {"one": first, "two": second},
        "awaiting_settlement": {},
        "closed": {},
    }

    audit_result = audit_cohort(
        state,
        report(entries=2, open_positions=2),
    )

    assert audit_result["status"] == "WARN"
    assert audit_result["warnings"] == [
        "multiple_exact_adapter_versions_reporting_only"
    ]
    assert (
        audit_result["details"]["adapter_version_classification"]
        == "same_trading_mechanics_reporting_only_change"
    )


def test_frozen_evidence_partition_makes_old_versions_historical():
    first = position(city="One")
    second = position(city="Two")
    second["entry_passport"] = passport(adapter="b")
    state = {
        "active": {"one": first, "two": second},
        "awaiting_settlement": {},
        "closed": {},
    }
    frozen_report = report(entries=2, open_positions=2)
    frozen_report["frozen_evidence_cohort"] = {
        "version_locked": True,
        "adapter_code_sha256": "b" * 64,
        "contract_code_sha256": "c" * 64,
    }

    audit_result = audit_cohort(state, frozen_report)

    assert audit_result["status"] == "WARN"
    assert audit_result["warnings"] == [
        "multiple_historical_adapter_versions_partitioned"
    ]
    assert (
        audit_result["details"]["adapter_version_classification"]
        == "frozen_evidence_version_locked"
    )


def test_duplicate_city_date_and_missing_role_fail():
    first = position()
    second = position()
    del second["comparison_tracks"]["higher_step_2_yes"]
    state = {
        "active": {"one": first, "two": second},
        "awaiting_settlement": {},
        "closed": {},
    }

    audit = audit_cohort(
        state,
        report(entries=2, open_positions=2),
    )

    assert audit["status"] == "FAIL"
    assert (
        "multiple_open_monetary_positions_per_city_date"
        in audit["errors"]
    )
    assert "missing_comparison_role" in audit["errors"]


def test_official_close_requires_policies_and_reports_pending_comparisons():
    closed = position()
    closed.update(
        {
            "official_result_confirmed": True,
            "local_day_finished": True,
            "pnl": {
                "fast_tp25": 0.1,
                "partial_25_75": 0.2,
                "hold": 0.3,
            },
            "comparison_results": {
                role: {"status": "officially_settled"}
                for role in (
                    "current_yes",
                    "current_no",
                    "higher_step_1_yes",
                )
            },
        }
    )
    state = {
        "active": {},
        "awaiting_settlement": {},
        "closed": {"one": closed},
    }

    audit = audit_cohort(
        state,
        report(entries=1, open_positions=0, closed=1),
    )

    assert audit["status"] == "WARN"
    assert audit["errors"] == []
    assert (
        "official_close_waiting_for_comparison_settlement"
        in audit["warnings"]
    )


def test_unsafe_flag_fails():
    state = {
        "active": {"one": position()},
        "awaiting_settlement": {},
        "closed": {},
    }
    unsafe_report = report()
    unsafe_report["safety"]["orders_sent"] = True

    audit = audit_cohort(state, unsafe_report)

    assert audit["status"] == "FAIL"
    assert "paper_safety_contract_broken" in audit["errors"]
