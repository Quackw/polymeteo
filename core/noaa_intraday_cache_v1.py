"""Bounded retry policy around exact-event NOAA receipts; transport injected."""
from copy import deepcopy
from core.noaa_intraday_receipt_v1 import authority_identity, create, digest, replay
from core.noaa_wrh_settlement_v1 import contract_policy, select_table, utc_time


def refresh(previous, authority, *, now, fetch, retry_seconds=300):
    """fetch(policy) returns raw, HTTP status, receipt time. Never logs URLs."""
    key = digest(authority_identity(authority))
    state = deepcopy(previous) if isinstance(previous, dict) and previous.get('key') == key else {'key': key}
    at = utc_time(now)
    policy = contract_policy(dict(station=authority['station'], market_date=authority['local_date'],
        market_temperature_unit=authority['market_unit'], station_timezone=authority['station_timezone'],
        event_source_authority=authority))
    if at.astimezone(policy['zone']).date() != policy['day']:
        return state, dict(status='UNAVAILABLE', reason='NOT_CURRENT_LOCAL_DAY', requested=False)
    attempted = state.get('last_attempt_at')
    due = not attempted or (at - utc_time(attempted)).total_seconds() >= retry_seconds
    requested = False
    if due:
        requested = True
        state['last_attempt_at'] = now
        try:
            raw, status, received = fetch(policy)
            if not at <= utc_time(received):
                raise ValueError('RECEIPT_CLOCK_INVALID')
            new = create(raw, authority, request_time=now, received_time=received, http_status=status)
            # Reject wrong station/units/table payloads before replacing good evidence.
            # A valid but stale or empty table is retained truthfully, never relabelled live.
            select_table(raw, policy, received)
            state['receipt'] = new
            state['last_success_at'] = received
            state['last_attempt_status'] = 'SUCCESS'
            state.pop('last_error', None)
            now = received
        except Exception as exc:
            state['last_attempt_status'] = 'ERROR'
            state['last_error'] = dict(at=now, type=type(exc).__name__, http_status=getattr(exc, 'code', None))
    result = replay(state.get('receipt') or {}, authority, as_of=now)
    result.update(requested=requested, last_attempt_status=state.get('last_attempt_status'),
                  last_success_at=state.get('last_success_at'), last_error=state.get('last_error'))
    return state, result
