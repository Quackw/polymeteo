"""Resolve the exact purchased token from retained primary Gamma event bytes."""
import json

from core.exact_boundary_final_probability_v2 import numeric, time
from work.exact_boundary_cohort_v2 import fingerprint
from work.exact_boundary_source_archive_v2 import load_receipt


def _list(value):
    return json.loads(value) if isinstance(value, str) else value


def adapt_official_settlement(archive, sha256, *, opportunity_id, position):
    receipt, raw = load_receipt(archive, sha256)
    reasons = []
    event = None
    try:
        payload = json.loads(raw)
        entry = position['entry']
        events = [e for e in payload if isinstance(e, dict) and e.get('slug') == entry.get('event_slug')]
        if not entry.get('event_slug') or len(events) != 1:
            raise ValueError('event identity missing or duplicated')
        markets = [m for m in events[0]['markets'] if isinstance(m, dict)
                   and m.get('slug') == entry.get('market_slug') and m.get('conditionId') == entry.get('condition_id')]
        if not entry.get('market_slug') or not entry.get('condition_id') or len(markets) != 1:
            raise ValueError('exact market identity missing or duplicated')
        market = markets[0]
        tokens, outcomes, prices = (_list(market.get(k)) for k in ('clobTokenIds', 'outcomes', 'outcomePrices'))
        if (not all(isinstance(v, list) and len(v) == 2 for v in (tokens, outcomes, prices))
                or len(set(tokens)) != 2 or tokens.count(entry['token_id']) != 1):
            raise ValueError('exact token roster invalid')
        index = tokens.index(entry['token_id'])
        if str(outcomes[index]).lower() != 'yes' or {str(o).lower() for o in outcomes} != {'yes', 'no'}:
            raise ValueError('purchased token is not YES')
        if any(isinstance(p, bool) for p in prices):
            raise ValueError('invalid payout')
        payouts = [float(p) for p in prices]
        if not all(numeric(p) and p in (0, 1) for p in payouts) or sum(payouts) != 1:
            raise ValueError('nonbinary or incomplete payout')
        if market.get('closed') is not True or str(market.get('umaResolutionStatus')).lower() != 'resolved':
            reasons.append('OFFICIAL_RESOLUTION_NOT_FINAL')
        closed = time(market.get('closedTime'))
        if (closed is None or not time(position['entered_at_utc']) <= closed
                <= time(receipt['first_received_at_utc'])):
            reasons.append('EXACT_MARKET_CLOSE_TIME_UNPROVEN')
        if not reasons:
            event = dict(kind='settlement', opportunity_id=opportunity_id,
                station=entry['station'], local_date=entry['local_date'], token_id=entry['token_id'],
                event_slug=entry['event_slug'], market_slug=entry['market_slug'], condition_id=entry['condition_id'],
                source_sha256=sha256, source_receipt=receipt, status='RESOLVED', payout=payouts[index],
                received_at_utc=receipt['persisted_at_utc'], closed_at_utc=closed.isoformat(),
                close_time_basis='EXACT_PURCHASED_MARKET_CLOSED_TIME')
            event['event_id'] = fingerprint(event)
    except (ValueError, KeyError, TypeError, AttributeError):
        reasons.append('PRIMARY_SETTLEMENT_IDENTITY_OR_PAYOUT_INVALID')
    return dict(status='OFFICIAL_EVENT_READY' if event else 'OBSERVATION_ONLY', reasons=sorted(set(reasons)), event=event)
