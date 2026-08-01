from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
sys.path.insert(0, str(WORK))

from core.market_source_passports import market_source_passport, physical_pass_source_check  # noqa: E402
import build_weatherbuck as weatherbuck  # noqa: E402


def row(station: str, observed_max_c: float, *, city: str) -> dict:
    return {
        "icao": station,
        "city": city,
        "captured_at_utc": "2026-07-25T10:00:00+00:00",
        "weather_facts": {"date_aligned": True, "observed_max_c": observed_max_c},
    }


def open_case(station: str, *, city: str) -> dict:
    return {
        "station": station,
        "city": city,
        "date": "2026-07-25",
        "opened_at_utc": "2026-07-25T09:00:00+00:00",
        "entry_total_cost_usd": 1.0,
        "legs": [{
            "token_id": "token",
            "shares": 5.0,
            "interval_low_c": 32.5,
            "interval_high_c": 33.5,
            "status": "OPEN",
        }],
    }


def test_hong_kong_market_uses_hko_exclusively() -> None:
    passport = market_source_passport("VHHH", city="Hong Kong")
    assert passport.settlement_station == "HKO"
    assert passport.physical_pass_station == "HKO"
    assert passport.nearby_aviation_references == ("VHHH",)
    assert passport.live_temperature_station == "HKO"
    assert passport.bucket_rule == "one_decimal_floor"


def test_vhhh_cannot_declare_hong_kong_bucket_physically_passed() -> None:
    check = physical_pass_source_check(row("VHHH", 34.0, city="Hong Kong"))
    assert check["physical_pass_allowed"] is False
    assert check["observation_source_role"] == "nearby_aviation_reference"


def test_explicit_vhhh_source_cannot_hide_behind_hko_market_row() -> None:
    source_row = row("HKO", 34.0, city="Hong Kong")
    source_row["weather_facts"]["observation_source_station"] = "VHHH"

    check = physical_pass_source_check(source_row)

    assert check["physical_pass_allowed"] is False
    assert check["observation_source_role"] == "nearby_aviation_reference"


def test_hko_can_declare_hong_kong_bucket_physically_passed() -> None:
    check = physical_pass_source_check(row("HKO", 34.0, city="Hong Kong"))
    assert check["physical_pass_allowed"] is True
    assert check["observation_source_role"] == "exclusive_physical_pass_source"


def test_guangzhou_uses_zggg_for_settlement_and_physical_pass() -> None:
    check = physical_pass_source_check(row("ZGGG", 36.0, city="Guangzhou"))
    assert check["settlement_station"] == "ZGGG"
    assert check["physical_pass_station"] == "ZGGG"
    assert check["physical_pass_allowed"] is True


def test_shenzhen_passport_refuses_neighboring_zggg() -> None:
    check = physical_pass_source_check(row("ZGGG", 36.0, city="Shenzhen"))
    assert check["settlement_station"] == "ZGSZ"
    assert check["physical_pass_station"] == "ZGSZ"
    assert check["physical_pass_allowed"] is False
    assert check["observation_source_role"] == "nearby_aviation_reference"


def test_neighbor_observation_cannot_exit_case_as_physically_passed(monkeypatch) -> None:
    case = open_case("HKO", city="Hong Kong")
    source_row = row("VHHH", 34.0, city="Hong Kong")
    source_row.update({"token_id": "token", "bids_top": [{"price": 0.2, "size": 10.0}]})
    monkeypatch.setattr(weatherbuck, "sell", lambda _levels, _shares: (True, 0.2, []))

    weatherbuck.update_case(case, [source_row])

    assert case["legs"][0]["status"] == "OPEN"
    assert case["latest_physical_pass_source_check"]["physical_pass_allowed"] is False
    assert "settlement_truth_c" not in case


def test_exclusive_observation_can_exit_but_does_not_create_final_max(monkeypatch) -> None:
    case = open_case("HKO", city="Hong Kong")
    source_row = row("HKO", 34.0, city="Hong Kong")
    source_row.update({"token_id": "token", "bids_top": [{"price": 0.2, "size": 10.0}]})
    monkeypatch.setattr(weatherbuck, "sell", lambda _levels, _shares: (True, 0.2, []))

    weatherbuck.update_case(case, [source_row])

    assert case["legs"][0]["status"] == "EXITED"
    assert case["legs"][0]["exit_reason"] == "PHYSICALLY_PASSED"
    assert "settlement_truth_c" not in case
    assert "settlement_status" not in case
