"""A single immutable envelope for matching hourly and aligned forecasts.

Original UTF-8 bytes are retained so the aligned base receipt is verified, not
reconstructed after serialization. A new partial cycle never replaces a pair.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json

MAX_COMPONENT_BYTES = 4_000_000
MAX_PAIR_BYTES = 10_000_000


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _time(value):
    value = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if value.tzinfo is None:
        raise ValueError('pair_clock_without_timezone')
    return value.astimezone(timezone.utc)


def validate_components(direct_raw, aligned_raw, now):
    if any(not 0 < len(raw) <= MAX_COMPONENT_BYTES for raw in (direct_raw, aligned_raw)):
        raise ValueError('pair_component_size_limit')
    direct, aligned = json.loads(direct_raw), json.loads(aligned_raw)
    if direct.get('schema_version') != 'free_forecast_shadow_v1' or aligned.get('schema_version') != 'free_forecast_aligned_v1':
        raise ValueError('pair_component_schema')
    for item in (direct, aligned):
        if (item.get('status') != 'ok' or item.get('shadow_only') is not True
                or item.get('decision_influence') is not False or item.get('live_trading_allowed') is not False
                or item.get('errors')):
            raise ValueError('pair_component_not_complete_shadow')
        if _time(item['completed_at_utc']) > now:
            raise ValueError('pair_component_from_future')
        if not 0 <= (now-_time(item['cycle_utc'])).total_seconds() <= 86400:
            raise ValueError('pair_cycle_stale_or_future')
    if aligned.get('base_payload_sha256') != _sha(direct_raw):
        raise ValueError('pair_base_receipt_mismatch')
    if direct['cycle_utc'] != aligned['cycle_utc'] or direct.get('scope_sha256') != aligned.get('scope_sha256') or not direct.get('scope_sha256'):
        raise ValueError('pair_cycle_or_scope_mismatch')
    lead = direct.get('max_lead_hours')
    if (not isinstance(lead, int) or not 48 <= lead <= 72 or lead % 6
            or aligned.get('max_lead_hours') != lead
            or direct.get('field_count') != 3*(lead+1)
            or aligned.get('field_count') != 5*(lead//6+1)
            or aligned.get('sampling_hours') != 6):
        raise ValueError('pair_incomplete_horizon')
    for item, names in [(direct, {'gfs','icon','icon_eu'}), (aligned, {'ifs','aifs','gfs','icon','icon_eu'})]:
        if set(item.get('models', [])) != names or not item.get('rows'):
            raise ValueError('pair_models_or_rows_missing')
        if any(r.get('station') in {'ZSJN','ZHCC'} for r in item['rows']):
            raise ValueError('pair_paused_station')
    return direct, aligned


def pack(direct_raw, aligned_raw, now=None):
    now = _time(now) if now is not None else datetime.now(timezone.utc)
    direct, aligned = validate_components(direct_raw, aligned_raw, now)
    inputs = {name: {'sha256':_sha(raw),'body_utf8':raw.decode('utf-8')}
              for name,raw in [('direct',direct_raw),('aligned',aligned_raw)]}
    pair_id = _sha((inputs['direct']['sha256']+':'+inputs['aligned']['sha256']).encode())
    return dict(schema_version='free_forecast_pair_v1',status='ok',shadow_only=True,
                decision_influence=False,live_trading_allowed=False,
                paired_at_utc=now.isoformat(),cycle_utc=direct['cycle_utc'],
                scope_sha256=direct['scope_sha256'],pair_id=pair_id,inputs=inputs)


def unpack(raw, now=None):
    now = _time(now) if now is not None else datetime.now(timezone.utc)
    if not 0 < len(raw) <= MAX_PAIR_BYTES:
        raise ValueError('pair_envelope_size_limit')
    envelope = json.loads(raw)
    if (envelope.get('schema_version') != 'free_forecast_pair_v1' or envelope.get('status') != 'ok'
            or envelope.get('shadow_only') is not True or envelope.get('decision_influence') is not False
            or envelope.get('live_trading_allowed') is not False):
        raise ValueError('pair_envelope_contract')
    if _time(envelope['paired_at_utc']) > now:
        raise ValueError('pair_envelope_from_future')
    if set(envelope['inputs']) != {'direct','aligned'}:
        raise ValueError('pair_input_set')
    inputs = {name:item['body_utf8'].encode('utf-8') for name,item in envelope['inputs'].items()}
    if any(_sha(inputs[name]) != item['sha256'] for name,item in envelope['inputs'].items()):
        raise ValueError('pair_component_hash_mismatch')
    expected = pack(inputs['direct'],inputs['aligned'],now)
    if any(envelope.get(k) != expected[k] for k in ('pair_id','cycle_utc','scope_sha256')):
        raise ValueError('pair_envelope_identity')
    return inputs, envelope
