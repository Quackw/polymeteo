import hashlib,json
from core.raw_metar_binding_v1 import bind

def run(raw,day='2026-09-11',received='2026-09-11T11:00:00Z'):
    h=hashlib.sha256(json.dumps({'raw':raw},sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return bind({'raw':raw,'temp_c':99,'obs_dt':'2026-09-11T11:00:00Z'},observation_id=h,received_at=received,station='KSEA',day=day,timezone_name='America/Los_Angeles',cutoff=received)

def test_exact_clock_and_temperature_from_raw():
    r=run('KSEA 111053Z 15005KT 10SM 12/09 A3001 RMK T01170089')
    assert r['temperature_c']==11.7 and r['observed_at']=='2026-09-11T10:53:00+00:00'

def test_yesterday_night_rejected():
    assert run('KSEA 110653Z 14/11')['status']=='NO_EVIDENCE'

def test_today_night_preserved():
    assert run('KSEA 110853Z 18/11')['temperature_c']==18

def test_month_boundary():
    r=run('KSEA 312353Z 18/11',day='2026-08-31',received='2026-09-01T00:01:00Z')
    assert r['status']=='PROVEN'
