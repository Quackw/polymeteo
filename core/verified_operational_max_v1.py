"""Persistent operational maxima carrying replayable source evidence.

No scalar migration and no claim of complete-day or settlement authority.
"""
from copy import deepcopy
from core.raw_metar_binding_v1 import bind as bind_raw
from core.official_observation_binding_v1 import bind as bind_official


def validate(envelope, *, station, day, timezone_name, cutoff):
    try:
        if envelope.get('kind')=='raw_metar':
            return bind_raw(envelope['payload'],observation_id=envelope['observation_id'],
                received_at=envelope['received_at'],station=station,day=day,
                timezone_name=timezone_name,cutoff=cutoff)
        if envelope.get('kind')=='official':
            return bind_official(envelope['payload'],station=station,day=day,
                timezone=timezone_name,cutoff=cutoff)
    except (KeyError,TypeError,AttributeError):pass
    return {'status':'NO_EVIDENCE'}


def advance(previous, candidates, *, station, day, timezone_name, cutoff):
    prior=previous if isinstance(previous,dict) else {}
    retained=[]
    if prior.get('station')==station and prior.get('day')==day:
        retained=prior.get('evidence',[])
    best={};rejected=0
    for envelope in [*retained,*candidates]:
        if not isinstance(envelope,dict):rejected+=1;continue
        b=validate(envelope,station=station,day=day,timezone_name=timezone_name,cutoff=cutoff)
        if b.get('status')!='PROVEN':rejected+=1;continue
        key=(envelope['kind'],b.get('source'))
        if key not in best or b['temperature_c']>best[key][0]['temperature_c']:
            best[key]=(b,deepcopy(envelope))
    maximum=max((b['temperature_c'] for b,e in best.values()),default=None)
    return dict(schema_version='verified_operational_max_v1',station=station,day=day,
        maximum_c=maximum,evidence=[e for b,e in best.values()],
        bindings=[b for b,e in best.values()],rejected_count=rejected,
        observation_day_complete=False,settlement_authorized=False)
