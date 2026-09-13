import copy
import importlib.util
import json
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit
import pytest
from core.noaa_wrh_settlement_v1 import contract_policy, select_table, hourly_row

BASE=Path(__file__).resolve().parents[1]/'outputs/resolve_repair_20260909'
FIXTURE=Path(__file__).resolve().parent/'fixtures/noaa_wrh_settlement_v1'
RULE=(FIXTURE/'rule.txt').read_text()

def request(day='2026-09-08',unit='F'):
    return dict(station='KATL',market_date=day,source_kind='noaa_wrh_timeseries',
                market_temperature_unit=unit,station_timezone='America/New_York',
                event_source_authority=dict(status='PROVEN',provider='NOAA_WRH',station='KATL',local_date=day,
                    market_unit=unit,rule_excerpt=RULE,contract_hash='test-hash',event_slug='test'))

def payload(times,temps,**obs):
    return dict(SUMMARY={'RESPONSE_CODE':1},UNITS={'air_temp':'Fahrenheit'},STATION=[dict(STID='KATL',
        TIMEZONE='America/New_York',SHORTNAME='ASOS/AWOS',OBSERVATIONS=dict(date_time=times,air_temp_set_1=temps,**obs))])

@pytest.mark.parametrize('day,start,end',[
    ('2026-09-08','202609080400','202609100359'),
    ('2026-03-08','202603080500','202603100359'),
    ('2026-11-01','202611010400','202611030459')])
def test_local_query_bounds_and_dst(day,start,end):
    p=contract_policy(request(day));assert p['start'].strftime('%Y%m%d%H%M')==start;assert p['end'].strftime('%Y%m%d%H%M')==end

def test_et_deadline_dst():
    p=contract_policy(request('2026-11-01'));assert p['deadline'].astimezone(timezone.utc).isoformat()=='2026-11-03T04:59:00+00:00'

def test_round_native_f_and_ignore_nonhourly_peak():
    raw=payload(['2026-09-08T12:51:00-04:00','2026-09-08T12:55:00-04:00','2026-09-08T13:51:00-04:00','2026-09-09T00:51:00-04:00'],
                [84.5,99,84.4,70],sea_level_pressure_set_1=[1010,None,1010,1010],metar_set_1=[None,None,None,None])
    r=select_table(raw,contract_policy(request()),'2026-09-09T10:00:00Z');assert r['maximum']==85;assert r['selected_count']==2;assert r['first_next_day'] is not None

@pytest.mark.parametrize('metar,accepted',[('KATL 081215Z',True),('METAR KATL 081215Z',False),('OTHER 081215Z',False),(None,False)])
def test_noaa_speci_table_branch(metar,accepted):
    row=payload(['2026-09-08T12:15:00-04:00'],[80],sea_level_pressure_set_1=[None],metar_set_1=[metar])['STATION'][0]
    assert hourly_row(row,0,datetime(2026,9,8,12,15),'KATL',requested_hours=48)==accepted

def test_last_local_hour_included_next_day_excluded_from_max():
    r=select_table(payload(['2026-09-08T23:55:00-04:00','2026-09-09T00:55:00-04:00'],[80,100]),contract_policy(request()),'2026-09-09T10:00:00Z')
    assert r['maximum']==80;assert r['first_next_day'] is not None

@pytest.mark.parametrize('change,reason',[
    (lambda r:r['SUMMARY'].update(RESPONSE_CODE=2),'success'),
    (lambda r:r['STATION'][0].update(STID='KORD'),'identity'),
    (lambda r:r['STATION'][0].update(TIMEZONE='UTC'),'timezone'),
    (lambda r:r['UNITS'].update(air_temp='Celsius'),'unit'),
    (lambda r:r['STATION'][0]['OBSERVATIONS'].update(air_temp_set_1=[]),'arrays'),
    (lambda r:r['STATION'][0]['OBSERVATIONS'].update(sea_level_pressure_set_1=[]),'metadata'),
])
def test_fail_closed(change,reason):
    raw=payload(['2026-09-08T12:55:00-04:00'],[80]);change(raw)
    with pytest.raises(ValueError,match=reason):select_table(raw,contract_policy(request()),'2026-09-09T10:00:00Z')

def test_unknown_rule_blocks():
    r=request();r['event_source_authority'].pop('rule_excerpt')
    with pytest.raises(ValueError):contract_policy(r)

def test_all_data_metric_rule_rounds_negative_half_as_js():
    r=request(unit='C');r['event_source_authority']['rule_excerpt']=RULE.replace('This market will resolve off of the Hourly Data provided using the "Show Hourly Data" button.','')
    raw=payload(['2026-09-08T12:20:00-04:00'],[-2.5]);raw['UNITS']['air_temp']='Celsius'
    assert select_table(raw,contract_policy(r),'2026-09-09T10:00:00Z')['maximum']==-2

@pytest.fixture
def collector():
    from work import build_official_weather_closeouts
    return build_official_weather_closeouts

class Response:
    def __init__(self,data):self.data=data
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def read(self):return self.data

def opener_for(raw,queries):
    def opener(req,timeout):
        url=req.full_url
        if 'apiKey.js' in url:return Response(b"var mesoToken='test-token';")
        queries.append(parse_qs(urlsplit(url).query));return Response(json.dumps(raw).encode())
    return opener

def test_real_noaa_fixture_native_and_hourly(collector):
    raw=json.loads((FIXTURE/'katl_20260908.json').read_text());q=[]
    result=collector.collect_noaa(request(),collected_at='2026-09-09T16:16:00Z',opener=opener_for(raw,q))
    assert result['official_daily_max_native']==88;assert result['source_finalized'];assert result['source_detail']['observations']==24
    assert q[0]['start']==['202609080400'];assert q[0]['units']==['temp|F,speed|mph,english']

def test_deadline_finalizes_without_next_day(collector):
    raw=payload(['2026-09-08T12:55:00-04:00'],[80]);op=opener_for(raw,[])
    before=collector.collect_noaa(request(),collected_at='2026-09-10T03:58:59Z',opener=op)
    after=collector.collect_noaa(request(),collected_at='2026-09-10T03:59:00Z',opener=op)
    assert before['status']=='PARTIAL';assert after['status']=='PROVEN'

def test_fallback_only_on_confirmed_empty_and_deadline(collector,monkeypatch):
    from types import SimpleNamespace
    calls=[]
    def fallback(*args,**kwargs):
        calls.append(1);return dict(status='PROVEN',value_c=30,value_market_unit=86,source_url='https://api.weather.com/test',source_observed_at='2026-09-08T23:00:00Z',source_payload_sha256='wu-proof')
    monkeypatch.setattr(collector,'collect_wu_web_history_observations',fallback)
    op=opener_for(payload([],[]),[]);kw=dict(opener=op,wu_source=SimpleNamespace(WU_HISTORY_API_KEY='test'),wu_web_opener=op)
    before=collector.collect_noaa(request(),collected_at='2026-09-10T03:58:59Z',**kw);assert not calls
    after=collector.collect_noaa(request(),collected_at='2026-09-10T03:59:00Z',**kw);assert calls==[1];assert after['settlement_fallback']=='NOAA_WRH_TO_WU'
    assert after['official_daily_max_native']==86

def test_api_failure_never_fallback_or_leak(collector,monkeypatch):
    from urllib.error import HTTPError
    def fail(*a,**kw):raise HTTPError('https://example.com?token=SECRET',403,'Forbidden',None,None)
    monkeypatch.setattr(collector,'collect_wu_web_history_observations',lambda *a,**k:pytest.fail('fallback'))
    result=collector.collect_noaa(request(),collected_at='2026-09-10T04:00:00Z',opener=fail)
    assert result['source_finalized'] is False;assert 'SECRET' not in json.dumps(result)

def test_no_data_never_fabricates_lowest_bucket_temperature(collector,monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(collector,'collect_wu_web_history_observations',lambda *a,**k:dict(status='NO_EVIDENCE',reason='wu_web_history_station_day_empty'))
    result=collector.collect_noaa(request(),collected_at='2026-09-10T04:00:00Z',opener=opener_for(payload([],[]),[]),wu_source=SimpleNamespace(WU_HISTORY_API_KEY='test'),wu_web_opener=lambda:None)
    assert result['status']=='NO_EVIDENCE';assert result['official_daily_max_c'] is None

def test_future_next_day_record_cannot_finalize_early(collector):
    raw=payload(['2026-09-08T23:55:00-04:00','2026-09-09T00:55:00-04:00'],[80,100])
    result=collector.collect_noaa(request(),collected_at='2026-09-09T04:10:00Z',opener=opener_for(raw,[]))
    assert result['status']=='PARTIAL';assert result['official_daily_max_native']==80


def test_noaa_available_at_deadline_has_priority_over_wu(collector,monkeypatch):
    monkeypatch.setattr(collector,'collect_wu_web_history_observations',lambda *a,**k:pytest.fail('WU must not replace existing NOAA'))
    result=collector.collect_noaa(request(),collected_at='2026-09-10T04:10:00Z',opener=opener_for(payload(['2026-09-08T12:55:00-04:00'],[80]),[]),wu_source=object(),wu_web_opener=lambda:None)
    assert result['source_finalized'];assert result['official_daily_max_native']==80;assert 'settlement_fallback' not in result

def test_real_empty_noaa_shape_can_reach_deadline_fallback(collector,monkeypatch):
    from types import SimpleNamespace
    raw=json.loads((FIXTURE/'empty.json').read_text())
    monkeypatch.setattr(collector,'collect_wu_web_history_observations',lambda *a,**k:dict(status='PROVEN',value_c=30,value_market_unit=86,source_url='https://api.weather.com/test',source_observed_at='2026-09-08T23:00:00Z',source_payload_sha256='wu-proof'))
    result=collector.collect_noaa(request(),collected_at='2026-09-10T04:10:00Z',opener=opener_for(raw,[]),wu_source=SimpleNamespace(WU_HISTORY_API_KEY='test'),wu_web_opener=lambda:None)
    assert result['status']=='PROVEN';assert result['settlement_fallback']=='NOAA_WRH_TO_WU'
