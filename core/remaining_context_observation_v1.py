"""Causal, shadow-only consumption of the existing fast diagnostic METAR join."""
from copy import deepcopy
from core.raw_metar_binding_v1 import bind
from core.remaining_heating_state_v1 import clock, number
from core.research_airport_scope_v1 import ZONES


def apply(event, report, context, *, passport_sha256, context_report_sha256, generation_id, as_of):
    def unchanged(reason):
        return event, dict(status='PASSPORT_OBSERVATION', reason=reason)

    station, day = event.get('icao'), event.get('local_date')
    now = clock(as_of)
    if station not in ZONES or station == 'HKO':
        return unchanged('STATION_EXCLUDED')
    if (context.get('status') != 'EVIDENCE_LOADED'
        or report.get('input_mode') != 'DIAGNOSTIC_OBSERVATION_JOIN'
        or report.get('decision_influence') is not False
        or not generation_id or report.get('capture_generation_id') != generation_id
        or report.get('snapshot_sha256') != passport_sha256
        or context.get('capture_generation_id') != generation_id
        or not context_report_sha256
        or context.get('source_report_sha256') != context_report_sha256):
        return unchanged('CONTEXT_PASSPORT_IDENTITY_MISMATCH')
    generated = clock(report.get('generated_at_utc'))
    if not now or not generated or not 0 <= (now-generated).total_seconds() <= 1200:
        return unchanged('CONTEXT_CLOCK_INVALID')
    matches = [r for r in report.get('observation_overlay', [])
               if r.get('station') == station and r.get('local_date') == day]
    if len(matches) != 1:
        return unchanged('NO_UNIQUE_FAST_OBSERVATION')
    envelope = matches[0]
    row = envelope.get('observation') or {}
    if (envelope.get('scope') != 'OPERATIONAL_CURRENT_ONLY'
        or envelope.get('settlement_authorized') is not False
        or row.get('settlement_authorized') is not False
        or row.get('source') != 'aviationweather_metar'
        or row.get('station') != station or row.get('local_date') != day):
        return unchanged('FAST_OBSERVATION_ROLE_INVALID')
    proof = bind({'raw': row.get('raw_metar')},
                 observation_id=row.get('source_observation_id'),
                 received_at=row.get('received_at_utc'), station=station, day=day,
                 timezone_name=ZONES[station], cutoff=as_of)
    observed = clock(row.get('observation_utc'))
    received = clock(row.get('received_at_utc'))
    if (proof['status'] != 'PROVEN' or not number(row.get('temperature_c'))
        or row['temperature_c'] != proof['temperature_c']
        or observed != clock(proof['observed_at'])
        or not 0 <= (now-observed).total_seconds() <= 1800
        or not received <= generated):
        return unchanged('FAST_OBSERVATION_BINDING_INVALID')
    old = (event.get('weather') or {}).get('current_observation') or {}
    prior_time = clock(old.get('observation_utc'))
    if prior_time and observed <= prior_time:
        return unchanged('NOT_NEWER_THAN_PASSPORT')
    result = deepcopy(event)
    weather = result.setdefault('weather', {})
    weather['current_observation'] = deepcopy(row)
    weather['current_temp_c'] = row['temperature_c']
    # Do not leave an older duplicated temperature beside the bound record.
    fields = weather.setdefault('heating_inputs', {}).setdefault('fields', {})
    fields['temperature_c'] = dict(value=row['temperature_c'], station=station,
        source=row['source'], observed_at_utc=row['observation_utc'],
        received_at_utc=row['received_at_utc'], source_observation_id=row['source_observation_id'])
    return result, dict(status='FAST_CONTEXT_OBSERVATION',
        previous_observation_utc=old.get('observation_utc'),
        observation_utc=row['observation_utc'], received_at_utc=row['received_at_utc'],
        source_observation_id=row['source_observation_id'],
        context_generated_at=report['generated_at_utc'], decision_influence=False,
        settlement_authorized=False)
