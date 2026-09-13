"""Source-specific causal daily maxima; no implicit settlement authority."""
from datetime import datetime
from math import isfinite
from zoneinfo import ZoneInfo


def update_max(previous, observation, *, station, day, timezone, decision_at,
               required_settlement_source):
    """Keep provenance with maxima. Rejected inputs cannot seed either lane.

    Callers must supply explicit verified settlement eligibility; source names
    alone grant nothing. Corrections require a separate authority workflow.
    """
    def clock(value):
        t = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if t.tzinfo is None:
            raise ValueError('naive clock')
        return t
    def valid(row):
        try:
            obs, received, cutoff = map(clock, (row['observed_at'], row['received_at'], decision_at))
            value = row['temperature_c']
            return (row['station'] == station and row['source']
                    and obs.astimezone(ZoneInfo(timezone)).date().isoformat() == day
                    and obs <= received <= cutoff and isinstance(value, (int, float))
                    and not isinstance(value, bool) and isfinite(value))
        except (KeyError, TypeError, ValueError, AttributeError):
            return False
    retained = {k: dict(v) for k, v in (previous or {}).items()
                if isinstance(v, dict) and valid(v) and k == v['source']}
    accepted = valid(observation)
    if accepted:
        key = observation['source']
        if key not in retained or observation['temperature_c'] > retained[key]['temperature_c']:
            retained[key] = dict(observation)
    settlement = retained.get(required_settlement_source)
    if settlement and settlement.get('settlement_eligible') is not True:
        settlement = None
    return {'by_source': retained, 'accepted': bool(accepted),
            'settlement_floor_c': None if settlement is None else settlement['temperature_c']}
