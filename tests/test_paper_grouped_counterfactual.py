from __future__ import annotations

import pytest

from analysis.paper_grouped_counterfactual import grouped_counterfactual


def row(
    signal_id,
    pnl,
    *,
    episode="Moscow|2026-07-24",
    selected=False,
    executable=True,
    **extra,
):
    return {
        "signal_id": signal_id,
        "exposure_episode_id": episode,
        "normalized_pnl_usd": pnl,
        "actual_selected": selected,
        "executable": executable,
        **extra,
    }


def test_actual_vs_best_feasible_missed_and_duplicate_once():
    actual = row("actual", 1, selected=True)
    best = row("best", 3)
    report = grouped_counterfactual([best, actual, dict(best)])
    episode = report["episodes"][0]
    assert report["unique_signals"] == 2
    assert report["duplicate_rows_ignored"] == 1
    assert episode["actual_pnl_usd"] == 1
    assert episode["best_feasible_alternative_pnl_usd"] == 3
    assert episode["missed_usd"] == 2
    assert episode["prevented_usd"] == 0


def test_prevented_and_flat_are_separate():
    prevented = grouped_counterfactual([
        row("alternative", -1, episode="A"),
    ])["episodes"][0]
    assert prevented["missed_usd"] == 0
    assert prevented["prevented_usd"] == 1
    flat = grouped_counterfactual([
        row("actual", 0, episode="B", selected=True),
        row("alternative", 0, episode="B"),
    ])["episodes"][0]
    assert flat["missed_usd"] == 0
    assert flat["prevented_usd"] == 0


def test_actual_loser_vs_rejected_winner_has_full_regret_not_just_winner_pnl():
    episode = grouped_counterfactual([
        row("actual", -1, selected=True),
        row("winner", 1),
    ])["episodes"][0]
    assert episode["missed_usd"] == 2
    assert episode["prevented_usd"] == 0


def test_non_executable_is_unscored_and_no_trade_can_be_missed():
    report = grouped_counterfactual([
        row("bad", 10, executable=False),
        row("good", 2),
    ])
    episode = report["episodes"][0]
    assert episode["unscored_candidates"] == 1
    assert episode["actual_status"] == "no_trade"
    assert episode["missed_usd"] == 2
    unscored_actual = grouped_counterfactual([
        row("actual", 5, selected=True, executable=False),
        row("other", 2),
    ])["episodes"][0]
    assert unscored_actual["actual_status"] == "unscored_actual"
    assert unscored_actual["missed_usd"] is None


def test_pair_is_feasible_only_when_all_legs_are_executable():
    report = grouped_counterfactual([
        row(
            "pair-broken", 8, position_type="pair",
            legs=[{"executable": True}, {"executable": False}],
        ),
        row(
            "pair-atomic", 3, position_type="pair",
            legs=[{"executable": True}, {"executable": True}],
        ),
    ])
    episode = report["episodes"][0]
    assert episode["feasible_scored_candidates"] == 1
    assert episode["best_feasible_alternative_signal_id"] == "pair-atomic"
    assert episode["missed_usd"] == 3


def test_result_is_order_invariant():
    rows = [
        row("actual", 1, selected=True),
        row("z", 3),
        row("a", 3),
    ]
    forward = grouped_counterfactual(rows)
    reverse = grouped_counterfactual(list(reversed(rows)))
    assert forward == reverse
    assert forward["episodes"][0][
        "best_feasible_alternative_signal_id"
    ] == "z"


def test_conflicting_duplicate_or_multiple_actual_is_rejected():
    with pytest.raises(ValueError, match="conflicting duplicate"):
        grouped_counterfactual([row("same", 1), row("same", 2)])
    with pytest.raises(ValueError, match="multiple actual"):
        grouped_counterfactual([
            row("one", 1, selected=True),
            row("two", 2, selected=True),
        ])
