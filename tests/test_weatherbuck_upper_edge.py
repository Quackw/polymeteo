from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path


WORK = Path(__file__).resolve().parents[1] / "work"
sys.path.insert(0, str(WORK))

import build_weatherbuck_upper_edge as upper_edge  # noqa: E402


def leg(rank: int, center: float, token: str, *, price: float = 0.2) -> dict:
    return {
        "rank": rank,
        "bucket": str(int(center)),
        "token_id": token,
        "interval_low_c": center - 0.5,
        "interval_high_c": center + 0.5,
        "entry_avg_ask": price,
        "entry_taker_fee_usd": 0.04,
        "shares": 1.0 / price,
        "status": "OPEN",
    }


def source_case(opened_at: str, *, third_center: float = 31.0, settled: bool = False) -> dict:
    case = {
        "schema_version": "weatherbuck_market_first_case_v1",
        "city": "Test City",
        "station": "TEST",
        "date": "2026-07-27",
        "opened_at_utc": opened_at,
        "market_corridor": ["29", "30", "31"],
        "legs": [
            leg(1, 30.0, "leader", price=0.4),
            leg(2, 29.0, "second", price=0.3),
            leg(3, third_center, "third", price=0.2),
        ],
    }
    if settled:
        case.update(
            {
                "settlement_status": "SETTLED",
                "settled_at_utc": "2026-07-28T00:00:00+00:00",
                "settlement_token_prices": {"leader": 0.0, "second": 0.0, "third": 1.0},
            }
        )
    return case


def test_selects_only_third_rank_when_it_is_hotter() -> None:
    case = source_case("2026-07-27T10:05:00+00:00")

    selected, reason = upper_edge.classify_case(case)

    assert reason == "selected_hotter_rank_3"
    assert selected is not None
    assert selected["token_id"] == "third"


def test_does_not_hide_a_cooler_third_rank_observation() -> None:
    case = source_case("2026-07-27T10:05:00+00:00", third_center=28.0)

    selected, reason = upper_edge.classify_case(case)

    assert selected is None
    assert reason == "rank_3_not_hotter_than_rank_1"


def test_first_run_is_strictly_prospective() -> None:
    now = datetime(2026, 7, 27, 10, tzinfo=timezone.utc)
    old = source_case("2026-07-27T09:55:00+00:00")
    source = {"cases": {"old": old}}

    state, opened, observations = upper_edge.build(source, {}, now=now)

    assert not state["cases"]
    assert not opened
    assert observations["before_prospective_start"] == 1

    source["cases"]["new"] = source_case("2026-07-27T10:05:00+00:00")
    state, opened, _ = upper_edge.build(
        source,
        state,
        now=datetime(2026, 7, 27, 10, 10, tzinfo=timezone.utc),
    )
    assert list(state["cases"]) == ["new"]
    assert len(opened) == 1


def test_official_settlement_uses_hold_policy_after_costs() -> None:
    now = datetime(2026, 7, 27, 10, tzinfo=timezone.utc)
    prior = {
        "schema_version": upper_edge.SCHEMA_VERSION,
        "research_started_at_utc": "2026-07-27T10:00:00+00:00",
        "cases": {},
    }
    source = {"cases": {"new": source_case("2026-07-27T10:05:00+00:00", settled=True)}}

    state, _, _ = upper_edge.build(source, prior, now=now)
    case = state["cases"]["new"]

    assert case["status"] == "SETTLED"
    assert case["hold_settlement_pnl_usd"] == 3.96


def test_historical_reference_is_separate_from_prospective_summary() -> None:
    settled = source_case("2026-07-26T10:05:00+00:00", settled=True)
    source = {"cases": {"historical": settled}}
    now = datetime(2026, 7, 27, 10, tzinfo=timezone.utc)

    state, opened, observations = upper_edge.build(source, {}, now=now)
    payload = upper_edge.report(state, source, opened, observations)

    assert payload["summary"]["prospective_cases"] == 0
    historical = payload["historical_reference"]["groups"]["hotter_rank_3_all"]
    assert historical["cases"] == 1
    assert historical["pnl_after_costs_usd"] == 3.96
