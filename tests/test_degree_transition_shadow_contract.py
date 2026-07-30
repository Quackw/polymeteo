from __future__ import annotations

import pytest

from core.degree_transition_shadow_contract import (
    Candidate,
    Position,
    Quote,
    evaluate_replacement,
    evaluate_transition_pair,
    effective_peak_state,
    exit_policy_pair_pnl,
    exit_policy_pnl,
    classify_buy_quote_update,
    select_candidate,
    taker_fee,
)


def quote(bid=0.20, ask=0.22, bid_depth=10.0, ask_depth=10.0):
    return Quote(bid, ask, bid_depth, ask_depth, 10.0)


def candidate(
    city,
    bucket,
    *,
    side="YES",
    unit="C",
    observed=None,
    confirmed=False,
    probability=0.5,
    score=0.5,
    bid=0.20,
    ask=0.22,
    low=None,
    high=None,
):
    return Candidate(
        city=city,
        market_date="2026-07-22",
        bucket=bucket,
        unit=unit,
        side=side,
        quote=quote(bid, ask),
        expected_probability=probability,
        observed_max=observed,
        physically_confirmed=confirmed,
        bucket_low=low if low is not None else bucket - 0.5,
        bucket_high=high if high is not None else bucket + 0.5,
        score=score,
    )


def test_chengdu_confirmed_39_beats_speculative_40():
    decision = select_candidate([
        candidate("Chengdu", 39, observed=39, confirmed=True, probability=0.6),
        candidate("Chengdu", 40, observed=39, probability=0.95, score=0.95),
    ])
    assert decision.candidate.bucket == 39


def test_taipei_confirmed_yes_beats_no_for_same_bucket():
    decision = select_candidate([
        candidate("Taipei", 34, observed=34, confirmed=True, probability=0.6),
        candidate(
            "Taipei", 34, side="NO", observed=34, confirmed=True,
            probability=0.6, score=0.9, ask=0.30,
        ),
    ])
    assert decision.candidate.side == "YES"


def test_no_probability_and_edge_are_explicitly_inverted_from_yes_probability():
    item = candidate(
        "Amsterdam", 24, side="NO", probability=0.16,
        score=0.84, ask=0.61,
    )
    assert item.probability_yes == pytest.approx(0.16)
    assert item.selected_side_probability == pytest.approx(0.84)
    assert item.market_edge == pytest.approx(0.23)


def test_kuala_lumpur_cheap_executable_candidate_enters():
    decision = select_candidate([
        candidate(
            "Kuala Lumpur", 34, observed=33, probability=0.22,
            score=0.8, bid=0.08, ask=0.087,
        )
    ])
    assert decision.accepted
    assert decision.candidate.quote.ask == 0.087


def test_helsinki_new_confirmed_max_replaces_lower_score_position():
    active = Position(
        candidate("Helsinki", 18, observed=18, score=0.85, bid=0.12, ask=0.15),
        1.0,
        0.15,
    )
    challenger = candidate(
        "Helsinki", 19, observed=19, confirmed=True, score=0.80
    )
    decision = evaluate_replacement(active, challenger)
    assert decision.accepted
    assert decision.reason == "new_physical_winner"


def test_istanbul_replacement_accounts_for_spread_depth_and_fees():
    active = Position(
        candidate("Istanbul", 35, observed=34, score=0.5, bid=0.05, ask=0.20),
        1.0,
        0.20,
    )
    weak_edge = candidate(
        "Istanbul", 36, observed=34, probability=0.30, score=0.9,
        bid=0.08, ask=0.20,
    )
    decision = evaluate_replacement(active, weak_edge, fee_rate=0.01)
    assert not decision.accepted
    assert decision.reason == "edge_does_not_cover_switch_cost"
    assert decision.exit_value_usd == pytest.approx(0.25)
    assert decision.switch_cost_usd > 0


def test_denver_native_f_uses_actual_two_fahrenheit_degree_steps():
    candidates = [
        candidate(
            "Denver", 88, unit="F", observed=88, confirmed=True,
            low=87.5, high=89.5,
        ),
        candidate(
            "Denver", 90, unit="F", observed=88, probability=0.65,
            low=89.5, high=91.5,
        ),
        candidate(
            "Denver", 92, unit="F", observed=88, probability=0.30,
            low=91.5, high=93.5,
        ),
    ]
    decision = select_candidate(candidates)
    assert decision.candidate.bucket == 88
    assert [row.bucket for row in candidates] == [88, 90, 92]
    assert all(row.unit == "F" for row in candidates)


def test_range_semantics_cover_or_below_and_or_higher():
    below = Candidate(
        city="Denver", market_date="2026-07-22", bucket=80, unit="F", side="YES",
        quote=quote(), expected_probability=0.5, observed_max=79,
        physically_confirmed=True, bucket_low=None, bucket_high=80.5,
    )
    higher = Candidate(
        city="Denver", market_date="2026-07-22", bucket=90, unit="F", side="YES",
        quote=quote(), expected_probability=0.5, observed_max=91,
        physically_confirmed=True, bucket_low=89.5, bucket_high=None,
    )
    assert below.bucket_contains(79)
    assert higher.bucket_contains(91)


def test_missing_bid_or_depth_blocks_replacement():
    active = Position(
        candidate("Helsinki", 18, observed=18, bid=None, ask=0.2), 1.0, 0.2
    )
    challenger = candidate("Helsinki", 19, observed=19, confirmed=True)
    assert evaluate_replacement(active, challenger).reason == "active_exit_missing_bid"


def test_all_exit_policies_use_trade_fee_formula_and_no_settlement_fee():
    position = Position(candidate("Tokyo", 34), 1.0, 0.20, 0.01)
    pnl = exit_policy_pnl(
        position, final_value_per_share=1.0, tp_price=0.25, fee_rate=0.01
    )
    assert pnl["fast_tp25"] == pytest.approx(0.23062)
    assert pnl["partial_25_75"] == pytest.approx(3.05016)
    assert pnl["hold"] == pytest.approx(3.99)


def test_weather_taker_fee_matches_price_dependent_formula():
    assert taker_fee(5, 0.20, 0.05) == pytest.approx(0.04)
    assert taker_fee(5, 1.0, 0.05) == 0.0


def test_moscow_pair_no_21_plus_yes_22_is_one_positive_edge_position():
    current_no = candidate(
        "Moscow", 21, side="NO", observed=21, probability=0.30,
        bid=0.20, ask=0.23, low=20.5, high=21.5,
    )
    next_yes = candidate(
        "Moscow", 22, observed=21, probability=0.55,
        bid=0.20, ask=0.23, low=21.5, high=22.5,
    )
    decision = evaluate_transition_pair(current_no, next_yes, fee_rate=0.01)
    assert decision.accepted
    assert decision.pair.pair_cost == pytest.approx(0.46)
    assert decision.pair.next_bucket_pnl_usd > 3.0
    assert decision.pair.overshoot_pnl_usd > 1.0
    assert decision.pair.current_bucket_loss_usd < 0.0


def test_buenos_aires_expensive_pair_is_rejected():
    current_no = candidate(
        "Buenos Aires", 15, side="NO", observed=15, probability=0.45,
        ask=0.75, low=14.5, high=15.5,
    )
    next_yes = candidate(
        "Buenos Aires", 16, observed=15, probability=0.50,
        ask=0.60, low=15.5, high=16.5,
    )
    decision = evaluate_transition_pair(current_no, next_yes)
    assert not decision.accepted
    assert decision.reason == "pair_cost_too_high"


def test_pair_exit_policies_use_same_entry_and_two_leg_settlement():
    current_no = candidate(
        "Moscow", 21, side="NO", observed=21, probability=0.30,
        ask=0.23, low=20.5, high=21.5,
    )
    next_yes = candidate(
        "Moscow", 22, observed=21, probability=0.55,
        ask=0.23, low=21.5, high=22.5,
    )
    pair = evaluate_transition_pair(current_no, next_yes).pair
    pnl = exit_policy_pair_pnl(
        pair,
        final_value_per_contract=2.0,
        tp_value_usd=1.25,
        fee_rate=0.01,
    )
    assert pnl["hold"] > pnl["partial_25_75"] > pnl["fast_tp25"]


def test_lower_live_ask_is_an_improvement_not_ask_moved():
    decision = classify_buy_quote_update(
        0.355, quote(bid=0.20, ask=0.25), budget_usd=1.0
    )
    assert decision.accepted
    assert decision.reason == "ask_improved"


def test_past_peak_reopens_when_clear_and_remaining_gain_exists():
    state = effective_peak_state(
        "past_peak",
        remaining_gain=0.7,
        cloud_cover="CLR",
        current_temperature=15.0,
        observed_max=15.0,
    )
    assert state == "past_peak_reopened"


def test_rejects_near_certain_entry_even_when_physically_confirmed():
    item = candidate(
        "Moscow", 22, side="YES", probability=1.0,
        ask=0.999, confirmed=True, observed=22,
    )
    result = select_candidate([item], fee_rate=0.01)
    assert result.accepted is False
    assert result.reason == "ask_above_economic_entry_cap"


def test_rejects_sub_tick_tail_but_keeps_one_cent_research_entry():
    too_cheap = candidate("Moscow", 23, side="YES", probability=.05, ask=.001)
    one_cent = candidate("Moscow", 22, side="YES", probability=.08, ask=.01)
    result = select_candidate([too_cheap, one_cent], fee_rate=0.01)
    assert result.accepted is True
    assert result.candidate == one_cent


def test_transition_pair_rejects_sub_tick_leg():
    current_no = candidate("Moscow", 21, side="NO", probability=.3, ask=.001)
    next_yes = candidate("Moscow", 22, side="YES", probability=.55, ask=.23)
    result = evaluate_transition_pair(current_no, next_yes, fee_rate=.01)
    assert result.accepted is False
    assert result.reason == "current_no_ask_below_reliable_entry_floor"


def test_pair_depth_uses_actual_leg_spend_for_unequal_asks():
    current_no = candidate(
        "Moscow", 21, side="NO", probability=.3, ask=.10,
        low=20.5, high=21.5,
    )
    next_yes = candidate(
        "Moscow", 22, side="YES", probability=.8, ask=.40,
        low=21.5, high=22.5,
    )
    next_yes = Candidate(
        **{
            **next_yes.__dict__,
            "quote": quote(ask=.40, ask_depth=.70),
        }
    )
    result = evaluate_transition_pair(current_no, next_yes)
    assert result.accepted is False
    assert result.reason == "next_yes_insufficient_ask_depth"


def test_austin_103_is_inside_102_103_fahrenheit_range():
    range_yes = candidate(
        "Austin", 102, unit="F", observed=103, confirmed=True,
        low=101.5, high=103.5,
    )
    assert range_yes.bucket_contains(103)
    assert range_yes.physical_winner
