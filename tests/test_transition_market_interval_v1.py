from core.transition_market_interval_v1 import (
    adjacent_market_interval_transition,
    bucket_identity_matches,
    transition_event_identity,
)


def row(label, value, low, high, token):
    return {
        "side": "YES",
        "bucket_label": label,
        "bucket_market_unit": value,
        "bucket_interval_c": {"low": low, "high": high},
        "token_id": token,
        "condition_id": f"condition-{token}",
        "market_slug": f"market-{token}",
    }


ROWS = [
    row("≤81", 81, None, 27.499978, "yes-81"),
    row("82", 82, 27.5, 28.611111, "yes-82-83"),
    row("84", 84, 28.611111, 29.722222, "yes-84-85"),
]


def test_fahrenheit_range_advances_by_market_interval_not_one_degree():
    transition, reason = adjacent_market_interval_transition(
        ROWS, previous_max_c=27.0, new_max_c=28.0,
    )
    assert reason == "market_interval_transition_proven"
    assert transition["reached_bucket"]["bucket_market_unit"] == 82
    assert transition["target_bucket"]["bucket_market_unit"] == 84
    assert transition["target_bucket"]["token_id"] == "yes-84-85"


def test_same_range_does_not_emit_duplicate_transition():
    transition, reason = adjacent_market_interval_transition(
        ROWS, previous_max_c=27.6, new_max_c=28.5,
    )
    assert transition is None
    assert reason == "market_interval_did_not_advance"


def test_interval_gap_fails_closed():
    transition, reason = adjacent_market_interval_transition(
        [ROWS[0], ROWS[1]], previous_max_c=27.0, new_max_c=28.0,
    )
    assert transition is None
    assert reason == "market_interval_next_missing_or_duplicate"


def test_identity_binds_source_and_exact_tokens():
    transition, _ = adjacent_market_interval_transition(
        ROWS, previous_max_c=27.0, new_max_c=28.0,
    )
    identity, digest = transition_event_identity(
        station="katl", local_date="2026-08-28", source_event_id="obs-1",
        reached_bucket=transition["reached_bucket"],
        target_bucket=transition["target_bucket"],
    )
    assert identity["station"] == "KATL"
    assert len(digest) == 64
    assert bucket_identity_matches(
        transition["target_bucket"], ROWS[2],
    )
    changed = dict(ROWS[2], token_id="different")
    assert not bucket_identity_matches(transition["target_bucket"], changed)
