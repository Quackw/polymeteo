import copy
from pathlib import Path
import pytest
from core.noaa_intraday_receipt_v1 import create,replay
RULE=(Path(__file__).parent/'fixtures/noaa_wrh_settlement_v1/rule.txt').read_text()

def fixture(unit='F'):
 a=dict(status='PROVEN',provider='NOAA_WRH',station='KAUS',local_date='2026-09-12',market_unit=unit,station_timezone='America/Chicago',event_slug='austin-day',contract_hash='abc',rule_excerpt=RULE)
 raw=dict(SUMMARY={'RESPONSE_CODE':1},UNITS={'air_temp':'Fahrenheit' if unit=='F' else 'Celsius'},STATION=[dict(STID='KAUS',TIMEZONE='America/Chicago',SHORTNAME='ASOS/AWOS',OBSERVATIONS=dict(date_time=['2026-09-12T16:53:00Z','2026-09-12T17:53:00Z'],air_temp_set_1=[84.5,100]))])
 return a,raw

def receipt(a,raw):return create(raw,a,request_time='2026-09-12T17:00:00Z',received_time='2026-09-12T17:00:01Z',http_status=200)
def test_native_rounding_and_no_lookahead():
 a,raw=fixture();r=replay(receipt(a,raw),a,as_of='2026-09-12T17:01:00Z')
 assert r['status']=='PROVEN_INTRADAY_TABLE';assert r['maximum_native']==85
 assert r['maximum_c']==pytest.approx((85-32)*5/9)
 assert r['selected_count']==1 and r['finalized'] is False and r['whole_day_complete'] is False
 assert r['peak_confirmed'] is False
@pytest.mark.parametrize('field,value',[('station','KSEA'),('local_date','2026-09-13'),('market_unit','C'),('contract_hash','new'),('event_slug','other'),('provider','WU')])
def test_other_event_authority_rejected(field,value):
 a,raw=fixture();r=receipt(a,raw);changed=copy.deepcopy(a);changed[field]=value
 assert replay(r,changed,as_of='2026-09-12T17:01:00Z')['status']=='UNAVAILABLE'
def test_changed_raw_rejected():
 a,raw=fixture();r=receipt(a,raw);raw['STATION'][0]['OBSERVATIONS']['air_temp_set_1'][0]=90
 assert replay(r,a,as_of='2026-09-12T17:01:00Z')['reason']=='PAYLOAD_CHANGED'
@pytest.mark.parametrize('mutation',[lambda raw:raw['STATION'][0].update(STID='KSEA'),lambda raw:raw['UNITS'].update(air_temp='Celsius'),lambda raw:raw['SUMMARY'].update(RESPONSE_CODE=2)])
def test_even_rehashed_wrong_provider_payload_rejected(mutation):
 a,raw=fixture();mutation(raw);assert replay(receipt(a,raw),a,as_of='2026-09-12T17:01:00Z')['status']=='UNAVAILABLE'
def test_fresh_fetch_cannot_refresh_old_observation():
 a,raw=fixture();raw['STATION'][0]['OBSERVATIONS']['date_time']=['2026-09-12T15:53:00Z','2026-09-12T17:53:00Z']
 assert replay(receipt(a,raw),a,as_of='2026-09-12T17:01:00Z')['reason']=='OBSERVATION_STALE'
def test_stale_receipt_and_future_receipt_rejected():
 a,raw=fixture();r=receipt(a,raw)
 assert replay(r,a,as_of='2026-09-12T17:06:00Z')['reason']=='FETCH_STALE'
 assert replay(r,a,as_of='2026-09-12T16:59:00Z')['reason']=='RECEIPT_CLOCK_INVALID'
def test_refetch_of_unchanged_contract_does_not_invalidate_weather_cache():
 a,raw=fixture();r=receipt(a,raw);a['contract_fetched_at_utc']='2026-09-12T17:00:30Z'
 assert replay(r,a,as_of='2026-09-12T17:01:00Z')['status']=='PROVEN_INTRADAY_TABLE'
