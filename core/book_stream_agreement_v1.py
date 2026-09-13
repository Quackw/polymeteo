"""Offline REST/WS book agreement, not an execution permission or trading policy.

Only stream states received before a REST receipt can establish prior agreement.
Later confirmations are explicitly separate. Hashes supplied by the exchange are
compared alongside full Decimal price/size ladders; they are not trusted alone.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re


def number(value, *, price=False, positive=False):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError('invalid_numeric_type')
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError('invalid_decimal') from exc
    if not result.is_finite() or result < 0 or (positive and result == 0):
        raise ValueError('invalid_numeric_value')
    if price and not 0 < result < 1:
        raise ValueError('invalid_price')
    if len(str(value)) > 60 or abs(result.as_tuple().exponent) > 18:
        raise ValueError('numeric_precision_budget')
    return result


def levels(rows):
    if not isinstance(rows, list) or len(rows) > 10000:
        raise ValueError('invalid_levels')
    result = {}
    for row in rows:
        p, size = number(row['price'], price=True), number(row['size'], positive=True)
        if p in result:
            raise ValueError('duplicate_price_level')
        result[p] = size
    return tuple(sorted(result.items()))


def timestamp(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{13}', value):
        raise ValueError('invalid_epoch_milliseconds')
    return int(value)


def exchange_hash(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{40}', value):
        raise ValueError('invalid_book_hash')
    return value


@dataclass(frozen=True)
class Book:
    asset: str
    market: str
    timestamp_ms: int
    exchange_hash: str
    bids: tuple
    asks: tuple
    tick: Decimal
    sequence: int
    received_ms: float
    origin: str

    def content(self):
        return (self.asset, self.market, self.timestamp_ms, self.exchange_hash,
                self.bids, self.asks, self.tick)

    def matches(self, other):
        return self.content() == other.content()

    def evidence(self):
        raw = json.dumps({side: [[str(p), str(s)] for p, s in getattr(self, side)]
                          for side in ('bids', 'asks')}, sort_keys=True).encode()
        return dict(sequence=self.sequence, received_ms=self.received_ms, origin=self.origin,
                    timestamp_ms=self.timestamp_ms, exchange_hash=self.exchange_hash,
                    levels_sha256=hashlib.sha256(raw).hexdigest(), bid_levels=len(self.bids),
                    ask_levels=len(self.asks), crossed=bool(self.bids and self.asks and
                    self.bids[-1][0] >= self.asks[0][0]))


def full_book(payload, scope, *, sequence, received_ms, origin):
    asset, market = payload['asset_id'], payload['market']
    if asset not in scope or scope[asset] != market:
        raise ValueError('book_scope_mismatch')
    return Book(asset, market, timestamp(payload['timestamp']), exchange_hash(payload['hash']),
                levels(payload['bids']), levels(payload['asks']),
                number(payload['tick_size'], positive=True), sequence, received_ms, origin)


class BookStream:
    def __init__(self, scope):
        self.scope = dict(scope)
        self.current = {}
        self.history = {asset: [] for asset in scope}
        self.regressions = []
        self.ignored_complement_updates = 0
        self.last_sequence = -1
        self.last_received_ms = float('-inf')

    def _save(self, book):
        old = self.current.get(book.asset)
        if old and book.timestamp_ms < old.timestamp_ms:
            self.regressions.append(dict(asset=book.asset, sequence=book.sequence,
                previous_timestamp_ms=old.timestamp_ms, timestamp_ms=book.timestamp_ms))
        self.current[book.asset] = book
        self.history[book.asset].append(book)

    def apply_frame(self, payload, *, sequence, received_ms):
        if sequence <= self.last_sequence or received_ms < self.last_received_ms:
            raise ValueError('stream_local_order_regression')
        self.last_sequence, self.last_received_ms = sequence, received_ms
        events = payload if isinstance(payload, list) else [payload]
        if len(events) > 1000:
            raise ValueError('frame_event_budget')
        for event in events:
            kind = event.get('event_type')
            if kind == 'book':
                if 'tick_size' not in event:
                    old = self.current.get(event.get('asset_id'))
                    if old is None:
                        raise ValueError('book_without_seed_tick')
                    # Observed later full-depth messages omit unchanged metadata.
                    # Tick-change events are rejected below, never silently ignored.
                    event = dict(event, tick_size=str(old.tick))
                self._save(full_book(event, self.scope, sequence=sequence,
                    received_ms=received_ms, origin='ws_book'))
            elif kind == 'price_change':
                # A price_change may include the unrequested complementary token.
                changes = event['price_changes']
                if not isinstance(changes, list) or len(changes) > 1000:
                    raise ValueError('delta_budget')
                for delta in changes:
                    asset = delta['asset_id']
                    if asset not in self.scope:
                        self.ignored_complement_updates += 1
                        continue
                    if event['market'] != self.scope[asset] or asset not in self.current:
                        raise ValueError('delta_without_matching_seed')
                    old = self.current[asset]
                    if delta['side'] not in ('BUY', 'SELL'):
                        raise ValueError('unknown_delta_side')
                    side = 'bids' if delta['side'] == 'BUY' else 'asks'
                    ladder = dict(getattr(old, side))
                    p, size = number(delta['price'], price=True), number(delta['size'])
                    if size == 0:
                        ladder.pop(p, None)
                    else:
                        ladder[p] = size  # absolute resulting size at this price
                    if len(ladder) > 10000:
                        raise ValueError('ladder_growth_budget')
                    self._save(replace(old, **{side: tuple(sorted(ladder.items()))},
                        timestamp_ms=timestamp(event['timestamp']), exchange_hash=exchange_hash(delta['hash']),
                        sequence=sequence, received_ms=received_ms, origin='ws_price_change'))
            elif kind in ('last_trade_price', 'best_bid_ask'):
                # Not a replacement for the full depth state.
                continue
            else:
                # Unknown or tick-change messages require a new explicit audit version.
                raise ValueError('unsupported_stream_event:' + str(kind))

    def compare(self, book):
        history = self.history[book.asset]
        before = [s for s in history if s.sequence < book.sequence and s.received_ms <= book.received_ms]
        later = [s for s in history if s.sequence > book.sequence and s.received_ms >= book.received_ms]
        latest = before[-1] if before else None
        prior_matches = [s for s in before if s.matches(book)]
        later_matches = [s for s in later if s.matches(book)]
        if latest and latest.matches(book):
            category = 'LATEST_PRIOR_STREAM_STATE_MATCH'
        elif prior_matches:
            category = 'OLDER_PRIOR_STATE_ONLY'
        elif later_matches:
            category = 'LATER_CONFIRMATION_ONLY'
        else:
            category = 'NO_FULL_STATE_MATCH'
        return dict(category=category, book=book.evidence(),
            latest_prior=latest.evidence() if latest else None,
            matched_prior=prior_matches[-1].evidence() if prior_matches else None,
            first_later_match=later_matches[0].evidence() if later_matches else None,
            internal_age_seconds=(book.received_ms - book.timestamp_ms) / 1000,
            execution_permission=False)
