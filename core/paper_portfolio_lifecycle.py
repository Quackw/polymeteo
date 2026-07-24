"""Causal paper-only portfolio lifecycle for weather-market signals.

The allocator consumes commands in chronological order and uses only quotes
carried by the current command. It never sends orders, Telegram messages, or
changes live/risk state.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import math
from typing import Any, Iterable, Mapping


SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "orders_sent": False,
    "telegram_sent": False,
    "live_flags_changed": False,
    "risk_limits_changed": False,
}
ALLOWED_ALLOCATIONS = {0.0, 1.0}


def _time(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid timestamp: {value}") from exc
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include a timezone")
    return parsed


@dataclass(frozen=True)
class Leg:
    token_id: str
    side: str
    ask: float
    ask_depth_usd: float
    fee_usd: float
    levels_complete: bool
    book_hash: str

    @classmethod
    def from_mapping(cls, row: Mapping[str, Any]) -> "Leg":
        leg = cls(
            token_id=str(row.get("token_id") or ""),
            side=str(row.get("side") or "").upper(),
            ask=float(row.get("ask")),
            ask_depth_usd=float(row.get("ask_depth_usd") or 0.0),
            fee_usd=float(row.get("fee_usd") or 0.0),
            levels_complete=row.get("levels_complete") is True,
            book_hash=str(row.get("book_hash") or ""),
        )
        if not leg.token_id:
            raise ValueError("leg requires token_id")
        if leg.side not in {"YES", "NO"}:
            raise ValueError("leg side must be YES or NO")
        if not math.isfinite(leg.ask) or not 0.0 < leg.ask < 1.0:
            raise ValueError("leg ask must be between zero and one")
        if not math.isfinite(leg.ask_depth_usd) or leg.ask_depth_usd < 0.0:
            raise ValueError("ask depth must be finite and non-negative")
        if not math.isfinite(leg.fee_usd) or leg.fee_usd < 0.0:
            raise ValueError("leg fee must be finite and non-negative")
        if not leg.levels_complete or not leg.book_hash:
            raise ValueError("leg requires complete hashed book evidence")
        return leg


@dataclass(frozen=True)
class PositionLeg:
    token_id: str
    side: str
    entry_price: float
    shares: float
    spend_usd: float


@dataclass(frozen=True)
class Position:
    signal_id: str
    city: str
    local_date: str
    opened_at_utc: str
    stake_usd: float
    entry_fees_usd: float
    legs: tuple[PositionLeg, ...]

    @property
    def exposure_key(self) -> tuple[str, str]:
        return self.city, self.local_date


def _buy_plan(
    legs: Iterable[Mapping[str, Any]],
    *,
    stake_usd: float,
) -> tuple[tuple[PositionLeg, ...] | None, list[str]]:
    try:
        normalized = tuple(Leg.from_mapping(row) for row in legs)
    except (TypeError, ValueError) as exc:
        return None, [f"invalid_buy_leg:{exc}"]
    if not normalized:
        return None, ["missing_buy_legs"]
    if len(normalized) not in {1, 2}:
        return None, ["only_single_or_pair_supported"]
    if len({leg.token_id for leg in normalized}) != len(normalized):
        return None, ["duplicate_pair_token"]
    combined_price = sum(leg.ask for leg in normalized)
    if combined_price <= 0.0:
        return None, ["invalid_combined_ask"]
    contracts = stake_usd / combined_price
    planned = tuple(
        PositionLeg(
            token_id=leg.token_id,
            side=leg.side,
            entry_price=leg.ask,
            shares=contracts,
            spend_usd=contracts * leg.ask,
        )
        for leg in normalized
    )
    if any(
        leg.ask_depth_usd + 1e-12 < plan.spend_usd
        for leg, plan in zip(normalized, planned)
    ):
        return None, ["atomic_buy_depth_insufficient"]
    return planned, []


def _sell_plan(
    position: Position,
    bids: Mapping[str, Mapping[str, Any]],
) -> tuple[float | None, list[dict[str, float | str]], list[str]]:
    proceeds = 0.0
    fills: list[dict[str, float | str]] = []
    for leg in position.legs:
        quote = bids.get(leg.token_id)
        if not isinstance(quote, Mapping):
            return None, [], ["atomic_sell_quote_missing"]
        try:
            bid = float(quote.get("bid"))
            depth = float(quote.get("bid_depth_usd") or 0.0)
            fee = float(quote.get("fee_usd") or 0.0)
        except (TypeError, ValueError):
            return None, [], ["atomic_sell_quote_invalid"]
        if not math.isfinite(bid) or not 0.0 < bid <= 1.0:
            return None, [], ["atomic_sell_quote_invalid"]
        if not math.isfinite(depth) or depth < 0.0:
            return None, [], ["atomic_sell_quote_invalid"]
        if not math.isfinite(fee) or fee < 0.0:
            return None, [], ["atomic_sell_quote_invalid"]
        if quote.get("levels_complete") is not True or not quote.get("book_hash"):
            return None, [], ["atomic_sell_book_evidence_incomplete"]
        value = leg.shares * bid
        if depth + 1e-12 < value:
            return None, [], ["atomic_sell_depth_insufficient"]
        proceeds += value - fee
        fills.append(
            {
                "token_id": leg.token_id,
                "bid": bid,
                "shares": leg.shares,
                "proceeds_usd": value,
                "fee_usd": fee,
            }
        )
    return proceeds, fills, []


class PaperPortfolioLifecycle:
    """Chronological USD 100 paper portfolio with USD 0/1 allocation."""

    def __init__(self, *, initial_cash_usd: float = 100.0):
        if initial_cash_usd <= 0.0:
            raise ValueError("initial cash must be positive")
        self.initial_cash_usd = float(initial_cash_usd)
        self.cash_usd = float(initial_cash_usd)
        self.positions: dict[tuple[str, str], Position] = {}
        self.events: list[dict[str, Any]] = []
        self._last_time: datetime | None = None

    def _advance(self, at_utc: str) -> None:
        current = _time(at_utc)
        if self._last_time is not None and current < self._last_time:
            raise ValueError("commands must be processed chronologically")
        self._last_time = current

    def _record(self, event: str, at_utc: str, **payload: Any) -> dict[str, Any]:
        row = {
            "event": event,
            "at_utc": at_utc,
            **payload,
            "cash_after_usd": round(self.cash_usd, 10),
            "safety": SAFETY,
        }
        self.events.append(row)
        return row

    def open(
        self,
        *,
        signal_id: str,
        city: str,
        local_date: str,
        at_utc: str,
        legs: Iterable[Mapping[str, Any]],
        allocation_usd: float = 1.0,
    ) -> dict[str, Any]:
        self._advance(at_utc)
        if not signal_id or not city or not local_date:
            raise ValueError("signal_id, city, and local_date are required")
        allocation = float(allocation_usd)
        if allocation not in ALLOWED_ALLOCATIONS:
            raise ValueError("allocation must be USD 0 or USD 1")
        key = (str(city), str(local_date))
        if allocation == 0.0:
            return self._record(
                "allocation_rejected", at_utc, signal_id=signal_id,
                exposure_key=list(key), allocation_usd=0.0,
                reasons=["allocator_selected_zero"],
            )
        leg_rows = tuple(dict(row) for row in legs)
        reasons: list[str] = []
        if key in self.positions:
            reasons.append("active_exposure_exists")
        plan, buy_reasons = _buy_plan(leg_rows, stake_usd=allocation)
        reasons.extend(buy_reasons)
        entry_fees = sum(float(row.get("fee_usd") or 0.0) for row in leg_rows)
        if self.cash_usd + 1e-12 < allocation + entry_fees:
            reasons.append("insufficient_cash")
        if reasons or plan is None:
            return self._record(
                "allocation_rejected", at_utc, signal_id=signal_id,
                exposure_key=list(key), allocation_usd=0.0,
                reasons=reasons,
            )
        self.cash_usd -= allocation + entry_fees
        position = Position(
            signal_id=signal_id,
            city=key[0],
            local_date=key[1],
            opened_at_utc=at_utc,
            stake_usd=allocation,
            entry_fees_usd=entry_fees,
            legs=plan,
        )
        self.positions[key] = position
        return self._record(
            "position_opened", at_utc, signal_id=signal_id,
            exposure_key=list(key), allocation_usd=allocation,
            entry_fees_usd=entry_fees,
            legs=[leg.__dict__ for leg in plan],
        )

    def close_official(
        self,
        *,
        city: str,
        local_date: str,
        at_utc: str,
        settlements: Mapping[str, float],
        official_result_confirmed: bool,
        local_day_finished: bool,
    ) -> dict[str, Any]:
        self._advance(at_utc)
        if not city or not local_date:
            raise ValueError("city and local_date are required")
        key = (str(city), str(local_date))
        position = self.positions.get(key)
        if position is None:
            return self._record(
                "close_rejected", at_utc, exposure_key=list(key),
                reasons=["position_missing"],
            )
        if not (official_result_confirmed and local_day_finished):
            return self._record(
                "close_rejected", at_utc, signal_id=position.signal_id,
                exposure_key=list(key), reasons=["settlement_not_official"],
            )
        values: list[float] = []
        for leg in position.legs:
            if leg.token_id not in settlements:
                return self._record(
                    "close_rejected", at_utc, signal_id=position.signal_id,
                    exposure_key=list(key),
                    reasons=["atomic_settlement_incomplete"],
                )
            value = float(settlements[leg.token_id])
            if value not in {0.0, 1.0}:
                return self._record(
                    "close_rejected", at_utc, signal_id=position.signal_id,
                    exposure_key=list(key),
                    reasons=["invalid_settlement_value"],
                )
            values.append(value)
        payout = sum(
            leg.shares * value for leg, value in zip(position.legs, values)
        )
        self.cash_usd += payout
        del self.positions[key]
        return self._record(
            "position_closed_official", at_utc, signal_id=position.signal_id,
            exposure_key=list(key), payout_usd=payout,
            realized_pnl_usd=(
                payout - position.stake_usd - position.entry_fees_usd
            ),
            settlements=dict(settlements),
        )

    def replace(
        self,
        *,
        signal_id: str,
        city: str,
        local_date: str,
        at_utc: str,
        exit_bids: Mapping[str, Mapping[str, Any]],
        new_legs: Iterable[Mapping[str, Any]],
        allocation_usd: float = 1.0,
    ) -> dict[str, Any]:
        self._advance(at_utc)
        if not signal_id or not city or not local_date:
            raise ValueError("signal_id, city, and local_date are required")
        allocation = float(allocation_usd)
        if allocation not in ALLOWED_ALLOCATIONS or allocation == 0.0:
            raise ValueError("replacement allocation must be USD 1")
        key = (str(city), str(local_date))
        active = self.positions.get(key)
        if active is None:
            return self._record(
                "replacement_rejected", at_utc, signal_id=signal_id,
                exposure_key=list(key), reasons=["active_position_missing"],
            )
        new_leg_rows = tuple(dict(row) for row in new_legs)
        proceeds, sell_fills, sell_reasons = _sell_plan(active, exit_bids)
        buy_plan, buy_reasons = _buy_plan(new_leg_rows, stake_usd=allocation)
        new_entry_fees = sum(
            float(row.get("fee_usd") or 0.0) for row in new_leg_rows
        )
        reasons = sell_reasons + buy_reasons
        available_after_sale = self.cash_usd + (proceeds or 0.0)
        if available_after_sale + 1e-12 < allocation + new_entry_fees:
            reasons.append("insufficient_cash_after_sale")
        if reasons or proceeds is None or buy_plan is None:
            return self._record(
                "replacement_rejected", at_utc, signal_id=signal_id,
                replaced_signal_id=active.signal_id,
                exposure_key=list(key), reasons=reasons,
            )
        # Both sides were proven executable before mutation. Journal ordering
        # still reflects the required sell-before-buy lifecycle.
        self.cash_usd += proceeds
        self._record(
            "replacement_sold", at_utc, signal_id=active.signal_id,
            replacement_signal_id=signal_id, exposure_key=list(key),
            proceeds_usd=proceeds, fills=sell_fills,
            realized_pnl_usd=(
                proceeds - active.stake_usd - active.entry_fees_usd
            ),
        )
        self.cash_usd -= allocation + new_entry_fees
        replacement = Position(
            signal_id=signal_id,
            city=key[0],
            local_date=key[1],
            opened_at_utc=at_utc,
            stake_usd=allocation,
            entry_fees_usd=new_entry_fees,
            legs=buy_plan,
        )
        self.positions[key] = replacement
        return self._record(
            "replacement_bought", at_utc, signal_id=signal_id,
            replaced_signal_id=active.signal_id,
            exposure_key=list(key), allocation_usd=allocation,
            entry_fees_usd=new_entry_fees,
            legs=[leg.__dict__ for leg in buy_plan],
        )

    def snapshot(self) -> dict[str, Any]:
        return {
            "initial_cash_usd": self.initial_cash_usd,
            "cash_usd": round(self.cash_usd, 10),
            "active_positions": [
                {
                    "signal_id": position.signal_id,
                    "city": position.city,
                    "local_date": position.local_date,
                    "opened_at_utc": position.opened_at_utc,
                    "stake_usd": position.stake_usd,
                    "entry_fees_usd": position.entry_fees_usd,
                    "legs": [leg.__dict__ for leg in position.legs],
                }
                for position in self.positions.values()
            ],
            "events": list(self.events),
            "safety": SAFETY,
        }
