"""Source evidence for an upper-bucket NO; never a peak or entry verdict."""
import math
from core.noaa_intraday_receipt_v1 import replay


def evaluate(event, authority, receipt, *, as_of):
    """Recompute NOAA maximum from retained rows; reject mismatched events."""
    unavailable = dict(status='UNAVAILABLE', upper_bucket_above_source_max=None,
                       peak_confirmed=False, orders_sent=False)
    if not authority or authority.get('provider') != 'NOAA_WRH':
        return dict(unavailable, reason='SEPARATE_PROVIDER_REQUIRED')
    if any(event.get(k) != authority.get(a) for k, a in (
            ('icao', 'station'), ('local_date', 'local_date'),
            ('event_slug', 'event_slug'), ('market_unit', 'market_unit'))):
        return dict(unavailable, reason='EVENT_IDENTITY_MISMATCH')
    proof = replay(receipt or {}, authority, as_of=as_of)
    if proof['status'] != 'PROVEN_INTRADAY_TABLE':
        return dict(unavailable, reason=proof['reason'])
    book = (event.get('ladder_roles') or {}).get('higher_step_1_no') or {}
    low = (book.get('bucket_interval_c') or {}).get('low')
    if isinstance(low, bool) or not isinstance(low, (float, int)) or not math.isfinite(low):
        return dict(unavailable, reason='BUCKET_BOUNDARY_INVALID')
    # Equality is reached: only a strictly higher bucket passes this component.
    higher = low > proof['maximum_c']
    return dict(status='PROVEN_SOURCE_MAXIMUM', source_proof=proof,
                upper_bucket_above_source_max=higher,
                reason=None if higher else 'BUCKET_ALREADY_REACHED_OR_EXCEEDED',
                peak_confirmed=False, orders_sent=False)
