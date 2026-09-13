"""Explicit, bounded paper roster validation; station coverage is not admission."""
from core.research_airport_scope_v1 import ZONES


def validate(scope):
    stations = scope.get('active_stations') if isinstance(scope, dict) else None
    expected = scope.get('active_station_count', 10) if isinstance(scope, dict) else None
    if (not isinstance(scope, dict) or scope.get('schema_version') != 'paper_city_scope_v1'
            or scope.get('live_orders_allowed') is not False
            or not isinstance(stations, list) or not isinstance(expected, int)
            or isinstance(expected, bool) or not 1 <= expected <= len(ZONES)
            or len(stations) != expected
            or any(not isinstance(s, str) or s not in ZONES for s in stations)
            or len(set(stations)) != len(stations)):
        raise ValueError('INVALID_PAPER_CITY_COHORT')
    return list(stations)


def entry_metadata(scope):
    validate(scope)
    return {'scope_revision': scope.get('revision'),
            'scope_stations_at_entry': list(scope['active_stations'])}
