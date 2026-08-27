from __future__ import annotations

import pytest

from core.temperature_market_settlement_v1 import (
    EXACT,
    OR_ABOVE,
    OR_BELOW,
    RANGE,
    temperature_bucket_wins,
)


def test_exact_bucket_requires_equality() -> None:
    assert temperature_bucket_wins(26, market_type=EXACT, exact_value=26)
    assert not temperature_bucket_wins(26, market_type=EXACT, exact_value=20)
    assert not temperature_bucket_wins(26, market_type=EXACT, exact_value=24)


def test_or_above_is_an_explicit_inclusive_threshold() -> None:
    assert temperature_bucket_wins(26, market_type=OR_ABOVE, lower_bound=26)
    assert temperature_bucket_wins(27, market_type=OR_ABOVE, lower_bound=26)
    assert not temperature_bucket_wins(25, market_type=OR_ABOVE, lower_bound=26)


def test_or_below_is_an_explicit_inclusive_threshold() -> None:
    assert temperature_bucket_wins(20, market_type=OR_BELOW, upper_bound=20)
    assert temperature_bucket_wins(19, market_type=OR_BELOW, upper_bound=20)
    assert not temperature_bucket_wins(21, market_type=OR_BELOW, upper_bound=20)


def test_range_is_inclusive_at_both_labelled_endpoints() -> None:
    assert temperature_bucket_wins(100, market_type=RANGE, lower_bound=100, upper_bound=101)
    assert temperature_bucket_wins(101, market_type=RANGE, lower_bound=100, upper_bound=101)
    assert not temperature_bucket_wins(102, market_type=RANGE, lower_bound=100, upper_bound=101)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"market_type": "UNKNOWN", "exact_value": 26},
        {"market_type": EXACT},
        {"market_type": OR_ABOVE},
        {"market_type": OR_BELOW},
        {"market_type": RANGE, "lower_bound": 2, "upper_bound": 1},
    ],
)
def test_invalid_or_incomplete_contract_fails_closed(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        temperature_bucket_wins(26, **kwargs)
