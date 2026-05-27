"""Shadow-only Kelly sizing helpers for binary weather markets.

The functions here do not place orders and do not know about Polymarket
accounts. They only translate a calibrated probability and market price into a
bounded risk suggestion for replay/reporting.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping, Optional


@dataclass(frozen=True)
class KellySizingParams:
    bankroll_usd: float = 1_000.0
    kelly_fraction: float = 0.25
    max_bankroll_fraction: float = 0.03
    min_stake_usd: float = 1.0
    max_stake_usd: Optional[float] = None


@dataclass(frozen=True)
class KellySizingResult:
    win_probability: float
    price: float
    edge: float
    full_kelly_fraction: float
    capped_fraction: float
    stake_usd: float
    status: str
    reason: str


def safe_probability(value: Any) -> Optional[float]:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    if parsed > 1.0 and parsed <= 100.0:
        parsed /= 100.0
    if parsed < 0.0 or parsed > 1.0:
        return None
    return parsed


def binary_contract_edge(win_probability: Any, price: Any) -> Optional[float]:
    """Return raw probability edge: model probability minus market price."""

    probability = safe_probability(win_probability)
    market_price = safe_probability(price)
    if probability is None or market_price is None:
        return None
    return probability - market_price


def full_kelly_fraction_binary(win_probability: Any, price: Any) -> Optional[float]:
    """Full Kelly fraction for a binary contract that pays 1.0 if correct.

    If a share costs ``price`` and the probability of winning is ``p``, the
    Kelly fraction is ``(p - price) / (1 - price)``. Negative edges return 0.
    """

    probability = safe_probability(win_probability)
    market_price = safe_probability(price)
    if probability is None or market_price is None:
        return None
    if market_price <= 0.0 or market_price >= 1.0:
        return None
    raw = (probability - market_price) / (1.0 - market_price)
    return max(0.0, raw)


def _params_from_mapping(params: Mapping[str, Any] | None) -> KellySizingParams:
    if not params:
        return KellySizingParams()
    return KellySizingParams(
        bankroll_usd=float(params.get("bankroll_usd", KellySizingParams.bankroll_usd)),
        kelly_fraction=float(params.get("kelly_fraction", KellySizingParams.kelly_fraction)),
        max_bankroll_fraction=float(
            params.get("max_bankroll_fraction", KellySizingParams.max_bankroll_fraction)
        ),
        min_stake_usd=float(params.get("min_stake_usd", KellySizingParams.min_stake_usd)),
        max_stake_usd=(
            float(params["max_stake_usd"]) if params.get("max_stake_usd") is not None else None
        ),
    )


def kelly_sizer(
    win_probability: Any,
    price: Any,
    *,
    params: Mapping[str, Any] | KellySizingParams | None = None,
) -> KellySizingResult:
    config = params if isinstance(params, KellySizingParams) else _params_from_mapping(params)
    probability = safe_probability(win_probability)
    market_price = safe_probability(price)
    if probability is None or market_price is None:
        return KellySizingResult(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, "invalid_input", "bad_probability_or_price")
    edge = probability - market_price
    full_fraction = full_kelly_fraction_binary(probability, market_price)
    if full_fraction is None:
        return KellySizingResult(
            probability,
            market_price,
            edge,
            0.0,
            0.0,
            0.0,
            "invalid_price",
            "price_must_be_between_0_and_1",
        )
    if edge <= 0.0 or full_fraction <= 0.0:
        return KellySizingResult(
            probability,
            market_price,
            edge,
            0.0,
            0.0,
            0.0,
            "no_positive_edge",
            "model_probability_not_above_price",
        )

    capped_fraction = min(
        full_fraction * max(0.0, config.kelly_fraction),
        max(0.0, config.max_bankroll_fraction),
    )
    stake = max(0.0, config.bankroll_usd) * capped_fraction
    if config.max_stake_usd is not None:
        stake = min(stake, max(0.0, config.max_stake_usd))
    if stake < max(0.0, config.min_stake_usd):
        return KellySizingResult(
            probability,
            market_price,
            edge,
            round(full_fraction, 6),
            round(capped_fraction, 6),
            0.0,
            "below_min_stake",
            "positive_edge_but_size_too_small",
        )
    return KellySizingResult(
        probability,
        market_price,
        edge,
        round(full_fraction, 6),
        round(capped_fraction, 6),
        round(stake, 2),
        "sized",
        "fractional_kelly_capped",
    )
