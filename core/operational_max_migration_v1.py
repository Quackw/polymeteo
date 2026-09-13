"""Explicit migration uncertainty around verified operational evidence."""
from math import isfinite
from core.verified_operational_max_v1 import advance
from core.legacy_max_origin_v1 import rejection


def migrate(previous, candidates, *, legacy_max, station, day, timezone_name, cutoff, legacy_origin=None):
    result=advance(previous,candidates,station=station,day=day,timezone_name=timezone_name,cutoff=cutoff)
    old=previous if isinstance(previous,dict) else {}
    unresolved=old.get('quarantined_legacy_max_c') if old.get('station')==station and old.get('day')==day else None
    rejected=rejection(legacy_origin,legacy_max=legacy_max,station=station,day=day,timezone_name=timezone_name,cutoff=cutoff)
    if rejected and unresolved==rejected["scalar_c"]:unresolved=None
    legacy_value=None if rejected else legacy_max
    for value in (legacy_value,unresolved):
        if isinstance(value,(int,float)) and not isinstance(value,bool) and isfinite(value):
            unresolved=max(unresolved,value) if unresolved is not None else value
    maximum=result['maximum_c']
    blocked=unresolved is not None and (maximum is None or maximum<unresolved)
    result["legacy_origin_rejection"]=rejected
    result.update(quarantined_legacy_max_c=unresolved if blocked else None,
        migration_status='UNRESOLVED_PRIOR_MAXIMUM' if blocked else 'VERIFIED_OBSERVATIONS_ONLY',
        decision_data_valid=maximum is not None and not blocked)
    return result
