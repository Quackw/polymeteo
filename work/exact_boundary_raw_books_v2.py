"""Project an existing raw ladder snapshot without recalculating probabilities."""
import json

from core.exact_boundary_final_probability_v2 import numeric

RAW_SCHEMA = 'temperature_ladder_books_latest_v2'
QUOTE_FIELDS = ('token_id', 'condition_id', 'market_slug', 'event_slug', 'bucket_label',
    'bucket_interval_c', 'side', 'best_bid', 'best_ask', 'book_hash', 'captured_at_utc',
    'capture_generation_id', 'fetch_status', 'asks_top', 'bids_top')


def normalize_raw_books(payload, *, station, market_date):
    """A narrow view for one station-day; callers hash and retain original bytes."""
    if payload.get('schema_version') != RAW_SCHEMA:
        return payload
    rows = [r for r in payload['rows'] if r.get('icao') == station and r.get('local_date') == market_date]
    generation = payload.get('capture_generation_id')
    if not rows or not generation or any(r.get('capture_generation_id') != generation for r in rows):
        raise ValueError('raw rows absent or generation mismatch')
    slugs = {r.get('event_slug') for r in rows}
    if len(slugs) != 1 or not next(iter(slugs)):
        raise ValueError('raw event ambiguous')
    contracts = [r['weather_facts']['market_source_contract_v10'] for r in rows]
    for c in contracts:
        if (c.get('date_aligned') is not True or c.get('market_station') != station
                or c.get('settlement_station') != station or not numeric(c.get('market_reference_max_c'))):
            raise ValueError('raw weather identity or floor unproven')
    floors = {c['market_reference_max_c'] for c in contracts}
    proofs = [c.get('wu_intraday_settlement_station_observation') or {} for c in contracts]
    if len(floors) != 1 or len({json.dumps(p, sort_keys=True) for p in proofs}) != 1:
        raise ValueError('raw weather evidence differs across rows')
    quotes = []
    for row in rows:
        q = {k: row.get(k) for k in QUOTE_FIELDS}
        q['present'] = True
        try:
            minimum = row.get('order_min_size')
            q['order_min_size'] = float(minimum) if not isinstance(minimum, bool) else None
        except (ValueError, TypeError):
            q['order_min_size'] = None
        if (row.get('book_asset_id') != row.get('token_id') or row.get('book_market') != row.get('condition_id')
                or row.get('event_source_contract_match_status') != 'EXACT_MATCH'):
            q['fetch_status'] = 'IDENTITY_UNPROVEN'
        quotes.append(q)
    event = dict(icao=station, local_date=market_date, event_slug=next(iter(slugs)), capture_generation_id=generation,
        market_ladder=quotes,
        weather=dict(market_station=station, settlement_station=station,
                     wu_intraday_settlement_station_observation=proofs[0]),
        # Only the already observed floor, not a newly computed probability surface.
        probability_surface=dict(conditioning_floor_c=next(iter(floors))))
    return dict(schema_version=RAW_SCHEMA, capture_generation_id=generation, events=[event])
