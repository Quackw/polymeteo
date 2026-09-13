"""Non-monetary, full-grid comparison. Never an admission or wallet producer."""
import math
from core.final_bucket_no_shadow_v1 import fill, fresh, number, clock
from core.research_airport_scope_v1 import ZONES
from zoneinfo import ZoneInfo

ACTIVE_STATIONS = frozenset(('KAUS', 'LTFM', 'KSEA', 'LFPB', 'CYYZ',
                            'MMMX', 'FACT', 'ZGSZ', 'SBGR', 'LTAC'))


def evaluate(event, distribution, *, at, cooling_confirmed=False):
    """Price/depth screen with production sizing and explicit weather limits.

    Inputs are as-of evidence. No outcomes are accepted. Missing calibration
    remains visible; this function cannot authorize even a paper position.
    NO probabilities cover the whole grid, but eligibility retains the
    above-known-maximum and confirmed-cooling constraints.
    """
    common = []
    station = event.get('icao')
    if station not in ACTIVE_STATIONS:
        common.append('OUTSIDE_RESEARCH_SCOPE')
    if station not in ZONES or event.get('local_date') != at.astimezone(ZoneInfo(ZONES[station])).date().isoformat():
        common.append('NOT_CURRENT_LOCAL_DAY')
    if distribution.get('station') != station or distribution.get('local_date') != event.get('local_date'):
        common.append('DISTRIBUTION_IDENTITY_MISMATCH')
    if event.get('icao') == 'HKO':
        common.append('HKO_EXCLUDED')
    if not fresh(event.get('captured_at_utc'), at, 180):
        common.append('STALE_EVENT')
    if event.get('source_missing'):
        common.append('UPSTREAM_SOURCE_GATE')
    if distribution.get('status') != 'SHADOW_SENSITIVITY_ONLY':
        common.append('WEATHER_DISTRIBUTION_UNAVAILABLE')
    rows = distribution.get('rows') or []
    probabilities = {r['bucket_label']: r for r in rows}
    if (not rows or len(probabilities) != len(rows)
            or any(not number(r.get('yes_probability')) or not 0 <= r['yes_probability'] <= 1 for r in rows)
            or abs(sum(r['yes_probability'] for r in rows)-1) > .001):
        common.append('INVALID_DISTRIBUTION')
    books = event.get('market_ladder') or []
    tokens = [b.get('token_id') for b in books]
    if len(set(tokens)) != len(tokens):
        common.append('DUPLICATE_TOKEN')
    result = []
    for b in books:
        reasons = list(common)
        side = b.get('side'); label = b.get('bucket_label')
        if (side not in ('YES', 'NO') or not b.get('token_id') or not b.get('condition_id')
                or b.get('event_slug') != event.get('event_slug')
                or not event.get('capture_generation_id')
                or b.get('capture_generation_id') != event.get('capture_generation_id')
                or b.get('fetch_status') != 'ok'):
            reasons.append('BOOK_IDENTITY_MISSING')
        if not fresh(b.get('received_at_utc'), at, 180):
            reasons.append('BOOK_STALE')
        q = probabilities.get(label)
        p = None
        if q and number(q.get('yes_probability')):
            p = q['yes_probability'] if side == 'YES' else 1-q['yes_probability']
        else:
            reasons.append('BUCKET_MISSING')
        if side == 'NO':
            low = (q or {}).get('interval_c', {}).get('low')
            maximum = distribution.get('source_max_c')
            if not number(low) or not number(maximum) or low <= maximum:
                reasons.append('UPPER_BUCKET_NOT_PROVEN_UNREACHED')
            if not cooling_confirmed:
                reasons.append('PEAK_NOT_CONFIRMED')
        size = b.get('order_min_size'); entry = exit_now = None
        asks = b.get('asks_top')
        if number(size) and size > 0 and isinstance(asks, list):
            prices = [x.get('price') for x in asks if isinstance(x, dict)
                      and number(x.get('price')) and 0 < x['price'] < 1]
            if prices:
                size = max(size, math.ceil(1/min(prices)*1000)/1000)
            entry = fill(asks, size, True)
            exit_now = fill(b.get('bids_top'), size, False)
        if not entry or not entry['full'] or not 1 <= entry['net_usd'] <= 5:
            reasons.append('ENTRY_DEPTH_OR_SIZE_INVALID')
        edge = p-entry['net_usd']/size if entry and number(p) and number(size) and size > 0 else None
        if edge is None or edge < .08:
            reasons.append('NET_EDGE_INSUFFICIENT')
        result.append(dict(token_id=b.get('token_id'), condition_id=b.get('condition_id'),
                           bucket_label=label, side=side, probability=p, shares=size,
                           entry=entry, exit_now=exit_now, net_edge=edge,
                           blocking_reasons=reasons,
                           status='RESEARCH_PRICE_CANDIDATE' if not reasons else 'BLOCKED',
                           warnings=['UNCALIBRATED', 'NOT_FULL_ADMISSION_REPLAY',
                                     'SCENARIO_NOT_VERIFIED_MARKET_FEE'] +
                                    ([] if exit_now and exit_now['full'] else ['EXIT_DEPTH_MISSING']),
                           decision_influence=False, orders_sent=False,
                           financial_positions_created=False, promotion_ready=False))
    return result
