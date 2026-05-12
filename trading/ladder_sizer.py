"""Shadow-only ladder builder for bucketed weather markets."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Optional

from trading.kelly_sizer import KellySizingParams, KellySizingResult, kelly_sizer, safe_probability


@dataclass(frozen=True)
class LadderParams:
    min_edge: float = 0.08
    max_legs: int = 5
    bankroll_usd: float = 1_000.0
    kelly_fraction: float = 0.25
    max_bankroll_fraction: float = 0.03
    min_stake_usd: float = 1.0
    max_stake_usd: Optional[float] = None
    allow_yes: bool = True
    allow_no: bool = True


@dataclass(frozen=True)
class LadderLeg:
    bucket_c: int
    side: str
    model_probability: float
    market_price: float
    edge: float
    stake_usd: float
    kelly_fraction: float
    label: str


@dataclass(frozen=True)
class LadderBuildResult:
    legs: tuple[LadderLeg, ...]
    distribution_shape: str
    considered_buckets: int
    status: str


def _params_from_mapping(params: Mapping[str, Any] | None) -> LadderParams:
    if not params:
        return LadderParams()
    return LadderParams(
        min_edge=float(params.get("min_edge", LadderParams.min_edge)),
        max_legs=int(params.get("max_legs", LadderParams.max_legs)),
        bankroll_usd=float(params.get("bankroll_usd", LadderParams.bankroll_usd)),
        kelly_fraction=float(params.get("kelly_fraction", LadderParams.kelly_fraction)),
        max_bankroll_fraction=float(
            params.get("max_bankroll_fraction", LadderParams.max_bankroll_fraction)
        ),
        min_stake_usd=float(params.get("min_stake_usd", LadderParams.min_stake_usd)),
        max_stake_usd=(
            float(params["max_stake_usd"]) if params.get("max_stake_usd") is not None else None
        ),
        allow_yes=bool(params.get("allow_yes", True)),
        allow_no=bool(params.get("allow_no", True)),
    )


def _bucket_key(value: Any) -> Optional[int]:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return int(round(parsed))


def _normalize_bucket_probs(bucket_probs: Mapping[Any, Any]) -> dict[int, float]:
    rows: dict[int, float] = {}
    for key, value in bucket_probs.items():
        bucket = _bucket_key(key)
        probability = safe_probability(value)
        if bucket is None or probability is None:
            continue
        rows[bucket] = rows.get(bucket, 0.0) + probability
    total = sum(rows.values())
    if total > 1.0001:
        rows = {bucket: probability / total for bucket, probability in rows.items()}
    return rows


def _normalize_market_prices(market_prices: Mapping[Any, Any]) -> dict[int, float]:
    rows: dict[int, float] = {}
    for key, value in market_prices.items():
        bucket = _bucket_key(key)
        price = safe_probability(value)
        if bucket is None or price is None:
            continue
        rows[bucket] = price
    return rows


def _distribution_shape(probabilities: Iterable[float]) -> str:
    values = sorted((float(v) for v in probabilities if v is not None), reverse=True)
    if not values:
        return "empty"
    if values[0] >= 0.55:
        return "narrow"
    if len(values) >= 3 and sum(values[:3]) >= 0.72:
        return "centered"
    return "wide"


def _sizing_params(config: LadderParams) -> KellySizingParams:
    return KellySizingParams(
        bankroll_usd=config.bankroll_usd,
        kelly_fraction=config.kelly_fraction,
        max_bankroll_fraction=config.max_bankroll_fraction,
        min_stake_usd=config.min_stake_usd,
        max_stake_usd=config.max_stake_usd,
    )


def _leg_from_size(bucket: int, side: str, model_prob: float, price: float, size: KellySizingResult) -> LadderLeg:
    return LadderLeg(
        bucket_c=bucket,
        side=side,
        model_probability=round(model_prob, 6),
        market_price=round(price, 6),
        edge=round(size.edge, 6),
        stake_usd=size.stake_usd,
        kelly_fraction=size.capped_fraction,
        label="tail" if side == "NO" and model_prob <= 0.20 else "value",
    )


def build_ladder(
    bucket_probs: Mapping[Any, Any],
    market_prices: Mapping[Any, Any],
    *,
    params: Mapping[str, Any] | LadderParams | None = None,
) -> LadderBuildResult:
    """Build a shadow ladder from model probabilities and market YES prices."""

    config = params if isinstance(params, LadderParams) else _params_from_mapping(params)
    probabilities = _normalize_bucket_probs(bucket_probs)
    prices = _normalize_market_prices(market_prices)
    kelly_params = _sizing_params(config)
    legs: list[LadderLeg] = []

    for bucket, model_prob in sorted(probabilities.items()):
        yes_price = prices.get(bucket)
        if yes_price is None:
            continue
        if config.allow_yes:
            yes_size = kelly_sizer(model_prob, yes_price, params=kelly_params)
            if yes_size.status == "sized" and yes_size.edge >= config.min_edge:
                legs.append(_leg_from_size(bucket, "YES", model_prob, yes_price, yes_size))
        if config.allow_no:
            no_model_prob = 1.0 - model_prob
            no_price = 1.0 - yes_price
            no_size = kelly_sizer(no_model_prob, no_price, params=kelly_params)
            if no_size.status == "sized" and no_size.edge >= config.min_edge:
                legs.append(_leg_from_size(bucket, "NO", model_prob, no_price, no_size))

    legs.sort(key=lambda item: (item.stake_usd, item.edge), reverse=True)
    capped = tuple(legs[: max(0, config.max_legs)])
    return LadderBuildResult(
        legs=capped,
        distribution_shape=_distribution_shape(probabilities.values()),
        considered_buckets=len(probabilities),
        status="has_shadow_ladder" if capped else "no_shadow_edge",
    )
