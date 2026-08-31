from __future__ import annotations

from copy import deepcopy
import json
import sys

import pytest

from core.operator_paper_portfolio_v1 import (
    EXPERIMENTAL_PRE_HIT_NEXT_YES,
    HOLD_TO_SETTLEMENT,
    PRE_HIT_NEXT_BUCKET_NO,
    REHEAT_REVERSAL_DISABLED_REASON,
    REHEAT_REVERSAL_YES,
    REVERSIBLE_TAKER,
    SAFETY,
    build_operator_paper_portfolio,
    evaluate_board_candidates,
)
import work.build_operator_paper_portfolio_v1 as writer


GENERATION = "g-operator-1"
DECISION_AT = "2026-08-09T09:02:00+00:00"
CAPTURED_AT = "2026-08-09T09:01:00+00:00"


def candidate(*, token: str = "yes-31", reason: str = "transition_exit_policy_not_causally_proven") -> dict:
    return {
        "token_id": token,
        "side": "YES",
        "bucket_label": "31",
        "weather_probability": 0.42,
        "quote": {
            "token_id": token,
            "capture_generation_id": GENERATION,
            "captured_at_utc": CAPTURED_AT,
            "fetch_status": "ok",
            "status": "two_sided",
            "best_ask": 0.20,
            "best_bid": 0.18,
            "ask_depth_usd": 100.0,
            "bid_depth_usd": 100.0,
            "spread": 0.02,
            "min_tick": 0.001,
            "book_hash": "b" * 64,
        },
        "economics": {
            "entry_status": "executable",
            "exit_status": "executable",
            "allocated_stake_usd": 1.0,
            "shares": 5.0,
            "entry_fee_usd": 0.04,
            "exit_fee_usd": 0.04,
            "expected_settlement_pnl_usd": 0.80,
            "immediate_exit_pnl_usd": -0.15,
            "spread": 0.02,
            "fill": {
                "fully_filled": True,
                "average_ask": 0.20,
                "cost_usd": 1.0,
                "shares": 5.0,
            },
            "immediate_exit": {
                "fully_filled": True,
                "average_bid": 0.18,
            },
        },
        "monetary_shadow_contract": {
            "status": "OBSERVATION_ONLY",
            "reasons": [reason],
        },
    }


def event(*, station: str = "WMKK", token: str = "yes-31") -> dict:
    return {
        "icao": station,
        "local_date": "2026-08-09",
        "event_slug": f"highest-temperature-{station.lower()}-august-9",
        "capture_generation_id": GENERATION,
        "decision_at_utc": DECISION_AT,
        "source_status": "complete",
        "all_observations_retained": True,
        "source_integrity": {
            "monetary_status": "PROVEN",
            "monetary_code": "SOURCE_ALIGNED",
            "all_observations_retained": True,
            "source_age_minutes": 4.0,
        },
        "timing_evidence": {
            "status": "causal_available",
            "phase": "AFTER_EXPECTED_WINDOW",
            "fifth_layer_verdict": "COOLING_STARTED",
        },
        "current_bucket_label": "30",
        "joint_probability_surface": {"status": "available"},
        "intraday_source_row_consistency": {"status": "PROVEN"},
        "strategy_observations": {
            "PRE_HIT_NEXT_YES": {
                "status": "OBSERVED",
                "candidate": candidate(token=token),
            },
        },
    }


def airport_board(
    *events: dict,
    strict_active: dict | None = None,
    strict_closed: dict | None = None,
) -> dict:
    return {
        "capture_generation_id": GENERATION,
        "events": list(events),
        "combined_portfolio": {
            "active_positions": strict_active or {},
            "closed_positions": strict_closed or {},
        },
    }


def atomic(*, station: str = "WMKK", token: str = "yes-31", bid: float = 0.25) -> dict:
    return {
        "capture_generation_id": GENERATION,
        "events": [{
            "icao": station,
            "local_date": "2026-08-09",
            "market_ladder": [{
                "token_id": token,
                "capture_generation_id": GENERATION,
                "captured_at_utc": CAPTURED_AT,
                "best_bid": bid,
                "bid_depth_usd": 100.0,
                "spread": 0.02,
                "bids_top": [{"price": bid, "size": 20.0}],
            }],
        }],
    }


def test_allowed_research_gap_opens_separate_experimental_position() -> None:
    board, state, actions = build_operator_paper_portfolio(
        airport_board(event()),
        atomic(),
        generated_at_utc="2026-08-09T09:03:00+00:00",
    )

    assert board["summary"]["strict_active_positions"] == 0
    assert board["summary"]["experimental_active_positions"] == 1
    assert len(actions) == 1
    position = next(iter(state["active_positions"].values()))
    assert position["latest_mark"]["status"] == "PROVEN"
    assert position["latest_mark"]["quick_exit"]["unrealized_pnl_usd"] > 0
    assert position["latest_mark"]["partial_25_percent"]["status"] == "PROVEN"
    assert position["latest_mark"]["stake_recovery"]["status"] == "PROVEN"
    assert position["execution_mode"] == REVERSIBLE_TAKER
    assert state["cash_usd"] == 98.96
    assert board["accounting"]["strict_and_experimental_pnl_are_non_additive"] is True


def test_subminimum_entry_is_normalized_and_opens_minimal_executable_position() -> None:
    source = event(station="EGLC", token="yes-22")
    row = source["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]
    row["quote"]["best_ask"] = 0.26
    row["quote"]["order_min_size"] = 5.0
    row["economics"].update({
        "allocated_stake_usd": 1.0,
        "shares": 1.0 / 0.26,
        "entry_fee_usd": 0.037,
        "expected_settlement_pnl_usd": 0.4,
    })
    row["economics"]["fill"].update({
        "average_ask": 0.26,
        "cost_usd": 1.0,
        "shares": 1.0 / 0.26,
    })

    board, state, actions = build_operator_paper_portfolio(
        airport_board(source),
        atomic(station="EGLC", token="yes-22"),
        generated_at_utc="2026-08-20T08:02:00+00:00",
    )

    assert len(state["active_positions"]) == 1
    assert len(actions) == 1
    position = next(iter(state["active_positions"].values()))
    assert position["shares"] == 5.0
    assert position["principal_usd"] == pytest.approx(1.30)
    assert position["entry_normalization"]["status"] == "NORMALIZED"
    assert board["levels"]["REJECTED"]["reason_counts"] == {}
    accepted_rows, rejected_rows = evaluate_board_candidates(
        airport_board(source),
    )
    assert rejected_rows == []
    accepted = accepted_rows[0]
    assert accepted["entry"]["shares"] == 5.0
    assert accepted["entry"]["order_min_size"] == 5.0
    assert accepted["entry"]["normalization"]["original_shares"] == pytest.approx(1.0 / 0.26)


def test_normalization_hard_cap_rejects_by_cap_not_minimum() -> None:
    source = event(station="EGLC", token="yes-22")
    row = source["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]
    row["quote"].update({"best_ask": 0.70, "order_min_size": 5.0})
    row["economics"].update({
        "allocated_stake_usd": 0.70,
        "shares": 1.0,
        "entry_fee_usd": 0.02,
        "expected_settlement_pnl_usd": 0.20,
        "maximum_total_cost_usd": 3.0,
    })
    row["economics"]["fill"].update({
        "average_ask": 0.70,
        "cost_usd": 0.70,
        "shares": 1.0,
    })

    accepted, rejected = evaluate_board_candidates(airport_board(source))

    assert accepted == []
    assert "entry_normalization_hard_total_cost_cap_exceeded" in rejected[0]["reasons"]
    assert "entry_minimum_shares_not_met" not in rejected[0]["reasons"]


def test_evidence_and_contract_failures_never_open_position() -> None:
    bad_source = event(station="EHAM", token="a")
    bad_source["source_integrity"]["monetary_status"] = "NO_EVIDENCE"
    disallowed = event(station="LLBG", token="c")
    disallowed["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]["monetary_shadow_contract"]["reasons"] = ["settlement_source_candidate_bucket_not_confirmed"]

    board, state, _ = build_operator_paper_portfolio(
        airport_board(bad_source, disallowed),
        atomic(),
        generated_at_utc="2026-08-09T09:03:00+00:00",
    )

    assert state["active_positions"] == {}
    reasons = board["levels"]["REJECTED"]["reason_counts"]
    assert reasons["source_integrity_not_proven"] == 1
    assert reasons["disallowed_contract_reason:settlement_source_candidate_bucket_not_confirmed"] == 1


def test_fresh_ask_only_candidate_opens_explicit_hold_to_settlement_mode() -> None:
    source = event(station="EPWA", token="b")
    row = source["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]
    row["quote"].update(status="ask_only", best_bid=None, bid_depth_usd=None, spread=None)
    row["economics"].update(
        exit_status="missing_bid",
        exit_fee_usd=None,
        spread=None,
        immediate_exit_pnl_usd=None,
    )
    row["economics"]["immediate_exit"] = {
        "fully_filled": False,
        "missing_bid": True,
        "average_bid": None,
    }
    row["monetary_shadow_contract"]["reasons"].append(
        "real_exit_not_executable"
    )

    board, state, _ = build_operator_paper_portfolio(
        airport_board(source),
        atomic(station="EPWA", token="b"),
        generated_at_utc="2026-08-09T09:03:00+00:00",
    )

    position = next(iter(state["active_positions"].values()))
    assert position["execution_mode"] == HOLD_TO_SETTLEMENT
    assert position["entry_best_bid"] is None
    assert position["latest_mark"]["status"] == "PROVEN"
    assert board["summary"]["experimental_hold_to_settlement_positions"] == 1


def test_hold_mode_does_not_subtract_entry_fee_twice() -> None:
    source = event(station="EPWA", token="b")
    row = source["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]
    row["quote"].update(
        status="ask_only", best_bid=None, bid_depth_usd=None, spread=None,
        min_tick=0.001,
    )
    row["economics"].update(
        exit_status="missing_bid",
        exit_fee_usd=None,
        spread=None,
        immediate_exit_pnl_usd=None,
        expected_settlement_pnl_usd=0.043,
    )
    row["economics"]["immediate_exit"] = {
        "fully_filled": False,
        "missing_bid": True,
        "average_bid": None,
    }
    row["monetary_shadow_contract"]["reasons"].append(
        "real_exit_not_executable"
    )

    accepted, rejected = evaluate_board_candidates(airport_board(source))

    assert rejected == []
    assert accepted[0]["execution_mode"] == HOLD_TO_SETTLEMENT
    assert accepted[0]["hold_required_cost_buffer_usd"] == pytest.approx(0.005)
    assert accepted[0]["hold_edge_after_cost_buffer_usd"] == pytest.approx(0.038)
    assert accepted[0]["cost_accounting"][
        "hold_buffer_excludes_entry_fee_already_counted"
    ] is True


def test_strict_active_position_suppresses_experimental_overlap() -> None:
    strict = {"WMKK|2026-08-09": {"strategy": "POST_PEAK_UPPER_NO"}}
    board, state, _ = build_operator_paper_portfolio(
        airport_board(event(), strict_active=strict),
        atomic(),
        generated_at_utc="2026-08-09T09:03:00+00:00",
    )

    assert board["summary"]["strict_active_positions"] == 1
    assert state["active_positions"] == {}
    assert board["levels"]["REJECTED"]["reason_counts"]["strict_position_already_exists_for_station_date"] == 1


def test_strict_closed_position_also_suppresses_same_station_day() -> None:
    strict_closed = {
        "old-position-id": {
            "settlement_station": "WMKK",
            "market_date": "2026-08-09",
        }
    }
    board, state, _ = build_operator_paper_portfolio(
        airport_board(event(), strict_closed=strict_closed),
        atomic(),
        generated_at_utc="2026-08-09T09:03:00+00:00",
    )

    assert state["active_positions"] == {}
    assert board["levels"]["REJECTED"]["reason_counts"]["strict_position_already_exists_for_station_date"] == 1


def test_strict_position_current_executable_mark_is_visible() -> None:
    strict = {
        "RCSS|2026-08-09": {
            "strategy": "POST_PEAK_UPPER_NO",
            "side": "NO",
            "bucket_label": "27",
            "entry_average_ask": 0.789,
            "latest_fresh_executable_exit_evidence": {
                "status": "PROVEN",
                "incumbent_exit": {
                    "scenario_status": "PROVEN",
                    "captured_at_utc": CAPTURED_AT,
                    "best_bid": 0.999,
                    "bid_depth_usd": 1000.0,
                    "quote_freshness": {"status": "fresh", "age_seconds": 60},
                    "quick_exit": {
                        "status": "executable",
                        "realized_pnl_usd": 0.2555,
                    },
                },
            },
        }
    }

    board, _, _ = build_operator_paper_portfolio(
        airport_board(strict_active=strict),
        atomic(),
        generated_at_utc="2026-08-09T09:03:00+00:00",
    )

    mark = board["levels"]["VERIFIED_PAPER"]["active_positions"][
        "RCSS|2026-08-09"
    ]["current_mark"]
    assert mark["status"] == "PROVEN"
    assert mark["best_bid"] == 0.999
    assert mark["quick_exit_pnl_usd"] == 0.2555


def test_duplicate_hypotheses_and_station_day_are_grouped() -> None:
    source = event()
    duplicate = deepcopy(source["strategy_observations"]["PRE_HIT_NEXT_YES"])
    source["strategy_observations"]["REHEAT_REVERSAL_YES"] = duplicate
    other = deepcopy(source["strategy_observations"]["PRE_HIT_NEXT_YES"])
    other["candidate"]["token_id"] = "yes-32"
    other["candidate"]["quote"]["token_id"] = "yes-32"
    other["candidate"]["bucket_label"] = "32"
    other["candidate"]["weather_probability"] = 0.20
    source["strategy_observations"]["OVERSHOOT_ROTATION"] = other

    board, state, _ = build_operator_paper_portfolio(
        airport_board(source),
        atomic(),
        generated_at_utc="2026-08-09T09:03:00+00:00",
    )

    assert len(state["active_positions"]) == 1
    position = next(iter(state["active_positions"].values()))
    assert set(position["strategy_hypotheses"]) == {"PRE_HIT_NEXT_YES"}
    reasons = board["levels"]["REJECTED"]["reason_counts"]
    assert reasons[REHEAT_REVERSAL_DISABLED_REASON] == 1
    assert reasons["one_experimental_position_per_station_date"] == 1


def test_reheat_reversal_cannot_open_but_fast_reached_receipt_stays_visible() -> None:
    source = event(station="WMKK", token="yes-33")
    source["weather"] = {
        "current_temp_c": 32.0,
        "operational_running_daily_max_c": 32.0,
        "running_daily_max_c": 31.0,
    }
    observation = source["strategy_observations"].pop("PRE_HIT_NEXT_YES")
    source["strategy_observations"][REHEAT_REVERSAL_YES] = observation
    observation["candidate"].update(
        strategy=REHEAT_REVERSAL_YES,
        bucket_label="33",
        token_id="yes-33",
    )
    observation["candidate"]["quote"]["token_id"] = "yes-33"

    board, state, actions = build_operator_paper_portfolio(
        airport_board(source), atomic(station="WMKK", token="yes-33"),
        generated_at_utc="2026-08-21T02:35:00+00:00",
    )

    assert state["active_positions"] == {}
    assert actions == []
    rejected = next(
        row for row in board["levels"]["REJECTED"]["examples"]
        if row["strategy"] == REHEAT_REVERSAL_YES
    )
    assert REHEAT_REVERSAL_DISABLED_REASON in rejected["reasons"]
    assert rejected["token_id"] == "yes-33"
    assert rejected["entry"]["book_hash"] == "b" * 64
    assert rejected["weather_context"] == {
        "current_temp_c": 32.0,
        "operational_running_daily_max_c": 32.0,
        "strict_running_daily_max_c": 31.0,
        "fast_source_decision_influence": False,
    }
    assert board["accounting"]["reheat_reversal_economic_entry_disabled"] is True


def test_existing_reheat_reversal_position_remains_closeout_only() -> None:
    _, previous, _ = build_operator_paper_portfolio(
        airport_board(event(station="WMKK", token="yes-31")),
        atomic(station="WMKK", token="yes-31"),
        generated_at_utc="2026-08-20T01:26:30+00:00",
    )
    position = next(iter(previous["active_positions"].values()))
    position["strategy"] = REHEAT_REVERSAL_YES
    position["strategy_hypotheses"] = [REHEAT_REVERSAL_YES]

    board, state, actions = build_operator_paper_portfolio(
        airport_board(), atomic(station="WMKK", token="yes-31"),
        previous_state=previous,
        generated_at_utc="2026-08-21T03:00:00+00:00",
    )

    assert len(state["active_positions"]) == 1
    retained = next(iter(state["active_positions"].values()))
    assert retained["strategy"] == REHEAT_REVERSAL_YES
    assert actions == []
    assert board["accounting"]["existing_early_positions_closeout_only"] is True


def test_stale_atomic_quote_is_visible_as_no_evidence_not_a_mark() -> None:
    board, state, _ = build_operator_paper_portfolio(
        airport_board(event()),
        atomic(),
        generated_at_utc="2026-08-09T10:03:00+00:00",
    )

    assert board["summary"]["experimental_active_positions"] == 1
    mark = next(iter(state["active_positions"].values()))["latest_mark"]
    assert mark["status"] == "NO_EVIDENCE"
    assert mark["reason"] == "matching_token_quote_stale"
    assert board["summary"]["experimental_marked_positions"] == 0


def test_negative_conservative_edge_stays_rejected_even_if_hold_edge_is_positive() -> None:
    source = event()
    economics = source["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]["economics"]
    economics["expected_settlement_pnl_usd"] = 0.001

    accepted, rejected = evaluate_board_candidates(airport_board(source))

    assert accepted == []
    assert "no_execution_mode_passed" in rejected[0]["reasons"]
    assert "hold_edge_after_costs_not_positive" in rejected[0]["reasons"]


def test_near_certain_999_price_is_rejected_when_profit_ceiling_cannot_cover_costs() -> None:
    source = event()
    row = source["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]
    row["weather_probability"] = 0.999999
    row["quote"].update(best_ask=0.999, best_bid=0.997, spread=0.002)
    row["economics"].update(
        allocated_stake_usd=1.0,
        shares=1.001001,
        entry_fee_usd=0.00005,
        exit_fee_usd=0.00015,
        expected_settlement_pnl_usd=0.00095,
        immediate_exit_pnl_usd=-0.002202,
        spread=0.002,
    )
    row["economics"]["fill"].update(
        average_ask=0.999,
        cost_usd=1.0,
        shares=1.001001,
    )
    row["economics"]["immediate_exit"].update(average_bid=0.997)

    accepted, rejected = evaluate_board_candidates(airport_board(source))

    assert accepted == []
    assert "maximum_profit_does_not_cover_hold_cost_buffer" in rejected[0]["reasons"]
    assert rejected[0]["maker_limit_shadow"]["fill_status"] == "NO_EVIDENCE"
    assert rejected[0]["maker_limit_shadow"]["paper_position_created"] is False


def test_maker_limit_shadow_is_visible_but_never_assumed_filled() -> None:
    source = event()
    row = source["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]
    row["quote"].update(best_ask=0.99, best_bid=0.98, spread=0.01)
    row["economics"].update(
        allocated_stake_usd=1.0,
        shares=1.0101010101,
        entry_fee_usd=0.0005,
        exit_fee_usd=0.001,
        expected_settlement_pnl_usd=-0.55,
        immediate_exit_pnl_usd=-0.012,
        spread=0.01,
    )
    row["economics"]["fill"].update(
        average_ask=0.99,
        cost_usd=1.0,
        shares=1.0101010101,
    )
    row["economics"]["immediate_exit"].update(average_bid=0.98)

    board, state, actions = build_operator_paper_portfolio(
        airport_board(source),
        atomic(),
        generated_at_utc="2026-08-09T09:03:00+00:00",
    )

    intent = board["levels"]["MAKER_LIMIT_SHADOW"]["current_intents"][0][
        "maker_limit_shadow"
    ]
    assert intent["status"] == "WATCHING"
    assert intent["fill_status"] == "NO_EVIDENCE"
    assert intent["paper_position_created"] is False
    assert intent["order_sent"] is False
    assert state["active_positions"] == {}
    assert actions == []


@pytest.mark.parametrize("corruption", ["stale", "wrong_token"])
def test_maker_shadow_requires_fresh_exact_token_quote(corruption: str) -> None:
    source = event()
    row = source["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]
    row["economics"]["expected_settlement_pnl_usd"] = -0.55
    if corruption == "stale":
        row["quote"]["captured_at_utc"] = "2026-08-09T08:00:00+00:00"
    else:
        row["quote"]["token_id"] = "wrong-token"

    board, state, actions = build_operator_paper_portfolio(
        airport_board(source), atomic(),
        generated_at_utc="2026-08-09T09:03:00+00:00",
    )

    assert board["levels"]["MAKER_LIMIT_SHADOW"]["current_intents"] == []
    assert state["active_positions"] == {}
    assert actions == []


def test_execution_costs_are_counted_once_not_as_four_overlapping_terms() -> None:
    accepted, rejected = evaluate_board_candidates(airport_board(event()))

    assert rejected == []
    row = accepted[0]
    assert row["execution_mode"] == REVERSIBLE_TAKER
    assert row["required_residual_costs_usd"] == pytest.approx(0.24)
    assert row["conservative_reversible_edge_usd"] == pytest.approx(0.56)
    assert row["cost_accounting"]["switching_cost_usd"] == pytest.approx(0.14)
    assert row["cost_accounting"]["mandatory_margin_usd"] == pytest.approx(0.10)


def test_missing_market_tick_fails_closed_instead_of_using_arbitrary_price_cutoff() -> None:
    source = event()
    del source["strategy_observations"]["PRE_HIT_NEXT_YES"]["candidate"]["quote"]["min_tick"]

    accepted, rejected = evaluate_board_candidates(airport_board(source))

    assert accepted == []
    assert "market_min_tick_missing" in rejected[0]["reasons"]


def test_current_no_is_rejected_even_when_research_economics_look_positive() -> None:
    source = event(station="RKPK", token="no-32")
    source["current_bucket_label"] = "32"
    observation = source["strategy_observations"]["PRE_HIT_NEXT_YES"]
    row = observation["candidate"]
    row.update(side="NO", role="current_no", bucket_label="32")
    row["monetary_shadow_contract"].update({
        "same_station_physical_bucket": {
            "candidate_bucket_physically_reached": True,
        },
        "settlement_source_candidate_confirmation": {
            "candidate_bucket_confirmed": True,
        },
    })

    accepted, rejected = evaluate_board_candidates(airport_board(source))

    assert accepted == []
    assert "current_no_timing_conditioning_not_calibrated" in rejected[0]["reasons"]
    assert "experimental_no_candidate_already_reached" in rejected[0]["reasons"]


def test_unreached_post_peak_upper_no_is_not_blocked_by_current_no_guard() -> None:
    source = event(station="RCSS", token="no-28")
    source["current_bucket_label"] = "27"
    observation = source["strategy_observations"]["PRE_HIT_NEXT_YES"]
    row = observation["candidate"]
    row.update(side="NO", role="higher_step_1_no", bucket_label="28")
    row["monetary_shadow_contract"].update({
        "same_station_physical_bucket": {
            "candidate_bucket_physically_reached": False,
        },
        "settlement_source_candidate_confirmation": {
            "candidate_bucket_confirmed": False,
        },
    })

    accepted, rejected = evaluate_board_candidates(airport_board(source))

    assert len(accepted) == 1
    assert rejected == []


def test_missed_pre_hit_yes_becomes_visible_only_in_experimental_portfolio() -> None:
    source = event(station="EHAM", token="yes-30")
    source["weather"] = {"current_temp_c": 29.0, "running_daily_max_c": 29.0}
    source["timing_evidence"].update(
        phase="AFTER_EXPECTED_WINDOW", fifth_layer_verdict="DAILY_REVIEW",
    )
    observation = source["strategy_observations"]["PRE_HIT_NEXT_YES"]
    observation.update(
        status="NO_EVIDENCE", reasons=["next_degree_trajectory_not_confirmed"],
    )
    observation["candidate"]["role"] = "higher_step_1_yes"
    observation["candidate"]["monetary_shadow_contract"]["reasons"] = [
        "heating_not_confirmed",
        "transition_exit_policy_not_causally_proven",
    ]

    accepted, rejected = evaluate_board_candidates(airport_board(source))

    assert all(
        row["strategy"] != EXPERIMENTAL_PRE_HIT_NEXT_YES
        for row in accepted
    )
    experimental = next(
        row for row in rejected
        if row["strategy"] == EXPERIMENTAL_PRE_HIT_NEXT_YES
    )
    assert experimental["contract_status"] == "OBSERVATION_ONLY"
    assert "early_forecast_value_economic_entry_disabled" in experimental["reasons"]
    assert all(row["strategy"] != "PRE_HIT_NEXT_YES" for row in accepted)
    assert any(row["strategy"] == "PRE_HIT_NEXT_YES" for row in rejected)


def test_pre_hit_next_bucket_no_is_visible_without_weakening_post_peak_formula() -> None:
    source = event(station="FACT", token="no-14")
    source["weather"] = {"current_temp_c": 13.0, "running_daily_max_c": 13.0}
    source["timing_evidence"].update(
        phase="EXPECTED_PEAK_WINDOW", fifth_layer_verdict="DAILY_REVIEW",
    )
    observation = source["strategy_observations"]["PRE_HIT_NEXT_YES"]
    source["strategy_observations"] = {
        "POST_PEAK_UPPER_NO": observation,
    }
    observation.update(
        status="NO_EVIDENCE", reasons=["post_peak_cooling_not_confirmed"],
    )
    row = observation["candidate"]
    row.update(
        strategy="POST_PEAK_UPPER_NO", side="NO", role="higher_step_1_no",
        bucket_label="14",
    )
    row["quote"]["token_id"] = "no-14"
    row["monetary_shadow_contract"].update({
        "reasons": ["post_peak_cooling_not_confirmed"],
        "same_station_physical_bucket": {
            "candidate_bucket_physically_reached": False,
        },
        "settlement_source_candidate_confirmation": {
            "candidate_bucket_confirmed": False,
        },
    })

    accepted, rejected = evaluate_board_candidates(airport_board(source))

    assert all(
        candidate["strategy"] != PRE_HIT_NEXT_BUCKET_NO
        for candidate in accepted
    )
    experimental = next(
        candidate for candidate in rejected
        if candidate["strategy"] == PRE_HIT_NEXT_BUCKET_NO
    )
    assert experimental["side"] == "NO"
    assert experimental["bucket_label"] == "14"
    assert "early_forecast_value_economic_entry_disabled" in experimental["reasons"]
    assert any(row["strategy"] == "POST_PEAK_UPPER_NO" for row in rejected)


def test_derived_early_no_cannot_open_but_remains_visible() -> None:
    source = event(station="RKSI", token="no-27")
    source["weather"] = {"current_temp_c": 26.0, "running_daily_max_c": 26.0}
    source["timing_evidence"].update(
        phase="EXPECTED_PEAK_WINDOW", fifth_layer_verdict="DAILY_REVIEW",
    )
    observation = source["strategy_observations"]["PRE_HIT_NEXT_YES"]
    source["strategy_observations"] = {"POST_PEAK_UPPER_NO": observation}
    observation.update(status="NO_EVIDENCE", reasons=["post_peak_cooling_not_confirmed"])
    candidate = observation["candidate"]
    candidate.update(
        strategy="POST_PEAK_UPPER_NO", side="NO", role="higher_step_1_no",
        bucket_label="27",
    )
    candidate["quote"]["token_id"] = "no-27"
    candidate["monetary_shadow_contract"].update({
        "reasons": ["post_peak_cooling_not_confirmed"],
        "same_station_physical_bucket": {
            "candidate_bucket_physically_reached": False,
        },
        "settlement_source_candidate_confirmation": {
            "candidate_bucket_confirmed": False,
        },
    })

    board, state, actions = build_operator_paper_portfolio(
        airport_board(source), atomic(station="RKSI", token="no-27"),
        generated_at_utc="2026-08-21T13:00:00+00:00",
    )

    assert state["active_positions"] == {}
    assert actions == []
    assert board["levels"]["REJECTED"]["reason_counts"][
        "early_forecast_value_economic_entry_disabled"
    ] == 1
    assert board["accounting"]["existing_early_positions_closeout_only"] is True


def test_literal_early_forecast_value_cannot_open_but_remains_visible() -> None:
    source = event(station="RKSI", token="yes-28")
    observation = source["strategy_observations"].pop("PRE_HIT_NEXT_YES")
    source["strategy_observations"]["EARLY_FORECAST_VALUE"] = observation
    observation["candidate"]["strategy"] = "EARLY_FORECAST_VALUE"
    observation["candidate"]["monetary_shadow_contract"]["reasons"] = [
        "forecast_only_requires_causal_forward_calibration",
    ]

    board, state, actions = build_operator_paper_portfolio(
        airport_board(source), atomic(station="RKSI", token="yes-28"),
        generated_at_utc="2026-08-22T01:00:00+00:00",
    )

    assert state["active_positions"] == {}
    assert actions == []
    rejected = board["levels"]["REJECTED"]
    assert rejected["reason_counts"][
        "early_forecast_value_economic_entry_disabled"
    ] == 1
    candidate = rejected["examples"][0]
    assert candidate["strategy"] == "EARLY_FORECAST_VALUE"
    assert candidate["contract_status"] == "OBSERVATION_ONLY"
    assert candidate["token_id"] == "yes-28"


def test_existing_early_position_is_preserved_for_closeout_only() -> None:
    _, previous, _ = build_operator_paper_portfolio(
        airport_board(event(station="RKSI", token="yes-27")),
        atomic(station="RKSI", token="yes-27"),
        generated_at_utc="2026-08-20T15:26:30+00:00",
    )
    position = next(iter(previous["active_positions"].values()))
    position["strategy"] = PRE_HIT_NEXT_BUCKET_NO
    position["strategy_hypotheses"] = [PRE_HIT_NEXT_BUCKET_NO]

    board, state, actions = build_operator_paper_portfolio(
        airport_board(), atomic(station="RKSI", token="yes-27"),
        previous_state=previous,
        generated_at_utc="2026-08-21T13:05:00+00:00",
    )

    assert len(state["active_positions"]) == 1
    retained = next(iter(state["active_positions"].values()))
    assert retained["strategy"] == PRE_HIT_NEXT_BUCKET_NO
    assert actions == []
    assert board["accounting"]["existing_early_positions_closeout_only"] is True


def test_existing_literal_early_forecast_position_is_preserved_for_closeout_only() -> None:
    _, previous, _ = build_operator_paper_portfolio(
        airport_board(event(station="RKSI", token="yes-28")),
        atomic(station="RKSI", token="yes-28"),
        generated_at_utc="2026-08-21T15:26:30+00:00",
    )
    position = next(iter(previous["active_positions"].values()))
    position["strategy"] = "EARLY_FORECAST_VALUE"
    position["strategy_hypotheses"] = ["EARLY_FORECAST_VALUE"]
    before_position = deepcopy(position)

    board, state, actions = build_operator_paper_portfolio(
        airport_board(), atomic(station="RKSI", token="yes-28"),
        previous_state=previous,
        generated_at_utc="2026-08-22T01:05:00+00:00",
    )

    assert len(state["active_positions"]) == 1
    retained = next(iter(state["active_positions"].values()))
    assert retained["position_id"] == before_position["position_id"]
    assert retained["strategy"] == "EARLY_FORECAST_VALUE"
    assert retained["principal_usd"] == before_position["principal_usd"]
    assert actions == []
    assert board["accounting"]["existing_early_positions_closeout_only"] is True


def test_generic_pre_hit_derivation_never_applies_to_hko() -> None:
    source = event(station="HKO", token="yes-35")
    source["weather"] = {"current_temp_c": 34.0, "running_daily_max_c": 34.0}
    source["timing_evidence"].update(
        phase="EXPECTED_PEAK_WINDOW", fifth_layer_verdict="DAILY_REVIEW",
    )
    observation = source["strategy_observations"]["PRE_HIT_NEXT_YES"]
    observation.update(status="NO_EVIDENCE", reasons=["heating_not_confirmed"])
    observation["candidate"]["monetary_shadow_contract"]["reasons"] = [
        "heating_not_confirmed"
    ]

    accepted, _ = evaluate_board_candidates(airport_board(source))

    assert all(
        row["strategy"] != EXPERIMENTAL_PRE_HIT_NEXT_YES for row in accepted
    )


def test_derived_next_bucket_no_rejects_bucket_already_physically_reached() -> None:
    source = event(station="FACT", token="no-14")
    source["weather"] = {"current_temp_c": 13.0, "running_daily_max_c": 13.0}
    source["timing_evidence"].update(
        phase="EXPECTED_PEAK_WINDOW", fifth_layer_verdict="DAILY_REVIEW",
    )
    observation = source["strategy_observations"]["PRE_HIT_NEXT_YES"]
    source["strategy_observations"] = {"POST_PEAK_UPPER_NO": observation}
    observation.update(status="NO_EVIDENCE", reasons=["post_peak_cooling_not_confirmed"])
    row = observation["candidate"]
    row.update(side="NO", role="higher_step_1_no", bucket_label="14")
    row["quote"]["token_id"] = "no-14"
    row["monetary_shadow_contract"].update({
        "reasons": ["post_peak_cooling_not_confirmed"],
        "same_station_physical_bucket": {
            "candidate_bucket_physically_reached": True,
        },
        "settlement_source_candidate_confirmation": {
            "candidate_bucket_confirmed": False,
        },
    })

    accepted, rejected = evaluate_board_candidates(airport_board(source))

    assert all(row["strategy"] != PRE_HIT_NEXT_BUCKET_NO for row in accepted)
    derived_rejection = next(
        row for row in rejected if row["strategy"] == PRE_HIT_NEXT_BUCKET_NO
    )
    assert "experimental_no_candidate_already_reached" in derived_rejection["reasons"]


@pytest.mark.parametrize(
    ("strategy", "phase", "verdict"),
    [
        (EXPERIMENTAL_PRE_HIT_NEXT_YES, "AFTER_EXPECTED_WINDOW", "COOLING_STARTED"),
        (EXPERIMENTAL_PRE_HIT_NEXT_YES, "BEFORE_EXPECTED_WINDOW", "DAILY_REVIEW"),
        (PRE_HIT_NEXT_BUCKET_NO, "AFTER_EXPECTED_WINDOW", "DAILY_REVIEW"),
    ],
)
def test_derived_pre_hit_lanes_fail_closed_outside_their_timing_contract(
    strategy: str, phase: str, verdict: str,
) -> None:
    token = "yes-31" if strategy == EXPERIMENTAL_PRE_HIT_NEXT_YES else "no-31"
    source = event(station="WMKK", token=token)
    source["weather"] = {"current_temp_c": 30.0, "running_daily_max_c": 30.0}
    source["timing_evidence"].update(phase=phase, fifth_layer_verdict=verdict)
    observation = source["strategy_observations"]["PRE_HIT_NEXT_YES"]
    source_strategy = (
        "PRE_HIT_NEXT_YES"
        if strategy == EXPERIMENTAL_PRE_HIT_NEXT_YES
        else "POST_PEAK_UPPER_NO"
    )
    source["strategy_observations"] = {source_strategy: observation}
    observation["status"] = "NO_EVIDENCE"
    row = observation["candidate"]
    if strategy == EXPERIMENTAL_PRE_HIT_NEXT_YES:
        row["monetary_shadow_contract"]["reasons"] = ["heating_not_confirmed"]
    else:
        row.update(side="NO", role="higher_step_1_no")
        row["quote"]["token_id"] = token
        row["monetary_shadow_contract"]["reasons"] = [
            "post_peak_cooling_not_confirmed"
        ]

    accepted, _ = evaluate_board_candidates(airport_board(source))

    assert all(row["strategy"] != strategy for row in accepted)


def test_mismatched_airport_and_atomic_generation_cannot_open_new_position() -> None:
    mismatch = atomic()
    mismatch["capture_generation_id"] = "other-generation"
    mismatch["events"][0]["market_ladder"][0]["capture_generation_id"] = "other-generation"

    board, state, _ = build_operator_paper_portfolio(
        airport_board(event()),
        mismatch,
        generated_at_utc="2026-08-09T09:03:00+00:00",
    )

    assert state["active_positions"] == {}
    assert board["input_contract"]["status"] == "NO_EVIDENCE"
    assert board["levels"]["REJECTED"]["reason_counts"]["operator_input_generation_mismatch"] == 1


def test_official_token_settlement_closes_once_and_updates_only_experimental_cash() -> None:
    _, opened, _ = build_operator_paper_portfolio(
        airport_board(event()),
        atomic(),
        generated_at_utc="2026-08-09T09:03:00+00:00",
    )
    settlement = {"yes-31": {"payout": 1.0, "settled_at_utc": "2026-08-10T01:00:00+00:00"}}
    board, closed, actions = build_operator_paper_portfolio(
        airport_board(),
        atomic(),
        previous_state=opened,
        token_settlements=settlement,
        generated_at_utc="2026-08-10T01:01:00+00:00",
    )

    assert closed["active_positions"] == {}
    assert len(closed["closed_positions"]) == 1
    assert closed["realized_pnl_usd"] == 3.96
    assert closed["cash_usd"] == 103.96
    assert actions[0]["action"] == "EXPERIMENTAL_POSITION_SETTLED"

    _, repeated, repeated_actions = build_operator_paper_portfolio(
        airport_board(),
        atomic(),
        previous_state=closed,
        token_settlements=settlement,
        generated_at_utc="2026-08-10T01:02:00+00:00",
    )
    assert repeated["realized_pnl_usd"] == 3.96
    assert repeated_actions == []
    assert board["safety"] == SAFETY


def test_cash_zero_is_not_silently_reset_to_initial_balance() -> None:
    previous = {
        "schema_version": "operator_paper_portfolio_state_v1",
        "initial_cash_usd": 100.0,
        "cash_usd": 0.0,
        "active_positions": {},
        "closed_positions": {},
        "terminal_exposure_keys": [],
        "realized_pnl_usd": -100.0,
    }
    board, state, _ = build_operator_paper_portfolio(
        airport_board(event()),
        atomic(),
        previous_state=previous,
        generated_at_utc="2026-08-09T09:03:00+00:00",
    )

    assert state["cash_usd"] == 0.0
    assert state["active_positions"] == {}
    assert board["levels"]["REJECTED"]["reason_counts"]["experimental_cash_insufficient"] == 1


def test_legacy_positions_without_execution_mode_are_quarantined_and_refunded() -> None:
    previous = {
        "schema_version": "operator_paper_portfolio_state_v1",
        "initial_cash_usd": 100.0,
        "cash_usd": 90.0,
        "active_positions": {
            "legacy": {
                "station": "EPWA",
                "market_date": "2026-08-09",
                "entry_total_cost_usd": 10.0,
                "execution_mode": None,
            },
        },
        "closed_positions": {},
        "terminal_exposure_keys": [],
        "realized_pnl_usd": 0.0,
    }

    board, state, actions = build_operator_paper_portfolio(
        airport_board(), atomic(), previous_state=previous,
        generated_at_utc="2026-08-09T09:03:00+00:00",
    )

    assert state["schema_version"] == "operator_paper_portfolio_state_v2"
    assert state["active_positions"] == {}
    assert state["cash_usd"] == 100.0
    assert len(state["quarantined_positions"]) == 1
    assert board["summary"]["experimental_active_positions"] == 0
    assert board["summary"]["quarantined_legacy_positions"] == 1
    assert actions == []


def test_markdown_renders_broken_health_without_unbound_trade_variables() -> None:
    board, _, _ = build_operator_paper_portfolio(
        airport_board(), atomic(),
        generated_at_utc="2026-08-09T09:03:00+00:00",
    )
    board["operator_health"] = {
        "overall_status": "BROKEN",
        "broken_checks": ["executor_runtime_health"],
        "no_evidence_checks": [],
    }
    board["official_closure_queue"] = []
    board["research_lanes"] = {}

    rendered = writer.render_markdown(board)

    assert "executor_runtime_health" in rendered
    assert "это не реальная сделка" in rendered


def test_safety_contract_has_no_live_telegram_order_or_risk_authority() -> None:
    assert SAFETY == {
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "orders_sent": False,
        "telegram_sent": False,
        "live_changed": False,
        "risk_changed": False,
    }


def test_writer_refuses_to_reset_existing_invalid_accounting_state(
    tmp_path, monkeypatch,
) -> None:
    airport_path = tmp_path / "airport.json"
    atomic_path = tmp_path / "atomic.json"
    state_path = tmp_path / "state.json"
    airport_path.write_text(json.dumps(airport_board(event())))
    atomic_path.write_text(json.dumps(atomic()))
    state_path.write_text('{"schema_version":"corrupt"}')
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "writer",
            "--airport", str(airport_path),
            "--atomic", str(atomic_path),
            "--settlement-cache", str(tmp_path / "pair_market_settlement_cache.json"),
            "--state", str(state_path),
            "--output-json", str(tmp_path / "latest.json"),
            "--output-md", str(tmp_path / "latest.md"),
            "--journal", str(tmp_path / "journal.jsonl"),
        ],
    )

    with pytest.raises(SystemExit, match="refusing to reset paper accounting"):
        writer.main()

    assert not (tmp_path / "latest.json").exists()


def test_research_inventory_labels_laboratories_as_non_positions(tmp_path) -> None:
    (tmp_path / "source_aligned_v12_forward_score").mkdir()
    (tmp_path / "source_aligned_v12_forward_score/latest.json").write_text(
        json.dumps({
            "generated_at_utc": DECISION_AT,
            "forward": {"summary": {
                "first_selection_cases": 10,
                "officially_scored": 4,
                "hold_pnl_after_entry_costs_usd": -2.0,
                "profit_proven": False,
            }},
        })
    )
    (tmp_path / "EDGE_LAB.json").write_text(json.dumps({
        "summary": {"unique_opportunities": 5000, "latest_executable_mark_usd": -30.0}
    }))
    (tmp_path / "station_jump_transition_lifecycle_v1").mkdir()
    (tmp_path / "station_jump_transition_lifecycle_v1/latest.json").write_text(
        json.dumps({
            "generated_at_utc": DECISION_AT,
            "summary": {
                "active_paper_positions": 2,
                "closed_paper_positions": 1,
                "causal_degree_hits": 1,
                "tp25_causal_exits": 1,
                "paper_exit_realized_pnl_usd": 0.25,
                "promotion_evidence_status": "NO_EVIDENCE",
            },
        })
    )

    inventory = writer.research_inventory(tmp_path)

    assert inventory["SOURCE_ALIGNED_V12"]["status"] == "PRESENT"
    assert inventory["SOURCE_ALIGNED_V12"]["classification"] == (
        "RESEARCH_NOT_CURRENT_OPERATOR_POSITION"
    )
    assert inventory["SOURCE_ALIGNED_V12"]["summary"]["profit_proven"] is False
    assert inventory["EDGE_LAB"]["summary"]["unique_opportunities"] == 5000
    assert inventory["STATION_JUMP_TRANSITION"]["summary"][
        "active_paper_positions"
    ] == 2
    assert inventory["STATION_JUMP_TRANSITION"]["classification"] == (
        "RESEARCH_NOT_CURRENT_OPERATOR_POSITION"
    )
    assert inventory["WEATHERBUCK_V2"]["status"] == "NO_EVIDENCE"


def test_large_research_artifact_is_not_loaded_into_operator_process(tmp_path) -> None:
    path = tmp_path / "EDGE_LAB.json"
    path.write_bytes(
        b"{" + b" " * writer.MAX_INLINE_RESEARCH_ARTIFACT_BYTES + b"BROKEN"
    )

    inventory = writer.research_inventory(tmp_path)

    edge = inventory["EDGE_LAB"]
    assert edge["status"] == "PRESENT_LARGE_ARTIFACT"
    assert edge["artifact_bytes"] > writer.MAX_INLINE_RESEARCH_ARTIFACT_BYTES
    assert edge["summary"]["detail"] == (
        "deferred_to_own_report_to_protect_operator_memory"
    )
