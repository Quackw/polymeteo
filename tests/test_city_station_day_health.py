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
    return {"stations": {station: {"sample_count": count, "p10_local": "14:11", "median_peak_local": "15:40", "p90_local": "18:39"}}}


def test_wu_source_reporting_rule_is_not_confused_with_market_interval_rule() -> None:
    row = health.event_health(
        event(), board_generation="g-1", profiles=profiles(), closeouts={}
    )
    expected = row["source_contract"]["expected"]
    assert expected["source_reporting_rule"] == "reported_whole_degree"
    assert expected["market_bucket_rule"] == "nearest_integer"
    assert row["source_contract"]["status"] == "PROVEN"
    assert row["status"] == "PROVEN"


def test_wrong_market_bucket_rule_is_broken() -> None:
    item = event()
    item["bucket_rule"] = "one_decimal_floor"
    row = health.event_health(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )
    assert row["status"] == "BROKEN"
    assert "market_bucket_rule:one_decimal_floor!=nearest_integer" in row["source_contract"]["contradictions"]


def test_current_day_wrong_weather_date_is_broken() -> None:
    item = event()
    item["weather"].update({"date_aligned": False, "source_status": "date_mismatch"})
    row = health.event_health(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )
    assert row["status"] == "BROKEN"
    assert "current_day_weather_date_mismatch" in row["source_contract"]["contradictions"]


def test_market_topology_boundary_is_evidence_not_silent_missing_book() -> None:
    item = event()
    item["ladder_roles"]["higher_step_2_yes"] = {
        "present": False,
        "status": "market_bucket_not_listed",
    }
    row = health.event_health(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )
    assert row["ladder"]["status"] == "PROVEN"
    assert row["ladder"]["explicit_market_boundary_roles"] == ["higher_step_2_yes"]


def test_missing_current_no_is_no_evidence() -> None:
    item = event()
    item["ladder_roles"]["current_no"] = {"present": False, "status": "source_missing"}
    row = health.event_health(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )
    assert row["ladder"]["status"] == "NO_EVIDENCE"
    assert row["status"] == "NO_EVIDENCE"


def test_generation_mismatch_is_broken() -> None:
    item = event()
    item["ladder_roles"]["higher_step_1_yes"]["capture_generation_id"] = "g-2"
    row = health.event_health(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )
    assert row["ladder"]["status"] == "BROKEN"
    assert row["status"] == "BROKEN"


def test_insufficient_peak_history_is_explicit_no_evidence() -> None:
    row = health.event_health(
        event(), board_generation="g-1", profiles=profiles(count=2), closeouts={}
    )
    assert row["peak_timing"]["status"] == "NO_EVIDENCE"
    assert row["status"] == "NO_EVIDENCE"


def test_fallback_probability_surface_is_explicit_no_evidence() -> None:
    item = event()
    item["model"] = {
        "calibration_method": "fallback",
        "calibration_sample_size": 0,
    }
    row = health.event_health(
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
    row = health.event_health(
        item, board_generation="g-1", profiles=profiles(), closeouts={}
    )
    assert row["probability_surface"]["status"] == "BROKEN"
    assert row["status"] == "BROKEN"


def test_hko_contract_keeps_hko_and_floor_rule() -> None:
    item = event("HKO")
    row = health.event_health(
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
    row = health.event_health(
        item, board_generation="g-1", profiles=profiles("XXXX"), closeouts={}
    )
    assert row["source_contract"]["status"] == "NO_EVIDENCE"
    assert "station_timezone" in row["source_contract"]["missing_evidence"]
