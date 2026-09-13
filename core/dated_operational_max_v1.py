"""Rebuild operational maxima from dated observations, never legacy scalar maxima.

This does not grant settlement authority or incorporate provider corrections.
"""
from core.source_day_max_guard_v1 import update_max


def advance(previous, contract, *, station, day, timezone, cutoff):
    context = contract.get('aviation_context') or {}
    observation = dict(station=context.get('station'), source=context.get('source'),
        temperature_c=context.get('raw_current_temp_c',context.get('current_temp_c')),
        observed_at=context.get('observation_utc'),
        received_at=context.get('source_first_seen_at_utc'), settlement_eligible=False)
    # A scalar persisted by the old collector is deliberately not a seed.
    legacy = previous if isinstance(previous, (int, float)) else None
    previous = previous if isinstance(previous,dict) else {}
    same_day = previous.get("station") == station and previous.get("day") == day
    quarantined = previous.get("quarantined_legacy_max_c") if same_day else legacy
    result=update_max(previous.get('by_source',{}),observation,station=station,day=day,
        timezone=timezone,decision_at=cutoff,required_settlement_source='UNAUTHORIZED')
    values=[r['temperature_c'] for r in result['by_source'].values()]
    return dict(schema_version='dated_operational_max_v1',station=station,day=day,
        quarantined_legacy_max_c=quarantined,
        observation_day_complete=False,
        migration_status='UNVERIFIED_LEGACY_QUARANTINED' if quarantined is not None else 'PARTIAL_OBSERVATIONS_ONLY',
        by_source=result['by_source'],
        maximum_c=max(values) if values else None,accepted=result['accepted'],
        settlement_authorized=False)
