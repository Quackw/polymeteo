from __future__ import annotations

from copy import deepcopy

from work import build_city_station_day_health as health


def event(station: str = "EHAM") -> dict:
    generation = "g-1"
    quote = {"present": True, "capture_generation_id": generation}
    return {
        "icao": station,
        "city": "Amsterdam" if station == "EHAM" else "Hong Kong",
        "local_date": "2026-08-05",
        "capture_local_date": "2026-08-05",
        "event_slug": "highest-temperature-test",
        "bucket_rule": "nearest_integer" if station != "HKO" else "one_decimal_floor",
        "all_observations_retained": True,
        "weather": {
            "market_station": station,
            "settlement_station": station,
            "source_status": "operational_fast_available_history_pending",
            "date_aligned": True,
            "source_observed_at_utc": "2026-08-05T11:58:00Z",
            "source_snapshot_utc": "2026-08-05T11:59:48Z",
            "observation_age_minutes": 2.0,
            "fetch_age_minutes": 0.2,
        },
        "model": {
            "calibration_method": "station_error_calibration_v1",
            "calibration_sample_size": 12,
        },
        "probability_surface": {
            "status": "available",
            "total_probability_mass": 1.0,
            "rows": [{"bucket_label": "31", "probability": 1.0}],
        },
        "ladder_roles": {role: deepcopy(quote) for role in health.ROLE_ORDER},
    }


def profiles(station: str = "EHAM", count: int = 4) -> dict:
    return {
        "profiles_are_official_clean": True,
        "generated_at_utc": "2026-08-01T00:00:00Z",
        "source_window": {"end_local_date": "2026-07-31"},
        "stations": {station: {"sample_count": count, "p10_local": "14:11", "median_peak_local": "15:40", "p90_local": "18:39"}},
    }


CAPTURED_AT = "2026-08-05T12:00:00Z"


def evaluate(
    item: dict,
    *,
    board_generation: str,
    profiles: dict,
    closeouts: dict,
    timing_state: dict | None = None,
):
    return health.event_health(
        item,
        board_generation=board_generation,
        profiles=profiles,
        closeouts=closeouts,
        timing_state=timing_state,
        captured_at_utc=CAPTURED_AT,
    )


def test_wu_source_reporting_rule_is_not_confused_with_market_interval_rule() -> None:
    row = evaluate(
        event(), board_generation="g-1", profiles=profiles(), closeouts={}
    )
    expected = row["source_contract"]["expected"]
    assert expected["source_reporting_rule"] == "reported_whole_degree"
    assert expected["market_bucket_rule"] == "nearest_integer"
    assert row["source_contract"]["status"] == "PROVEN"
    assert row["status"] == "PROVEN"


def test_source_health_preserves_operational_and_official_running_maxima() -> None:
    item = event()
    item["weather"].update({
        "source_status": "operational_fast_available_history_conflict",
        "operational_running_daily_max_c": 32.0,
        "official_history_running_daily_max_c": 31.0,
    })

    row = evaluate(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )
    actual = row["source_contract"]["actual"]

    assert actual["operational_running_daily_max_c"] == 32.0
    assert actual["official_history_running_daily_max_c"] == 31.0
    assert actual["running_max_delta_c"] == 1.0
    assert row["source_contract"]["source_conflicts"] == [
        "operational_vs_official_running_max_conflict"
    ]
    assert row["source_contract"]["status"] == "NO_EVIDENCE"
    assert row["source_contract"]["reason"] == (
        "station_day_source_conflict_observed"
    )
    assert row["status"] == "NO_EVIDENCE"


def test_wrong_market_bucket_rule_is_broken() -> None:
    item = event()
    item["bucket_rule"] = "one_decimal_floor"
    row = evaluate(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )
    assert row["status"] == "BROKEN"
    assert "market_bucket_rule:one_decimal_floor!=nearest_integer" in row["source_contract"]["contradictions"]


def test_current_day_wrong_weather_date_is_broken() -> None:
    item = event()
    item["weather"].update({"date_aligned": False, "source_status": "date_mismatch"})
    row = evaluate(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )
    assert row["status"] == "BROKEN"
    assert "current_day_weather_date_mismatch" in row["source_contract"]["contradictions"]


def test_current_day_requires_explicit_source_and_fetch_timestamps() -> None:
    item = event()
    item["weather"].pop("source_observed_at_utc")
    item["weather"].pop("source_snapshot_utc")

    row = evaluate(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )

    assert row["source_contract"]["status"] == "NO_EVIDENCE"
    assert "source_observed_at_utc" in row["source_contract"][
        "missing_evidence"
    ]
    assert "source_snapshot_utc" in row["source_contract"][
        "missing_evidence"
    ]


def test_future_source_timestamp_is_broken_not_silent_green() -> None:
    item = event()
    item["weather"]["source_observed_at_utc"] = "2026-08-05T12:06:00Z"

    row = evaluate(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )

    assert row["source_contract"]["status"] == "BROKEN"
    assert "source_observation_from_future" in row["source_contract"][
        "contradictions"
    ]


def test_source_day_behind_during_local_midnight_grace_is_no_evidence() -> None:
    item = event("VILK")
    item.update(
        {
            "city": "Lucknow",
            "event_slug": "highest-temperature-in-lucknow-on-august-7-2026",
            "local_date": "2026-08-07",
            "capture_local_date": "2026-08-07",
        }
    )
    item["weather"].update(
        {
            "date_aligned": False,
            "source_status": "date_mismatch",
            "observation_age_minutes": None,
        }
    )
    row = health.event_health(
        item,
        board_generation="g-1",
        profiles=profiles("VILK"),
        closeouts={},
        captured_at_utc="2026-08-06T18:31:00Z",
    )
    source = row["source_contract"]
    assert row["status"] == "NO_EVIDENCE"
    assert source["status"] == "NO_EVIDENCE"
    assert source["reason"] == "station_day_contract_incomplete"
    assert source["contradictions"] == []
    assert "source_day_rollover_pending" in source["missing_evidence"]
    assert source["actual"]["source_day_rollover_pending"] is True


def test_previous_local_day_observation_with_age_is_rollover_no_evidence() -> None:
    item = event("KATL")
    item.update(
        {
            "city": "Atlanta",
            "event_slug": "highest-temperature-in-atlanta-on-august-26-2026",
            "local_date": "2026-08-26",
            "capture_local_date": "2026-08-26",
        }
    )
    item["weather"].update(
        {
            "date_aligned": False,
            "source_status": "date_mismatch",
            "source_observed_at_utc": "2026-08-26T03:52:00Z",
            "source_snapshot_utc": "2026-08-26T03:56:00Z",
            "observation_age_minutes": 14.0,
        }
    )

    row = health.event_health(
        item,
        board_generation="g-1",
        profiles=profiles("KATL"),
        closeouts={},
        captured_at_utc="2026-08-26T04:06:00Z",
    )

    source = row["source_contract"]
    assert row["status"] == "NO_EVIDENCE"
    assert source["contradictions"] == []
    assert "source_day_rollover_pending" in source["missing_evidence"]
    assert source["actual"]["source_day_rollover_pending"] is True


def test_two_day_old_observation_at_midnight_remains_broken() -> None:
    item = event("KATL")
    item.update(
        {
            "city": "Atlanta",
            "event_slug": "highest-temperature-in-atlanta-on-august-26-2026",
            "local_date": "2026-08-26",
            "capture_local_date": "2026-08-26",
        }
    )
    item["weather"].update(
        {
            "date_aligned": False,
            "source_status": "date_mismatch",
            "source_observed_at_utc": "2026-08-25T03:52:00Z",
            "source_snapshot_utc": "2026-08-26T03:56:00Z",
            "observation_age_minutes": 1454.0,
        }
    )

    row = health.event_health(
        item,
        board_generation="g-1",
        profiles=profiles("KATL"),
        closeouts={},
        captured_at_utc="2026-08-26T04:06:00Z",
    )

    source = row["source_contract"]
    assert row["status"] == "BROKEN"
    assert "current_day_weather_date_mismatch" in source["contradictions"]


def test_new_source_day_without_first_observation_is_rollover_no_evidence() -> None:
    item = event("VILK")
    item.update(
        {
            "city": "Lucknow",
            "event_slug": "highest-temperature-in-lucknow-on-august-7-2026",
            "local_date": "2026-08-07",
            "capture_local_date": "2026-08-07",
        }
    )
    item["weather"].update(
        {
            "date_aligned": True,
            "source_status": "source_missing",
            "observation_age_minutes": None,
        }
    )
    row = health.event_health(
        item,
        board_generation="g-1",
        profiles=profiles("VILK"),
        closeouts={},
        captured_at_utc="2026-08-06T18:36:00Z",
    )
    source = row["source_contract"]
    assert row["status"] == "NO_EVIDENCE"
    assert source["contradictions"] == []
    assert "source_day_rollover_pending" in source["missing_evidence"]
    assert source["actual"]["source_day_rollover_pending"] is True


def test_market_topology_boundary_is_evidence_not_silent_missing_book() -> None:
    item = event()
    item["ladder_roles"]["higher_step_2_yes"] = {
        "present": False,
        "status": "market_bucket_not_listed",
    }
    row = evaluate(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )
    assert row["ladder"]["status"] == "PROVEN"
    assert row["ladder"]["explicit_market_boundary_roles"] == ["higher_step_2_yes"]


def test_missing_current_no_is_no_evidence() -> None:
    item = event()
    item["ladder_roles"]["current_no"] = {"present": False, "status": "source_missing"}
    row = evaluate(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )
    assert row["ladder"]["status"] == "NO_EVIDENCE"
    assert row["status"] == "NO_EVIDENCE"


def test_generation_mismatch_is_broken() -> None:
    item = event()
    item["ladder_roles"]["higher_step_1_yes"]["capture_generation_id"] = "g-2"
    row = evaluate(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )
    assert row["ladder"]["status"] == "BROKEN"
    assert row["status"] == "BROKEN"


def test_insufficient_peak_history_is_explicit_no_evidence() -> None:
    row = evaluate(
        event(), board_generation="g-1", profiles=profiles(count=2), closeouts={}
    )
    assert row["peak_timing"]["status"] == "NO_EVIDENCE"
    assert row["status"] == "NO_EVIDENCE"


def test_operational_regional_prior_is_visible_but_never_promoted_to_proof() -> None:
    timing_state = {
        "rows": [{
            "station": "EHAM",
            "local_date": "2026-08-05",
            "profile_basis": "regional_prior",
            "sample_count": 1,
            "confidence": "low",
            "expected_peak_local": {"p10": "13:00", "p50": "15:00", "p90": "17:00"},
            "minutes_to_peak": {"p10": 60, "p50": 180, "p90": 300},
            "phase": "BEFORE_EXPECTED_WINDOW",
            "watch_status": "NORMAL_MONITORING",
            "as_of_utc": CAPTURED_AT,
            "source_cutoff_utc": "2026-08-05T11:55:00Z",
        }]
    }
    row = evaluate(
        event(),
        board_generation="g-1",
        profiles=profiles(count=2),
        closeouts={},
        timing_state=timing_state,
    )

    assert row["peak_timing"]["status"] == "NO_EVIDENCE"
    assert row["operational_peak_advisory"]["status"] == "OBSERVED"
    assert row["operational_peak_advisory"]["reason"] == (
        "regional_prior_monitoring_only"
    )
    assert row["operational_peak_advisory"]["decision_influence"] is False
    assert row["status"] == "NO_EVIDENCE"


def test_operational_peak_advisory_missing_is_explicit() -> None:
    row = evaluate(
        event(), board_generation="g-1", profiles=profiles(), closeouts={}
    )
    assert row["operational_peak_advisory"] == {
        "status": "NO_EVIDENCE",
        "reason": "operational_peak_advisory_missing",
        "decision_influence": False,
    }


def test_build_summarizes_operational_peak_coverage_without_changing_proof() -> None:
    item = event()
    atomic = {
        "capture_generation_id": "g-1",
        "captured_at_utc": CAPTURED_AT,
        "snapshot_status": "complete",
        "events": [item],
    }
    timing_state = {
        "rows": [{
            "station": "EHAM",
            "local_date": "2026-08-05",
            "profile_basis": "regional_prior",
            "sample_count": 1,
            "confidence": "low",
        }]
    }

    report = health.build(
        atomic, profiles(count=2), {}, timing_state
    )

    assert report["schema_version"] == "city_station_day_health_v2"
    assert report["summary"]["current_day_no_evidence"] == 1
    assert report["summary"]["current_day_operational_peak_observed"] == 1
    assert report["summary"]["current_day_operational_peak_missing"] == 0


def official_peak_closeouts(station: str = "EHAM") -> dict:
    passports = {}
    for index, (day, peak) in enumerate((
        ("2026-08-01", "14:10"),
        ("2026-08-02", "15:00"),
        ("2026-08-03", "16:20"),
    )):
        passports[f"{station}|{day}"] = {
            "station": station,
            "market_date": day,
            "status": "PROVEN",
            "source_finalized": True,
            "date_aligned": True,
            "station_aligned": True,
            "settlement_source_identity_status": "PROVEN",
            "market_contract_frozen_at_utc": f"2026-08-0{index + 2}T23:00:00Z",
            "source_detail": {
                "wu_web_history_observation": {
                    "status": "PROVEN",
                    "first_daily_max_local_time": peak,
                }
            },
        }
    return {"passports": passports}


def test_three_official_forward_peak_days_can_prove_health_without_promotion() -> None:
    row = evaluate(
        event(),
        board_generation="g-1",
        profiles=profiles(count=2),
        closeouts=official_peak_closeouts(),
    )

    assert row["static_peak_profile"]["status"] == "NO_EVIDENCE"
    assert row["official_forward_peak_profile"]["status"] == "PROVEN"
    assert row["official_forward_peak_profile"]["sample_count"] == 3
    assert row["official_forward_peak_profile"]["p10_local"] == "14:20"
    assert row["official_forward_peak_profile"]["median_peak_local"] == "15:00"
    assert row["official_forward_peak_profile"]["p90_local"] == "16:04"
    assert row["official_forward_peak_profile"]["decision_influence"] is False
    assert row["peak_timing"]["reason"] == (
        "official_forward_peak_history_available_and_cutoff_safe"
    )
    assert row["status"] == "PROVEN"


def test_forward_peak_prepared_index_is_exactly_equivalent() -> None:
    closeouts = official_peak_closeouts()
    index = health.build_forward_peak_index(closeouts)
    for station, local_date, captured_at in (
        ("EHAM", "2026-08-05", "2026-08-05T12:00:00Z"),
        ("EHAM", "2026-08-03", "2026-08-03T12:00:00Z"),
        ("ZBAA", "2026-08-05", "2026-08-05T12:00:00Z"),
    ):
        direct = health.forward_peak_for_station(
            closeouts,
            station,
            local_date=local_date,
            captured_at_utc=captured_at,
        )
        indexed = health.forward_peak_for_station(
            closeouts,
            station,
            local_date=local_date,
            captured_at_utc=captured_at,
            prepared_index=index,
        )
        assert indexed == direct


def test_health_build_indexes_official_peak_history_once(monkeypatch) -> None:
    calls = []
    original = health.build_forward_peak_index

    def tracked(closeouts):
        calls.append(closeouts)
        return original(closeouts)

    monkeypatch.setattr(health, "build_forward_peak_index", tracked)
    closeouts = official_peak_closeouts()
    result = health.build(
        {
            "capture_generation_id": "g-1",
            "captured_at_utc": CAPTURED_AT,
            "events": [event(), event("HKO")],
        },
        profiles(),
        closeouts,
    )
    assert len(calls) == 1
    assert len(result["events"]) == 2


def test_station_specific_noaa_peak_times_can_prove_forward_profile() -> None:
    passports = {}
    for index, (day, peak) in enumerate((
        ("2026-08-01", "14:10"),
        ("2026-08-02", "15:00"),
        ("2026-08-03", "16:20"),
    )):
        passports[f"EHAM|{day}"] = {
            "station": "EHAM",
            "market_date": day,
            "source_kind": "noaa_wrh_timeseries",
            "status": "PROVEN",
            "source_finalized": True,
            "date_aligned": True,
            "station_aligned": True,
            "settlement_source_identity_status": "PROVEN",
            "market_contract_frozen_at_utc": f"2026-08-0{index + 2}T23:00:00Z",
            "source_detail": {
                "first_daily_max_local_time": peak,
                "peak_timing_status": "PROVEN",
                "peak_timing_source": "noaa_wrh_station_timeseries",
                "peak_timing_station": "EHAM",
            },
        }

    row = evaluate(
        event(),
        board_generation="g-1",
        profiles=profiles(count=2),
        closeouts={"passports": passports},
    )

    assert row["official_forward_peak_profile"]["status"] == "PROVEN"
    assert row["official_forward_peak_profile"]["profile_source_families"] == [
        "noaa_wrh_station_timeseries"
    ]
    assert row["status"] == "PROVEN"


def test_hko_forward_peak_requires_hko_timing_and_explicit_vhhh_exclusion() -> None:
    passports = {}
    for index, (day, peak) in enumerate((
        ("2026-08-01", "14:10"),
        ("2026-08-02", "15:00"),
        ("2026-08-03", "16:20"),
    )):
        passports[f"HKO|{day}"] = {
            "station": "HKO",
            "market_date": day,
            "source_kind": "hko_daily_extract",
            "status": "PROVEN",
            "source_finalized": True,
            "date_aligned": True,
            "station_aligned": True,
            "market_contract_frozen_at_utc": f"2026-08-0{index + 2}T23:00:00Z",
            "source_detail": {
                "first_daily_max_local_time": peak,
                "peak_timing_status": "PROVEN",
                "peak_timing_source": (
                    "hko_regional_weather_aligned_to_daily_extract_final"
                ),
                "peak_timing_station": "HKO",
                "nearby_aviation_reference_excluded": "VHHH",
            },
        }

    proven = health.forward_peak_for_station(
        {"passports": passports},
        "HKO",
        local_date="2026-08-05",
        captured_at_utc="2026-08-05T12:00:00Z",
    )
    assert proven["status"] == "PROVEN"

    passports["HKO|2026-08-03"]["source_detail"].pop(
        "nearby_aviation_reference_excluded"
    )
    missing = health.forward_peak_for_station(
        {"passports": passports},
        "HKO",
        local_date="2026-08-05",
        captured_at_utc="2026-08-05T12:00:00Z",
    )
    assert missing["status"] == "NO_EVIDENCE"
    assert missing["sample_count"] == 2


def test_forward_peak_after_capture_is_not_causal_evidence() -> None:
    closeouts = official_peak_closeouts()
    closeouts["passports"]["EHAM|2026-08-03"][
        "market_contract_frozen_at_utc"
    ] = "2026-08-05T13:00:00Z"

    row = evaluate(
        event(),
        board_generation="g-1",
        profiles=profiles(count=2),
        closeouts=closeouts,
    )

    assert row["official_forward_peak_profile"]["status"] == "NO_EVIDENCE"
    assert row["official_forward_peak_profile"]["sample_count"] == 2
    assert row["peak_timing"]["status"] == "NO_EVIDENCE"
    assert row["status"] == "NO_EVIDENCE"


def test_peak_profile_created_after_capture_is_not_false_green() -> None:
    profile = profiles()
    profile["generated_at_utc"] = "2026-08-05T13:00:00Z"

    row = evaluate(
        event(), board_generation="g-1", profiles=profile, closeouts={}
    )

    assert row["peak_timing"]["status"] == "NO_EVIDENCE"
    assert row["peak_timing"]["reason"] == "station_peak_profile_not_cutoff_safe"
    assert row["status"] == "NO_EVIDENCE"


def test_peak_profile_requires_explicit_clean_provenance() -> None:
    profile = profiles()
    profile["profiles_are_official_clean"] = False

    row = evaluate(
        event(), board_generation="g-1", profiles=profile, closeouts={}
    )

    assert row["peak_timing"]["status"] == "NO_EVIDENCE"
    assert row["peak_timing"]["reason"] == "station_peak_profile_not_declared_clean"


def test_fallback_probability_surface_is_explicit_no_evidence() -> None:
    item = event()
    item["model"] = {
        "calibration_method": "fallback",
        "calibration_sample_size": 0,
    }
    row = evaluate(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )
    assert row["probability_surface"]["status"] == "NO_EVIDENCE"
    assert row["probability_surface"]["reason"] == (
        "probability_surface_not_causally_calibrated"
    )
    assert row["status"] == "NO_EVIDENCE"


def test_malformed_probability_mass_is_broken() -> None:
    item = event()
    item["probability_surface"]["total_probability_mass"] = 1.2
    row = evaluate(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )
    assert row["probability_surface"]["status"] == "BROKEN"
    assert row["status"] == "BROKEN"


def test_elapsed_partial_market_surface_is_no_evidence_not_false_broken() -> None:
    item = event()
    item["source_status"] = "past_event_pending_closeout"
    item["probability_surface"].update({
        "status": "partial_market_topology",
        "total_probability_mass": 0.485,
    })

    row = evaluate(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )

    assert row["probability_surface"]["status"] == "NO_EVIDENCE"
    assert row["probability_surface"]["reason"] == (
        "probability_surface_partial_elapsed_or_future_market"
    )
    assert row["status"] == "NO_EVIDENCE"


def test_rounded_probability_mass_uses_same_tolerance_as_atomic_core() -> None:
    item = event()
    item["probability_surface"]["total_probability_mass"] = 0.99998929
    row = evaluate(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )
    assert row["probability_surface"]["status"] == "PROVEN"
    assert row["status"] == "PROVEN"


def test_hko_contract_keeps_hko_and_floor_rule() -> None:
    item = event("HKO")
    row = evaluate(
        item, board_generation="g-1", profiles=profiles("HKO"), closeouts={}
    )
    expected = row["source_contract"]["expected"]
    assert expected["settlement_station"] == "HKO"
    assert expected["nearby_aviation_references"] == ["VHHH"]
    assert expected["market_bucket_rule"] == "one_decimal_floor"
    assert row["source_contract"]["status"] == "PROVEN"


def test_unknown_station_timezone_is_no_evidence() -> None:
    item = event("XXXX")
    item["city"] = "Unknown"
    row = evaluate(
        item, board_generation="g-1", profiles=profiles("XXXX"), closeouts={}
    )
    assert row["source_contract"]["status"] == "NO_EVIDENCE"
    assert "station_timezone" in row["source_contract"]["missing_evidence"]
