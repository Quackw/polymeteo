import hashlib,json
from core.verified_operational_max_v1 import advance


def env(raw,receipt):
    return dict(kind='raw_metar',payload={'raw':raw,'source':'NOAA'},observation_id=hashlib.sha256(json.dumps({'raw':raw},sort_keys=True,separators=(',',':')).encode()).hexdigest(),received_at=receipt)

def run(prev,items,day='2026-09-11'):
    return advance(prev,items,station='KSEA',day=day,timezone_name='America/Los_Angeles',cutoff='2026-09-12T20:00:00Z')

def test_night_max_survives_restart_and_cooling():
    s=run(23,[env('KSEA 110853Z 18/11','2026-09-11T09:00:00Z')])
    s=json.loads(json.dumps(s))
    assert run(s,[env('KSEA 111953Z 15/11','2026-09-11T20:00:00Z')])['maximum_c']==18

def test_old_day_and_forged_retained_max_rejected():
    s=run(None,[env('KSEA 110653Z 23/11','2026-09-11T07:00:00Z')]);assert s['maximum_c'] is None
    s=run(None,[env('KSEA 110853Z 18/11','2026-09-11T09:00:00Z')]);s['maximum_c']=99
    assert run(s,[])['maximum_c']==18
    assert run(s,[],day='2026-09-12')['maximum_c'] is None

def test_corrupt_identity_rejected():
    e=env('KSEA 110853Z 18/11','2026-09-11T09:00:00Z');e['payload']['raw']='KSEA 110853Z 23/11'
    assert run(None,[e])['maximum_c'] is None
