"""Replayable current-day NOAA table evidence, never a final settlement.

Consumer replays retained provider data against the current exact event
authority. A producer's cached maximum or success boolean is not trusted.
"""
import hashlib
import json
from core.noaa_wrh_settlement_v1 import contract_policy, select_table, utc_time

VERSION = 'noaa_intraday_receipt_v1'


def authority_identity(authority):
    return {key: authority.get(key) for key in (
        'status', 'provider', 'station', 'local_date', 'market_unit',
        'station_timezone', 'event_slug', 'contract_hash', 'rule_excerpt',
        'resolution_source_url', 'resolution_table_or_field', 'bucket_rule')}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                    ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def create(raw, authority, *, request_time, received_time, http_status):
    if http_status != 200:
        raise ValueError('HTTP_SUCCESS_UNPROVEN')
    if not authority.get('event_slug') or not authority.get('contract_hash'):
        raise ValueError('EVENT_IDENTITY_MISSING')
    return dict(schema_version=VERSION, authority=dict(authority),
                authority_sha256=digest(authority_identity(authority)), raw=raw, raw_sha256=digest(raw),
                request_time=request_time, received_time=received_time,
                http_status=http_status, finalized=False, orders_sent=False)


def replay(receipt, authority, *, as_of, max_fetch_age_seconds=300,
           max_observation_age_seconds=1800):
    """Fail closed; a fresh HTTP response cannot rejuvenate an old row."""
    try:
        if receipt.get('schema_version') != VERSION:
            raise ValueError('SCHEMA_MISMATCH')
        if receipt.get('http_status') != 200:
            raise ValueError('HTTP_SUCCESS_UNPROVEN')
        if (receipt.get('authority_sha256') != digest(authority_identity(authority))
                or receipt.get('authority_sha256') != digest(authority_identity(receipt.get('authority') or {}))):
            raise ValueError('EVENT_AUTHORITY_CHANGED')
        if receipt.get('raw_sha256') != digest(receipt.get('raw')):
            raise ValueError('PAYLOAD_CHANGED')
        now = utc_time(as_of)
        requested = utc_time(receipt['request_time'])
        received = utc_time(receipt['received_time'])
        if not requested <= received <= now:
            raise ValueError('RECEIPT_CLOCK_INVALID')
        if (now - received).total_seconds() > max_fetch_age_seconds:
            raise ValueError('FETCH_STALE')
        policy = contract_policy(dict(station=authority['station'],
            market_date=authority['local_date'], market_temperature_unit=authority['market_unit'],
            station_timezone=authority['station_timezone'], event_source_authority=authority))
        if now.astimezone(policy['zone']).date() != policy['day']:
            raise ValueError('NOT_CURRENT_LOCAL_DAY')
        # Freeze the knowledge boundary at receipt, not at later replay time.
        table = select_table(receipt['raw'], policy, received.isoformat())
        if table['maximum'] is None:
            raise ValueError('TABLE_EMPTY')
        latest = max(t[0] for t in table['values'])
        age = (now - latest).total_seconds()
        if age > max_observation_age_seconds:
            raise ValueError('OBSERVATION_STALE')
        value = table['maximum']
        return dict(status='PROVEN_INTRADAY_TABLE', station=authority['station'],
            local_date=authority['local_date'], event_slug=authority['event_slug'],
            contract_hash=authority['contract_hash'], provider='NOAA_WRH',
            native_unit=policy['unit'], maximum_native=value,
            maximum_c=(value-32)*5/9 if policy['unit']=='F' else value,
            table='hourly_temp' if policy['hourly'] else 'temp',
            latest_observation_time=latest.isoformat(), observation_age_seconds=age,
            received_time=received.isoformat(), selected_count=table['selected_count'],
            source_payload_sha256=receipt['raw_sha256'], finalized=False,
            whole_day_complete=False, peak_confirmed=False, orders_sent=False)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        # Values and URLs are intentionally excluded from errors.
        return dict(status='UNAVAILABLE', reason=str(exc) if isinstance(exc, ValueError)
                    else 'RECEIPT_INCOMPLETE', finalized=False, orders_sent=False)
