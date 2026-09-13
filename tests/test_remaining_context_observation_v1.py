from copy import deepcopy
import hashlib
import json
import pytest
from core.remaining_context_observation_v1 import apply


def fixture(station='LTFM'):
    raw=f'{station} 131020Z 01004KT CAVOK 22/17 Q1014'
    identity=hashlib.sha256(json.dumps({'raw':raw},sort_keys=True,separators=(',',':')).encode()).hexdigest()
    row=dict(station=station,local_date='2026-09-13',source='aviationweather_metar',
        temperature_c=22.,observation_utc='2026-09-13T10:20:00+00:00',
        received_at_utc='2026-09-13T10:26:21+00:00',raw_metar=raw,
        source_observation_id=identity,settlement_authorized=False)
    e=dict(icao=station,local_date='2026-09-13',weather=dict(
        current_observation=dict(row,temperature_c=21,observation_utc='2026-09-13T09:50:00+00:00'),
        running_daily_max_c=30,settlement_source_authority={'provider':'WU'},
        heating_inputs={'fields':{'wind_speed_knots':{'value':4,'observed_at_utc':'old'}}}))
    r=dict(input_mode='DIAGNOSTIC_OBSERVATION_JOIN',decision_influence=False,
        capture_generation_id='g',snapshot_sha256='s',generated_at_utc='2026-09-13T10:28:22+00:00',
        observation_overlay=[dict(station=station,local_date=e['local_date'],
        scope='OPERATIONAL_CURRENT_ONLY',settlement_authorized=False,observation=row)])
    c=dict(status='EVIDENCE_LOADED',capture_generation_id='g',source_report_sha256='c')
    kw=dict(passport_sha256='s',context_report_sha256='c',generation_id='g',as_of='2026-09-13T10:28:28+00:00')
    return e,r,c,kw


@pytest.mark.parametrize('station',['KAUS','KSEA','LTFM','LTAC','LFPB','CYYZ','MMMX','FACT','ZGSZ','SBGR'])
def test_all_ten_receive_bound_record_without_mutating_maximum_or_weather_clocks(station):
    e,r,c,kw=fixture(station);before=deepcopy(e)
    result,proof=apply(e,r,c,**kw)
    assert proof['status']=='FAST_CONTEXT_OBSERVATION'
    assert result['weather']['current_observation']['temperature_c']==22
    assert result['weather']['running_daily_max_c']==30
    assert result['weather']['settlement_source_authority']==e['weather']['settlement_source_authority']
    assert result['weather']['heating_inputs']['fields']['wind_speed_knots']==e['weather']['heating_inputs']['fields']['wind_speed_knots']
    assert e==before
    assert apply(result,r,c,**kw)[1]['reason']=='NOT_NEWER_THAN_PASSPORT'


@pytest.mark.parametrize('field,value',[
    ('temperature_c',23),('source_observation_id','bad'),('station','WRNG'),
    ('observation_utc','2026-09-13T10:21:00+00:00'),
    ('received_at_utc','2026-09-13T11:00:00+00:00'),
    ('local_date','2026-09-12'),('settlement_authorized',True),('source','nws_madis_latest')])
def test_mixed_or_unauthorized_records_never_replace_passport(field,value):
    e,r,c,kw=fixture();r['observation_overlay'][0]['observation'][field]=value
    result,proof=apply(e,r,c,**kw)
    assert result is e and proof['status']=='PASSPORT_OBSERVATION'


@pytest.mark.parametrize('change',['generation','passport_hash','context_hash','duplicate','future','stale','hko'])
def test_causal_and_identity_boundaries(change):
    e,r,c,kw=fixture()
    if change=='generation':r['capture_generation_id']='other'
    if change=='passport_hash':kw['passport_sha256']='other'
    if change=='context_hash':kw['context_report_sha256']='other'
    if change=='duplicate':r['observation_overlay']*=2
    if change=='future':r['generated_at_utc']='2026-09-14T10:20:00+00:00'
    if change=='stale':kw['as_of']='2026-09-13T10:51:00+00:00'
    if change=='hko':e['icao']='HKO'
    result,proof=apply(e,r,c,**kw)
    assert result is e and proof['status']=='PASSPORT_OBSERVATION'
