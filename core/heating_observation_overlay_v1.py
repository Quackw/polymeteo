"""Explicit diagnostic-only join; never rewrites the canonical passport/books."""
from copy import deepcopy
from core.current_airport_observation_v1 import airport_observation, newest
from core.heating_weather_inputs_v1 import normalize, clock
from core.research_airport_scope_v1 import ZONES


def apply(passport, sources, as_of):
    result = deepcopy(passport)
    evidence = []
    rows = sources.get('rows', []) + sources.get('context_rows', [])
    for event in result.get('events', []):
        station, day = event.get('icao'), event.get('local_date')
        if station not in ZONES or station == 'HKO':
            continue
        matches = [r for r in rows if r.get('station') == station and r.get('local_date') == day]
        if len(matches) != 1:
            continue
        fresh = airport_observation(matches[0], station, day, as_of, ZONES[station])
        if fresh is None or (clock(as_of)-clock(fresh['observation_utc'])).total_seconds() > 1800:
            continue
        weather = event.setdefault('weather', {})
        prior = weather.get('current_observation')
        chosen = newest([prior, fresh])
        if chosen is None or chosen is prior:
            continue
        weather['current_observation'] = chosen
        context = weather.setdefault('heating_inputs', {})
        context.setdefault('fields', {})['temperature_c'] = normalize(chosen, {}, station, as_of)['fields']['temperature_c']
        evidence.append(dict(station=station, local_date=day, observation=chosen,
                             scope='OPERATIONAL_CURRENT_ONLY', settlement_authorized=False))
    return result, evidence
