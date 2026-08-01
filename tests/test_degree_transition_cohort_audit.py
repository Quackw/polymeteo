from work.audit_degree_transition_cohort import audit_cohort


def passport(adapter: str = "a", contract: str = "c"):
    return {
        "adapter_code_sha256": adapter * 64,
        "contract_code_sha256": contract * 64,
        "weather_snapshot": {
            "source": "test",
            "source_snapshot_utc": "2026-07-30T15:59:00+00:00",
            "weather_snapshot_utc": "2026-07-30T15:59:00+00:00",
            "current_temp_c": 30.0,
            "observed_max_c": 31.0,
            "dewpoint_c": 20.0,
            "observation_age_minutes": 1.0,
            "market_temperature_unit": "C",
            "fresh": True,
            "date_aligned": True,
            "local_time": "12:00",
        },
        "model_snapshot": {
            "exact_bucket_probability": 0.4,
            "aifs": {"temperature_c": 31.0},
            "ifs": {"temperature_c": 31.0},
            "herbie": {"temperature_c": 31.0},
        },
        "book_snapshot": {
            "best_ask": 0.25,
            "ask_depth_usd": 100.0,
            "asks_top": [[0.25, 100.0]],
            "best_bid": 0.24,
            "bid_depth_usd": 100.0,
            "bids_top": [[0.24, 100.0]],
            "book_hash": "book",
            "book_timestamp": "2026-07-30T16:00:00+00:00",
            "captured_at_utc": "2026-07-30T16:00:00+00:00",
        },
    }


def position(*, city="City", market_date="2026-07-30"):
    entry_passport = passport()
    entry_passport["comparison_ladder_snapshot"] = {
        role: {
            "availability_status": "captured",
            "quote_age_seconds": 120.0,
            "captured_at_utc": "2026-07-30T16:00:00+00:00",
        }
        for role in (
            "current_yes",
            "current_no",
            "higher_step_1_yes",
            "higher_step_2_yes",
        )
    }
    return {
        "city": city,
        "market_date": market_date,
        "opened_at_utc": "2026-07-30T16:02:00+00:00",
        "quote_age_seconds": 120.0,
        "entry_passport_status": "complete",
        "entry_passport": entry_passport,
        "comparison_tracks": {
            role: {
                "availability_status": "captured",
                "entry_execution_status": "executable",
                "entry_rejection": None,
                "quote_age_seconds": 120.0,
                "entry_quote_captured_at_utc": (
                    "2026-07-30T16:00:00+00:00"
                ),
            }
            for role in (
                "current_yes",
                "current_no",
                "higher_step_1_yes",
                "higher_step_2_yes",
            )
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


def test_damaged_hko_passport_is_preserved_but_excluded_from_proof():
    hko = position(city="Hong Kong")
    hko["entry_passport"]["market_identity"] = {"station": "HKO"}
    hko["entry_passport"]["weather_snapshot"].update(
        {
            "source": "AviationWX",
            "observation_source_station": "VHHH",
        }
    )
    hko.update(
        {
            "official_result_confirmed": True,
            "local_day_finished": True,
            "pnl": {
                "fast_tp25": -1.0,
                "partial_25_75": -1.0,
                "hold": -1.0,
            },
        }
    )
    state = {"active": {}, "awaiting_settlement": {}, "closed": {"HKO|day": hko}}
    frozen_report = report(entries=1, open_positions=0, closed=1)
    frozen_report["frozen_evidence_cohort"] = {
        "version_locked": True,
        "started_at_utc": "2026-07-30T15:51:54+00:00",
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
    }

    audit_result = audit_cohort(state, frozen_report)

    assert audit_result["status"] == "WARN"
    assert "frozen_hko_source_contract_invalid" in audit_result["warnings"]
    contract = audit_result["details"]["frozen_hko_source_contract"]
    assert contract["invalid_hko_positions"] == ["HKO|day"]
    assert contract["raw_officially_settled_closed"] == 1
    assert contract["eligible_officially_settled_closed"] == 0
    assert contract["history_rewritten"] is False


def test_repaired_hko_passport_is_eligible_for_proof():
    hko = position(city="Hong Kong")
    hko["entry_passport"]["market_identity"] = {"station": "HKO"}
    hko["entry_passport"]["weather_snapshot"].update(
        {
            "source": "Hong Kong Observatory Regional Weather",
            "market_station": "HKO",
            "settlement_station": "HKO",
            "physical_pass_station": "HKO",
            "aviation_context_station": "VHHH",
            "bucket_rule": "one_decimal_floor",
            "observation_source_station": "HKO",
            "source_station": "HKO",
            "hko_running_daily_max_c": 28.9,
            "aviation_context": {
                "station": "VHHH",
                "decision_influence": False,
            },
        }
    )
    hko.update(
        {
            "official_result_confirmed": True,
            "local_day_finished": True,
            "pnl": {
                "fast_tp25": 1.0,
                "partial_25_75": 2.0,
                "hold": 3.0,
            },
        }
    )
    state = {"active": {}, "awaiting_settlement": {}, "closed": {"HKO|day": hko}}
    frozen_report = report(entries=1, open_positions=0, closed=1)
    frozen_report["frozen_evidence_cohort"] = {
        "version_locked": True,
        "started_at_utc": "2026-07-30T15:51:54+00:00",
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
    }

    audit_result = audit_cohort(state, frozen_report)

    contract = audit_result["details"]["frozen_hko_source_contract"]
    assert contract["invalid_hko_positions"] == []
    assert contract["eligible_officially_settled_closed"] == 1
    assert contract["eligible_pnl_after_costs"]["hold"] == 3.0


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


def test_frozen_evidence_audits_immutable_entry_quote_age():
    frozen = position(city="Frozen")
    frozen["opened_at_utc"] = "2026-07-30T16:00:00+00:00"
    frozen["entry_passport"]["comparison_ladder_snapshot"] = {
        role: {
            "availability_status": "captured",
            "quote_age_seconds": 120.0,
        }
        for role in (
            "current_yes",
            "current_no",
            "higher_step_1_yes",
            "higher_step_2_yes",
        )
    }
    state = {
        "active": {"frozen": frozen},
        "awaiting_settlement": {},
        "closed": {},
    }
    frozen_report = report()
    frozen_report["frozen_evidence_cohort"] = {
        "version_locked": True,
        "started_at_utc": "2026-07-30T15:51:54+00:00",
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
    }

    audit_result = audit_cohort(state, frozen_report)

    assert audit_result["status"] == "PASS"
    quote_age = audit_result["details"]["frozen_entry_quote_age"]
    assert quote_age["captured_quotes_checked"] == 5
    assert quote_age["selected_quotes_checked"] == 1
    assert quote_age["executable_comparison_quotes_checked"] == 4
    assert quote_age["maximum_seconds"] == 120.0
    assert quote_age["stale"] == {}


def test_mutable_latest_quote_age_does_not_rewrite_entry_evidence():
    frozen = position(city="Frozen")
    frozen["quote_age_seconds"] = 999.0
    for track in frozen["comparison_tracks"].values():
        track["quote_age_seconds"] = 999.0
    frozen["entry_passport"]["comparison_ladder_snapshot"] = {
        role: {
            "availability_status": "captured",
            "quote_age_seconds": 120.0,
        }
        for role in (
            "current_yes",
            "current_no",
            "higher_step_1_yes",
            "higher_step_2_yes",
        )
    }
    state = {
        "active": {"frozen": frozen},
        "awaiting_settlement": {},
        "closed": {},
    }
    frozen_report = report()
    frozen_report["frozen_evidence_cohort"] = {
        "version_locked": True,
        "started_at_utc": "2026-07-30T15:51:54+00:00",
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
    }

    audit_result = audit_cohort(state, frozen_report)

    assert audit_result["status"] == "PASS"
    quote_age = audit_result["details"]["frozen_entry_quote_age"]
    assert quote_age["maximum_seconds"] == 120.0
    assert quote_age["stale"] == {}


def test_frozen_evidence_reports_live_tp25_without_calling_it_pnl():
    frozen = position(city="Frozen")
    frozen["opened_at_utc"] = "2026-07-30T16:00:00+00:00"
    frozen["tp_price"] = 0.40
    frozen["tp_at_utc"] = "2026-07-30T17:00:00+00:00"
    frozen["entry_passport"]["comparison_ladder_snapshot"] = {
        role: {
            "availability_status": "captured",
            "quote_age_seconds": 120.0,
        }
        for role in (
            "current_yes",
            "current_no",
            "higher_step_1_yes",
            "higher_step_2_yes",
        )
    }
    for role, track in frozen["comparison_tracks"].items():
        track["entry_execution_status"] = (
            "unavailable" if role == "current_no" else "executable"
        )
    frozen["comparison_tracks"]["higher_step_1_yes"].update(
        {
            "tp_price": 0.50,
            "tp_at_utc": "2026-07-30T17:05:00+00:00",
        }
    )
    historical = position(city="Historical")
    historical["opened_at_utc"] = "2026-07-30T15:00:00+00:00"
    historical["tp_price"] = 0.90
    state = {
        "active": {"frozen": frozen, "historical": historical},
        "awaiting_settlement": {},
        "closed": {},
    }
    frozen_report = report(entries=2, open_positions=2)
    frozen_report["frozen_evidence_cohort"] = {
        "version_locked": True,
        "started_at_utc": "2026-07-30T15:51:54+00:00",
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
    }

    audit_result = audit_cohort(state, frozen_report)

    evidence = audit_result["details"]["frozen_open_exit_evidence"]
    assert evidence["status"] == "interim_open_evidence_not_realized_pnl"
    assert evidence["positions_considered"] == 1
    assert evidence["selected_position"]["tp25_depth_proven"] == 1
    assert (
        evidence["comparison_roles"]["higher_step_1_yes"][
            "tp25_depth_proven"
        ]
        == 1
    )
    assert (
        evidence["comparison_roles"]["current_no"]["unavailable_entries"]
        == 1
    )
    assert evidence["selected_position_hits"][0]["city"] == "Frozen"


def test_frozen_passport_coverage_is_visible_but_not_a_filter():
    frozen = position(city="Frozen")
    frozen["opened_at_utc"] = "2026-07-30T16:00:00+00:00"
    frozen["entry_passport"]["weather_snapshot"]["local_time"] = None
    frozen["entry_passport"]["weather_snapshot"]["day_state"] = None
    frozen["entry_passport"]["comparison_ladder_snapshot"] = {
        role: {
            "availability_status": "captured",
            "quote_age_seconds": 120.0,
        }
        for role in (
            "current_yes",
            "current_no",
            "higher_step_1_yes",
            "higher_step_2_yes",
        )
    }
    state = {
        "active": {"frozen": frozen},
        "awaiting_settlement": {},
        "closed": {},
    }
    frozen_report = report()
    frozen_report["frozen_evidence_cohort"] = {
        "version_locked": True,
        "started_at_utc": "2026-07-30T15:51:54+00:00",
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
    }

    audit_result = audit_cohort(state, frozen_report)

    coverage = audit_result["details"]["frozen_passport_coverage"]
    assert coverage["core_weather_complete"] == 1
    assert coverage["core_model_complete"] == 1
    assert coverage["core_book_complete"] == 1
    assert coverage["diagnostic_weather_field_coverage"]["local_time"] == {
        "present": 0,
        "total": 1,
    }
    assert coverage["capture_passport_epochs"] == {
        "pre_atomic_capture_passport": 1
    }
    assert coverage["capture_generation_coverage"] == {
        "present": 0,
        "total": 1,
        "distinct": 0,
    }
    assert "frozen_passport_core_evidence_incomplete" not in audit_result[
        "warnings"
    ]


def test_atomic_capture_identity_is_reported_without_changing_eligibility():
    frozen = position(city="Frozen")
    frozen["opened_at_utc"] = "2026-07-30T16:00:00+00:00"
    weather = frozen["entry_passport"]["weather_snapshot"]
    weather.update(
        {
            "capture_generation_id": "generation-a",
            "evidence_builder_sha256": "b" * 64,
            "source_status": "available",
            "observation_time_status": "available",
        }
    )
    frozen["entry_passport"]["comparison_ladder_snapshot"] = {
        role: {
            "availability_status": "captured",
            "quote_age_seconds": 120.0,
        }
        for role in (
            "current_yes",
            "current_no",
            "higher_step_1_yes",
            "higher_step_2_yes",
        )
    }
    state = {"active": {"frozen": frozen}, "awaiting_settlement": {}, "closed": {}}
    frozen_report = report()
    frozen_report["frozen_evidence_cohort"] = {
        "version_locked": True,
        "started_at_utc": "2026-07-30T15:51:54+00:00",
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
    }

    audit_result = audit_cohort(state, frozen_report)

    coverage = audit_result["details"]["frozen_passport_coverage"]
    assert coverage["capture_passport_epochs"] == {
        "post_atomic_capture_passport": 1
    }
    assert coverage["capture_generation_coverage"] == {
        "present": 1,
        "total": 1,
        "distinct": 1,
    }
    assert coverage["evidence_builder_coverage"]["sha256_counts"] == {
        "b" * 64: 1
    }
    assert audit_result["status"] == "PASS"


def test_post_repair_gate_counts_only_complete_atomic_passports():
    old = position(city="Old", market_date="2026-07-30")
    old["official_result_confirmed"] = True
    old["local_day_finished"] = True
    old["pnl"] = {
        policy: -1.0
        for policy in ("fast_tp25", "partial_25_75", "hold")
    }

    repaired = position(city="Repaired", market_date="2026-07-31")
    repaired_weather = repaired["entry_passport"]["weather_snapshot"]
    repaired_weather.update(
        {
            "capture_generation_id": "generation-a",
            "evidence_builder_sha256": "b" * 64,
            "capture_schema_version": "temperature_ladder_books_latest_v2",
            "capture_local_time": "2026-07-31T12:00:00+00:00",
            "local_time": "2026-07-31T12:00:00+00:00",
            "station_timezone": "UTC",
            "source_status": "available",
            "observation_time_status": "available",
        }
    )
    repaired["official_result_confirmed"] = True
    repaired["local_day_finished"] = True
    repaired["pnl"] = {
        policy: 0.5
        for policy in ("fast_tp25", "partial_25_75", "hold")
    }
    for role, track in repaired["comparison_tracks"].items():
        track.update(
            {
                "comparison_role": role,
                "entry_price": 0.25,
                "entry_fee_usd": 0.01,
                    "entry_ask_depth_usd": 100.0,
                    "entry_bid_depth_usd": 100.0,
                    "entry_quote_age_seconds": 120.0,
                "token_id": f"token-{role}",
                "side": "NO" if role == "current_no" else "YES",
                "bucket": 31.0,
                "unit": "C",
            }
        )
    comparison = repaired["entry_passport"]["comparison_ladder_snapshot"]
    comparison.update(
        {
            "schema_version": "degree_transition_comparison_ladder_v1",
            "market_unit": "C",
            "observed_max": 31.0,
        }
    )

    state = {
        "active": {},
        "awaiting_settlement": {},
        "closed": {"old": old, "repaired": repaired},
    }
    frozen_report = report(entries=2, open_positions=0, closed=2)
    frozen_report["frozen_evidence_cohort"] = {
        "version_locked": True,
        "started_at_utc": "2026-07-30T15:51:54+00:00",
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
    }

    audit_result = audit_cohort(state, frozen_report)

    gate = audit_result["details"]["post_repair_evidence_gate"]
    assert gate["positions_considered"] == 2
    assert gate["eligible_positions"] == 1
    assert gate["independent_closed"] == 1
    assert gate["independent_days"] == 1
    assert gate["pnl_after_costs"]["hold"] == 0.5
    assert gate["reporting_only"] is True
    assert gate["entry_eligibility_changed"] is False
    assert gate["observations_removed"] is False
    assert "old" in gate["ineligible_positions"]


def test_post_repair_gate_rejects_missing_comparison_role():
    repaired = position(city="Repaired", market_date="2026-07-31")
    weather = repaired["entry_passport"]["weather_snapshot"]
    weather.update(
        {
            "capture_generation_id": "generation-a",
            "evidence_builder_sha256": "b" * 64,
            "capture_schema_version": "temperature_ladder_books_v2",
            "capture_local_time": "2026-07-31T12:00:00+00:00",
            "local_time": "2026-07-31T12:00:00+00:00",
            "station_timezone": "UTC",
            "source_status": "available",
            "observation_time_status": "available",
        }
    )
    del repaired["comparison_tracks"]["higher_step_2_yes"]
    state = {
        "active": {"repaired": repaired},
        "awaiting_settlement": {},
        "closed": {},
    }
    frozen_report = report()
    frozen_report["frozen_evidence_cohort"] = {
        "version_locked": True,
        "started_at_utc": "2026-07-30T15:51:54+00:00",
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
    }

    gate = audit_cohort(state, frozen_report)["details"][
        "post_repair_evidence_gate"
    ]

    assert gate["eligible_positions"] == 0
    assert "comparison_track:higher_step_2_yes:missing" in (
        gate["ineligible_positions"]["repaired"]
    )


def test_post_repair_gate_preserves_explicit_unavailable_observation():
    repaired = position(city="Repaired", market_date="2026-07-31")
    weather = repaired["entry_passport"]["weather_snapshot"]
    weather.update(
        {
            "capture_generation_id": "generation-a",
            "evidence_builder_sha256": "b" * 64,
            "capture_schema_version": "temperature_ladder_books_v2",
            "capture_local_time": "2026-07-31T12:00:00+00:00",
            "local_time": "2026-07-31T12:00:00+00:00",
            "station_timezone": "UTC",
            "source_status": "available",
            "observation_time_status": "available",
        }
    )
    comparison = repaired["entry_passport"]["comparison_ladder_snapshot"]
    comparison.update(
        {
            "schema_version": "degree_transition_comparison_ladder_v1",
            "market_unit": "C",
            "observed_max": 31.0,
        }
    )
    for role, track in repaired["comparison_tracks"].items():
        track.update(
            {
                "comparison_role": role,
                "entry_execution_status": "unavailable",
                "entry_rejection": "missing_ask",
            }
        )

    state = {
        "active": {"repaired": repaired},
        "awaiting_settlement": {},
        "closed": {},
    }
    frozen_report = report()
    frozen_report["frozen_evidence_cohort"] = {
        "version_locked": True,
        "started_at_utc": "2026-07-30T15:51:54+00:00",
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
    }

    gate = audit_cohort(state, frozen_report)["details"][
        "post_repair_evidence_gate"
    ]

    assert gate["eligible_positions"] == 1
    assert gate["entry_eligibility_changed"] is False
    assert gate["observations_removed"] is False


def test_empty_bid_side_is_complete_frozen_book_evidence():
    frozen = position(city="Frozen")
    frozen["opened_at_utc"] = "2026-07-30T16:00:00+00:00"
    book = frozen["entry_passport"]["book_snapshot"]
    book["best_bid"] = None
    book["bid_depth_usd"] = 0
    book["bids_top"] = []
    frozen["entry_passport"]["comparison_ladder_snapshot"] = {
        role: {
            "availability_status": "captured",
            "quote_age_seconds": 120.0,
        }
        for role in (
            "current_yes",
            "current_no",
            "higher_step_1_yes",
            "higher_step_2_yes",
        )
    }
    state = {
        "active": {"frozen": frozen},
        "awaiting_settlement": {},
        "closed": {},
    }
    frozen_report = report()
    frozen_report["frozen_evidence_cohort"] = {
        "version_locked": True,
        "started_at_utc": "2026-07-30T15:51:54+00:00",
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
    }

    audit_result = audit_cohort(state, frozen_report)

    coverage = audit_result["details"]["frozen_passport_coverage"]
    assert coverage["core_book_complete"] == 1
    assert coverage["missing_core_book_by_passport"] == {}
    assert "frozen_passport_core_evidence_incomplete" not in audit_result[
        "warnings"
    ]


def test_missing_bid_field_is_incomplete_frozen_book_evidence():
    frozen = position(city="Frozen")
    frozen["opened_at_utc"] = "2026-07-30T16:00:00+00:00"
    del frozen["entry_passport"]["book_snapshot"]["best_bid"]
    frozen["entry_passport"]["comparison_ladder_snapshot"] = {
        role: {
            "availability_status": "captured",
            "quote_age_seconds": 120.0,
        }
        for role in (
            "current_yes",
            "current_no",
            "higher_step_1_yes",
            "higher_step_2_yes",
        )
    }
    state = {
        "active": {"frozen": frozen},
        "awaiting_settlement": {},
        "closed": {},
    }
    frozen_report = report()
    frozen_report["frozen_evidence_cohort"] = {
        "version_locked": True,
        "started_at_utc": "2026-07-30T15:51:54+00:00",
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
    }

    audit_result = audit_cohort(state, frozen_report)

    coverage = audit_result["details"]["frozen_passport_coverage"]
    assert coverage["core_book_complete"] == 0
    assert coverage["missing_core_book_by_passport"] == {
        "frozen": ["best_bid"]
    }
    assert "frozen_passport_core_evidence_incomplete" in audit_result[
        "warnings"
    ]


def test_stale_or_missing_frozen_entry_quote_fails_audit():
    frozen = position(city="Frozen")
    frozen["opened_at_utc"] = "2026-07-30T16:00:00+00:00"
    frozen["entry_quote_age_seconds"] = 301.0
    frozen["entry_passport"]["comparison_ladder_snapshot"] = {
        "current_yes": {"quote_age_seconds": 120.0},
        "current_no": {},
        "higher_step_1_yes": {"quote_age_seconds": 120.0},
        "higher_step_2_yes": {"quote_age_seconds": "not-a-number"},
    }
    state = {
        "active": {"frozen": frozen},
        "awaiting_settlement": {},
        "closed": {},
    }
    frozen_report = report()
    frozen_report["frozen_evidence_cohort"] = {
        "version_locked": True,
        "started_at_utc": "2026-07-30T15:51:54+00:00",
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
    }

    audit_result = audit_cohort(state, frozen_report)

    assert audit_result["status"] == "FAIL"
    assert "frozen_entry_quote_stale" in audit_result["errors"]
    assert "frozen_entry_quote_age_missing" in audit_result["errors"]
    quote_age = audit_result["details"]["frozen_entry_quote_age"]
    assert "frozen:current_no" in quote_age["missing"]
    assert "frozen:higher_step_2_yes" in quote_age["missing"]


def test_missing_frozen_comparison_timestamp_fails_audit():
    frozen = position(city="Frozen")
    del frozen["comparison_tracks"]["higher_step_2_yes"][
        "entry_quote_captured_at_utc"
    ]
    del frozen["entry_passport"]["comparison_ladder_snapshot"][
        "higher_step_2_yes"
    ]["captured_at_utc"]
    state = {
        "active": {"frozen": frozen},
        "awaiting_settlement": {},
        "closed": {},
    }
    frozen_report = report()
    frozen_report["frozen_evidence_cohort"] = {
        "version_locked": True,
        "started_at_utc": "2026-07-30T15:51:54+00:00",
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
    }

    audit_result = audit_cohort(state, frozen_report)

    assert audit_result["status"] == "FAIL"
    assert (
        "frozen_entry_quote_timestamp_missing_or_invalid"
        in audit_result["errors"]
    )
    quote_age = audit_result["details"]["frozen_entry_quote_age"]
    assert quote_age["missing_timestamps"] == [
        "frozen:higher_step_2_yes"
    ]


def test_unavailable_stale_comparison_is_reported_without_failing():
    frozen = position(city="Frozen")
    frozen["opened_at_utc"] = "2026-07-30T16:00:00+00:00"
    frozen["comparison_tracks"]["current_no"] = {
        "entry_execution_status": "unavailable",
        "entry_rejection": "stale_quote",
        "quote_age_seconds": 424.0,
    }
    state = {
        "active": {"frozen": frozen},
        "awaiting_settlement": {},
        "closed": {},
    }
    frozen_report = report()
    frozen_report["frozen_evidence_cohort"] = {
        "version_locked": True,
        "started_at_utc": "2026-07-30T15:51:54+00:00",
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
    }

    audit_result = audit_cohort(state, frozen_report)

    assert audit_result["status"] == "PASS"
    quote_age = audit_result["details"]["frozen_entry_quote_age"]
    assert quote_age["stale"] == {}
    assert quote_age["unavailable_comparisons"]["frozen"] == [
        {
            "role": "current_no",
            "entry_execution_status": "unavailable",
            "entry_rejection": "stale_quote",
            "quote_age_seconds": 424.0,
        }
    ]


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
