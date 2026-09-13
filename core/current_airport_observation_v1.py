"""Validated operational METAR records; never grants settlement authority."""
import hashlib
import json
from datetime import datetime, timezone
from core.raw_metar_binding_v1 import bind
from core.heating_weather_inputs_v1 import clock, metar_fields


def airport_observation(envelope, station, day, as_of, timezone_name):
    if not isinstance(envelope, dict) or envelope.get('station') != station or envelope.get('local_date') != day:
        return None
    row = envelope.get('airport_context') or {}
    if not row and isinstance(envelope.get('awc'), dict):
        row = dict(envelope['awc'], station=station,
                   temperature_c=envelope['awc'].get('temp_c'),
                   received_at_utc=envelope.get('captured_at_utc'))
        if isinstance(row.get('observation_utc'), (int, float)) and not isinstance(row.get('observation_utc'), bool):
            try:
                row['observation_utc'] = datetime.fromtimestamp(row['observation_utc'], timezone.utc).isoformat()
            except (ValueError, OverflowError, OSError):
                return None
    if row.get('station') != station or row.get('source') != 'aviationweather_metar':
        return None
    raw = ' '.join(str(row.get('raw_observation') or '').split())
    for prefix in ('METAR ', 'SPECI '):
        if raw.startswith(prefix):
            raw = raw[len(prefix):]
            break
    ident = hashlib.sha256(json.dumps({'raw': raw}, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    proof = bind({'raw': raw}, observation_id=ident, received_at=row.get('received_at_utc'),
                 station=station, day=day, timezone_name=timezone_name, cutoff=as_of)
    if proof['status'] != 'PROVEN':
        return None
    # A successful request or the parent file clock cannot validate mixed fields.
    value = row.get('temperature_c')
    if isinstance(value, bool) or value != proof['temperature_c'] or clock(row.get('observation_utc')) != clock(proof['observed_at']):
        return None
    return dict(station=station, local_date=day, source='aviationweather_metar',
                observation_utc=proof['observed_at'], received_at_utc=proof['received_at'],
                temperature_c=value, source_observation_id=ident,
                raw_metar=raw, observation_clock_basis='raw_metar', settlement_authorized=False,
                **metar_fields(row))


def precise_metar_value(metar, state, station, day, captured, timezone_name, fallback):
    """Use the T group only when it is bound to the same proven source report."""
    proof = bind(metar, observation_id=state.get('last_good_metar_observation_id'),
                 received_at=state.get('last_good_metar_first_seen_at'), station=station,
                 day=day, timezone_name=timezone_name, cutoff=captured)
    if proof['status'] == 'PROVEN' and metar.get('temp_c_precise') == proof['temperature_c']:
        return proof['temperature_c']
    return fallback


def newest(records):
    rows = [r for r in records if r is not None]
    if not rows:
        return None
    at = max(clock(r['observation_utc']) for r in rows)
    rows = [r for r in rows if clock(r['observation_utc']) == at]
    if len({r['temperature_c'] for r in rows}) != 1:
        return None
    # Preserve earliest receipt for identical observations, not the last poll.
    return min(rows, key=lambda r: clock(r['received_at_utc']))
