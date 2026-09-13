"""Reject only a scalar explicitly bound to a verified previous-local-day report."""
from datetime import date,timedelta
from math import isfinite
from core.verified_operational_max_v1 import validate


def rejection(origin, *, legacy_max, station, day, timezone_name, cutoff):
    if not isinstance(origin,dict) or origin.get('role')!='day_max_source_observation':return None
    scalar=origin.get('scalar_c');weather_scalar=origin.get('weather_scalar_c')
    if any(not isinstance(x,(int,float)) or isinstance(x,bool) or not isfinite(x) for x in (legacy_max,scalar,weather_scalar)):return None
    if legacy_max!=scalar or scalar!=weather_scalar:return None
    try:previous=(date.fromisoformat(day)-timedelta(days=1)).isoformat()
    except (TypeError,ValueError):return None
    envelope=origin.get('envelope');proof=validate(envelope,station=station,day=previous,timezone_name=timezone_name,cutoff=cutoff)
    if proof.get('status')!='PROVEN' or proof.get('temperature_c')!=scalar:return None
    return dict(status='REJECTED_PREVIOUS_LOCAL_DAY',station=station,target_day=day,
                scalar_c=scalar,proof=proof,envelope=envelope,settlement_authorized=False)
