"""Paper-only contract for choosing and replacing temperature-market buckets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional


VALID_UNITS = {"C", "F"}
VALID_SIDES = {"YES", "NO"}
MAX_CONFIRMATION_LEVELS = {
    "provisional": 0,
    "repeated": 1,
    "official": 2,
}


def taker_fee(shares: float, price: float, fee_rate: float) -> float:
    """Polymarket taker fee for a matched trade, rounded to USDC precision."""

    if shares <= 0.0 or fee_rate <= 0.0:
        return 0.0
    if not 0.0 < price < 1.0:
        return 0.0
    raw = shares * fee_rate * price * (1.0 - price)
    return max(round(raw, 5), 0.00001)


@dataclass(frozen=True)
class Quote:
    bid: Optional[float]
    ask: Optional[float]
    bid_depth_usd: float
    ask_depth_usd: float
    age_seconds: float = 0.0

    def buy_rejection(self, budget_usd: float, max_age_seconds: float) -> Optional[str]:
        if self.ask is None:
            return "missing_ask"
        if not 0.0 < self.ask < 1.0:
            return "invalid_ask"
        if self.age_seconds > max_age_seconds:
            return "stale_quote"
        if self.ask_depth_usd < budget_usd:
            return "insufficient_ask_depth"
        return None

    def sell_rejection(self, proceeds_usd: float, max_age_seconds: float) -> Optional[str]:
        if self.bid is None:
            return "missing_bid"
        if not 0.0 < self.bid <= 1.0:
            return "invalid_bid"
        if self.age_seconds > max_age_seconds:
            return "stale_quote"
        if self.bid_depth_usd < proceeds_usd:
            return "insufficient_bid_depth"
        return None


@dataclass(frozen=True)
class Candidate:
    city: str
    market_date: str
    bucket: float
    unit: str
    side: str
    quote: Quote
    expected_probability: Optional[float]
    observed_max: Optional[float]
    physically_confirmed: bool
    bucket_low: Optional[float] = None
    bucket_high: Optional[float] = None
    token_id: str = ""
    score: float = 0.0
    reason: str = ""
    max_confirmation: str = "provisional"
    captured_at_utc: Optional[str] = None

    def __post_init__(self) -> None:
        unit = self.unit.upper()
        side = self.side.upper()
        if unit not in VALID_UNITS:
            raise ValueError(f"unsupported temperature unit: {self.unit}")
        if side not in VALID_SIDES:
            raise ValueError(f"unsupported market side: {self.side}")
        confirmation = str(self.max_confirmation or "provisional").lower()
        if confirmation not in MAX_CONFIRMATION_LEVELS:
            raise ValueError(
                f"unsupported maximum confirmation: {self.max_confirmation}"
            )
        object.__setattr__(self, "unit", unit)
        object.__setattr__(self, "side", side)
        object.__setattr__(self, "max_confirmation", confirmation)

    @property
    def key(self) -> tuple[str, str, float, str, str]:
        return self.city, self.market_date, self.bucket, self.unit, self.side

    def bucket_contains(self, value: float) -> bool:
        low_ok = self.bucket_low is None or value >= self.bucket_low
        high_ok = self.bucket_high is None or value < self.bucket_high
        return low_ok and high_ok

    @property
    def physical_winner(self) -> bool:
        if not self.physically_confirmed or self.observed_max is None:
            return False
        yes_wins = self.bucket_contains(self.observed_max)
        return yes_wins if self.side == "YES" else not yes_wins

    @property
    def repeated_or_official_max(self) -> bool:
        return MAX_CONFIRMATION_LEVELS[self.max_confirmation] >= 1

    @property
    def probability_yes(self) -> Optional[float]:
        """Probability of the underlying YES bucket.

        ``expected_probability`` is retained for state compatibility, but its
        semantics are now explicit: it always describes YES, never the selected
        token side.
        """

        return self.expected_probability

    @property
    def selected_side_probability(self) -> Optional[float]:
        if self.probability_yes is None:
            return None
        return (
            self.probability_yes
            if self.side == "YES"
            else 1.0 - self.probability_yes
        )

    @property
    def market_edge(self) -> Optional[float]:
        if self.selected_side_probability is None or self.quote.ask is None:
            return None
        return self.selected_side_probability - self.quote.ask

    @property
    def effective_score(self) -> float:
        return self.score + (10_000.0 if self.physical_winner else 0.0)


@dataclass(frozen=True)
class Position:
    candidate: Candidate
    stake_usd: float
    entry_price: float
    entry_fee_usd: float = 0.0

    @property
    def shares(self) -> float:
        if self.entry_price <= 0:
            raise ValueError("entry_price must be positive")
        return self.stake_usd / self.entry_price


@dataclass(frozen=True)
class Decision:
    accepted: bool
    reason: str
    candidate: Optional[Candidate] = None
    exit_value_usd: float = 0.0
    switch_cost_usd: float = 0.0


@dataclass(frozen=True)
class TransitionPair:
    """One paper position made of NO(current) and YES(next)."""

    current_no: Candidate
    next_yes: Candidate
    budget_usd: float
    contracts: float
    pair_cost: float
    expected_pnl_usd: float
    current_bucket_loss_usd: float
    next_bucket_pnl_usd: float
    overshoot_pnl_usd: float


@dataclass(frozen=True)
class PairDecision:
    accepted: bool
    reason: str
    pair: Optional[TransitionPair] = None


def classify_buy_quote_update(
    signal_ask: Optional[float],
    current_quote: Quote,
    *,
    budget_usd: float = 1.0,
    max_age_seconds: float = 180.0,
    max_adverse_move: float = 0.02,
) -> Decision:
    """Treat a lower live ask as an improvement, never as `ask_moved`."""

    rejection = current_quote.buy_rejection(budget_usd, max_age_seconds)
    if rejection:
        return Decision(False, rejection)
    if signal_ask is None or not 0.0 < signal_ask < 1.0:
        return Decision(True, "current_ask_executable")
    assert current_quote.ask is not None
    if current_quote.ask <= signal_ask:
        return Decision(True, "ask_improved")
    if current_quote.ask <= signal_ask + max_adverse_move:
        return Decision(True, "ask_within_slippage")
    return Decision(False, "ask_moved_adversely")


def evaluate_transition_pair(
    current_no: Candidate,
    next_yes: Candidate,
    *,
    budget_usd: float = 1.0,
    fee_rate: float = 0.0,
    max_pair_cost: float = 0.65,
    max_age_seconds: float = 180.0,
    min_leg_ask: float = 0.005,
    max_leg_ask: float = 0.85,
) -> PairDecision:
    """Evaluate NO(current)+YES(next) from simultaneous executable asks."""

    if current_no.city != next_yes.city:
        return PairDecision(False, "different_city")
    if current_no.market_date != next_yes.market_date:
        return PairDecision(False, "different_market_date")
    if current_no.unit != next_yes.unit:
        return PairDecision(False, "unit_mismatch")
    if current_no.side != "NO" or next_yes.side != "YES":
        return PairDecision(False, "invalid_pair_sides")
    current_high = current_no.bucket_high
    next_low = next_yes.bucket_low
    if current_high is not None and next_low is not None:
        adjacent = abs(current_high - next_low) < 1e-9
    else:
        adjacent = next_yes.bucket > current_no.bucket
    if not adjacent:
        return PairDecision(False, "non_adjacent_buckets")
    for label, candidate in (("current_no", current_no), ("next_yes", next_yes)):
        rejection = candidate.quote.buy_rejection(0.0, max_age_seconds)
        if rejection:
            return PairDecision(False, f"{label}_{rejection}")
        assert candidate.quote.ask is not None
        if candidate.quote.ask < min_leg_ask:
            return PairDecision(False, f"{label}_ask_below_reliable_entry_floor")
        if candidate.quote.ask > max_leg_ask:
            return PairDecision(False, f"{label}_ask_above_economic_entry_cap")
    assert current_no.quote.ask is not None
    assert next_yes.quote.ask is not None
    pair_cost = current_no.quote.ask + next_yes.quote.ask
    if pair_cost > max_pair_cost:
        return PairDecision(False, "pair_cost_too_high")
    contracts = budget_usd / pair_cost
    for label, candidate in (("current_no", current_no), ("next_yes", next_yes)):
        assert candidate.quote.ask is not None
        required_depth = contracts * candidate.quote.ask
        if candidate.quote.ask_depth_usd < required_depth:
            return PairDecision(False, f"{label}_insufficient_ask_depth")
    current_probability = current_no.expected_probability
    next_probability = next_yes.expected_probability
    if current_probability is None or next_probability is None:
        return PairDecision(False, "missing_pair_probabilities")
    expected_payout = contracts * (
        (1.0 - current_probability) + next_probability
    )
    fees = taker_fee(contracts, current_no.quote.ask, fee_rate) + taker_fee(
        contracts, next_yes.quote.ask, fee_rate
    )
    expected_pnl = expected_payout - budget_usd - fees
    if expected_pnl <= 0.0:
        return PairDecision(False, "non_positive_pair_edge_after_fee")
    pair = TransitionPair(
        current_no=current_no,
        next_yes=next_yes,
        budget_usd=budget_usd,
        contracts=contracts,
        pair_cost=pair_cost,
        expected_pnl_usd=expected_pnl,
        current_bucket_loss_usd=-budget_usd - fees,
        next_bucket_pnl_usd=contracts * 2.0 - budget_usd - fees,
        overshoot_pnl_usd=contracts - budget_usd - fees,
    )
    return PairDecision(True, "executable_positive_edge_transition_pair", pair)


def select_candidate(
    candidates: Iterable[Candidate],
    *,
    budget_usd: float = 1.0,
    max_age_seconds: float = 180.0,
    fee_rate: float = 0.0,
    min_entry_ask: float = 0.005,
    max_entry_ask: float = 0.85,
) -> Decision:
    executable: list[Candidate] = []
    rejection_reasons: list[str] = []
    for candidate in candidates:
        rejection = candidate.quote.buy_rejection(budget_usd, max_age_seconds)
        if rejection:
            rejection_reasons.append(rejection)
            continue
        assert candidate.quote.ask is not None
        if candidate.quote.ask < min_entry_ask:
            rejection_reasons.append("ask_below_reliable_entry_floor")
            continue
        if candidate.quote.ask > max_entry_ask:
            rejection_reasons.append("ask_above_economic_entry_cap")
            continue
        edge = candidate.market_edge
        assert candidate.quote.ask is not None
        shares = budget_usd / candidate.quote.ask
        expected_profit = (
            edge * shares if edge is not None else None
        )
        entry_fee = taker_fee(
            shares, candidate.quote.ask, fee_rate
        )
        if not candidate.physical_winner and (
            expected_profit is None or expected_profit <= entry_fee
        ):
            rejection_reasons.append("non_positive_edge_after_fee")
            continue
        executable.append(candidate)
    if not executable:
        reason = ",".join(sorted(set(rejection_reasons))) or "no_candidate"
        return Decision(False, reason)
    winner = max(
        executable,
        key=lambda item: (
            item.effective_score,
            item.market_edge if item.market_edge is not None else -1.0,
            -float(item.quote.ask or 1.0),
            item.key,
        ),
    )
    return Decision(True, "best_executable_candidate", winner)


def evaluate_replacement(
    active: Position,
    challenger: Candidate,
    *,
    budget_usd: float = 1.0,
    fee_rate: float = 0.0,
    min_score_improvement: float = 0.15,
    max_age_seconds: float = 180.0,
) -> Decision:
    if active.candidate.city != challenger.city:
        return Decision(False, "different_city")
    if active.candidate.market_date != challenger.market_date:
        return Decision(False, "different_market_date")
    if active.candidate.unit != challenger.unit:
        return Decision(False, "unit_mismatch")
    if active.candidate.key == challenger.key:
        return Decision(False, "same_position")
    if active.candidate.physical_winner:
        return Decision(False, "active_is_physically_confirmed")
    buy_rejection = challenger.quote.buy_rejection(budget_usd, max_age_seconds)
    if buy_rejection:
        return Decision(False, f"challenger_{buy_rejection}")
    if active.candidate.quote.bid is None:
        return Decision(False, "active_exit_missing_bid")
    exit_value = active.shares * active.candidate.quote.bid
    sell_rejection = active.candidate.quote.sell_rejection(
        exit_value, max_age_seconds
    )
    if sell_rejection:
        return Decision(False, f"active_exit_{sell_rejection}")
    exit_fee = taker_fee(
        active.shares, float(active.candidate.quote.bid), fee_rate
    )
    assert challenger.quote.ask is not None
    challenger_shares = budget_usd / challenger.quote.ask
    entry_fee = taker_fee(
        challenger_shares, challenger.quote.ask, fee_rate
    )
    fees = exit_fee + entry_fee
    spread_loss = max(0.0, active.stake_usd - exit_value)
    switch_cost = spread_loss + fees
    if challenger.physical_winner:
        return Decision(
            True, "new_physical_winner", challenger, exit_value, switch_cost
        )
    challenger_contains_max = (
        challenger.observed_max is not None
        and challenger.bucket_contains(challenger.observed_max)
    )
    active_contains_max = (
        challenger.observed_max is not None
        and active.candidate.bucket_contains(challenger.observed_max)
    )
    if challenger_contains_max and not active_contains_max:
        if not challenger.repeated_or_official_max:
            return Decision(
                False,
                "provisional_max_warning_only",
                challenger,
                exit_value,
                switch_cost,
            )
        return Decision(
            True, "new_observed_max_bucket", challenger, exit_value, switch_cost
        )
    improvement = challenger.effective_score - active.candidate.effective_score
    edge = challenger.market_edge
    expected_profit = (
        (edge / challenger.quote.ask) * budget_usd
        if edge is not None and challenger.quote.ask
        else 0.0
    )
    if improvement < min_score_improvement:
        return Decision(
            False,
            "insufficient_score_improvement",
            challenger,
            exit_value,
            switch_cost,
        )
    if expected_profit <= switch_cost:
        return Decision(
            False,
            "edge_does_not_cover_switch_cost",
            challenger,
            exit_value,
            switch_cost,
        )
    return Decision(
        True, "better_executable_candidate", challenger, exit_value, switch_cost
    )


def exit_policy_pnl(
    position: Position,
    *,
    final_value_per_share: float,
    tp_price: Optional[float],
    fee_rate: float,
) -> dict[str, float]:
    shares = position.shares
    hold_value = shares * final_value_per_share
    hold_pnl = (
        hold_value
        - position.stake_usd
        - position.entry_fee_usd
    )
    if tp_price is None or tp_price < position.entry_price * 1.25:
        return {
            "fast_tp25": hold_pnl,
            "partial_25_75": hold_pnl,
            "hold": hold_pnl,
        }
    full_value = shares * tp_price
    partial_value = shares * 0.25 * tp_price + shares * 0.75 * final_value_per_share
    full_exit_fee = taker_fee(shares, tp_price, fee_rate)
    partial_exit_fee = taker_fee(shares * 0.25, tp_price, fee_rate)
    return {
        "fast_tp25": (
            full_value
            - position.stake_usd
            - position.entry_fee_usd
            - full_exit_fee
        ),
        "partial_25_75": (
            partial_value
            - position.stake_usd
            - position.entry_fee_usd
            - partial_exit_fee
        ),
        "hold": hold_pnl,
    }


def exit_policy_pair_pnl(
    pair: TransitionPair,
    *,
    final_value_per_contract: float,
    tp_value_usd: Optional[float],
    fee_rate: float,
) -> dict[str, float]:
    """Compare the three exits on the same paired entry."""

    assert pair.current_no.quote.ask is not None
    assert pair.next_yes.quote.ask is not None
    entry_fee = taker_fee(
        pair.contracts, pair.current_no.quote.ask, fee_rate
    ) + taker_fee(
        pair.contracts, pair.next_yes.quote.ask, fee_rate
    )
    hold_value = pair.contracts * final_value_per_contract
    hold_pnl = hold_value - pair.budget_usd - entry_fee
    if tp_value_usd is None or tp_value_usd < pair.budget_usd * 1.25:
        return {
            "fast_tp25": hold_pnl,
            "partial_25_75": hold_pnl,
            "hold": hold_pnl,
        }
    if (
        pair.current_no.quote.bid is not None
        and pair.next_yes.quote.bid is not None
    ):
        current_tp_price = pair.current_no.quote.bid
        next_tp_price = pair.next_yes.quote.bid
    else:
        # Compatibility fallback for replay fixtures that predate per-leg TP
        # books. Runtime TP evidence carries both executable leg bids.
        current_weight = pair.current_no.quote.ask / pair.pair_cost
        current_tp_value = tp_value_usd * current_weight
        next_tp_value = tp_value_usd - current_tp_value
        current_tp_price = current_tp_value / pair.contracts
        next_tp_price = next_tp_value / pair.contracts
    full_exit_fee = taker_fee(
        pair.contracts, current_tp_price, fee_rate
    ) + taker_fee(
        pair.contracts, next_tp_price, fee_rate
    )
    fast_pnl = tp_value_usd - pair.budget_usd - entry_fee - full_exit_fee
    partial_value = tp_value_usd * 0.25 + hold_value * 0.75
    partial_exit_fee = taker_fee(
        pair.contracts * 0.25, current_tp_price, fee_rate
    ) + taker_fee(
        pair.contracts * 0.25, next_tp_price, fee_rate
    )
    partial_pnl = partial_value - pair.budget_usd - entry_fee - partial_exit_fee
    return {
        "fast_tp25": fast_pnl,
        "partial_25_75": partial_pnl,
        "hold": hold_pnl,
    }


def can_settle(local_day_finished: bool, official_result_confirmed: bool) -> bool:
    return local_day_finished and official_result_confirmed


def effective_peak_state(
    phase: str,
    *,
    remaining_gain: Optional[float],
    cloud_cover: Optional[str],
    current_temperature: Optional[float],
    observed_max: Optional[float],
) -> str:
    """Do not lock `past_peak` while late physical continuation is supported."""

    normalized = str(phase or "").lower()
    if normalized != "past_peak":
        return normalized or "unknown"
    clouds = str(cloud_cover or "").upper()
    at_max = (
        current_temperature is not None
        and observed_max is not None
        and current_temperature >= observed_max
    )
    continuation = (
        remaining_gain is not None
        and remaining_gain >= 0.5
        and (clouds in {"CLR", "FEW", "SCT"} or at_max)
    )
    return "past_peak_reopened" if continuation else "past_peak_locked"
