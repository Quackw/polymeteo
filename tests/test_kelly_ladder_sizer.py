from trading.kelly_sizer import full_kelly_fraction_binary, kelly_sizer
from trading.ladder_sizer import build_ladder


def test_kelly_sizer_caps_fractional_kelly():
    result = kelly_sizer(
        0.60,
        0.40,
        params={"bankroll_usd": 1_000, "kelly_fraction": 0.25, "max_bankroll_fraction": 0.03},
    )

    assert round(full_kelly_fraction_binary(0.60, 0.40), 6) == 0.333333
    assert result.status == "sized"
    assert result.capped_fraction == 0.03
    assert result.stake_usd == 30.0


def test_ladder_builds_yes_and_no_shadow_legs():
    ladder = build_ladder(
        {20: 0.60, 21: 0.10},
        {20: 0.40, 21: 0.40},
        params={"bankroll_usd": 1_000, "min_edge": 0.08, "max_legs": 4},
    )

    sides = {(leg.bucket_c, leg.side) for leg in ladder.legs}
    assert ladder.status == "has_shadow_ladder"
    assert (20, "YES") in sides
    assert (21, "NO") in sides
