import copy
from pathlib import Path
import pytest
from core.noaa_intraday_receipt_v1 import create
from core.paper_no_source_gate_v1 import evaluate


def fixture():
    authority = dict(status='PROVEN', provider='NOAA_WRH', station='KAUS',
        local_date='2026-09-12', market_unit='F', station_timezone='America/Chicago',
        event_slug='austin-day', contract_hash='abc',
        rule_excerpt=(Path(__file__).parent/'fixtures/noaa_wrh_settlement_v1/rule.txt').read_text())
    raw = dict(SUMMARY={'RESPONSE_CODE':1}, UNITS={'air_temp':'Fahrenheit'},
        STATION=[dict(STID='KAUS', TIMEZONE='America/Chicago', SHORTNAME='ASOS/AWOS',
            OBSERVATIONS=dict(date_time=['2026-09-12T16:53:00Z'], air_temp_set_1=[84.5]))])
    receipt = create(raw, authority, request_time='2026-09-12T17:00:00Z',
                     received_time='2026-09-12T17:00:01Z', http_status=200)
    event = dict(icao='KAUS', local_date='2026-09-12', market_unit='F', event_slug='austin-day',
        ladder_roles={'higher_step_1_no':{'bucket_interval_c':{'low':30}}})
    return event, authority, receipt


def test_native_rounded_source_max_replaces_unrelated_operational_role():
    e,a,r = fixture()
    e['weather'] = {'official_history_running_daily_max_c':99,
                    'settlement_source_authority':{'running_daily_max_role':'METAR'}}
    result = evaluate(e,a,r,as_of='2026-09-12T17:01:00Z')
    assert result['upper_bucket_above_source_max'] is True
    assert result['source_proof']['maximum_native'] == 85
    assert result['peak_confirmed'] is False and result['orders_sent'] is False


@pytest.mark.parametrize('low',[(85-32)*5/9,29,False,None,float('nan')])
def test_reached_or_invalid_bucket_cannot_pass(low):
    e,a,r = fixture(); e['ladder_roles']['higher_step_1_no']['bucket_interval_c']['low']=low
    assert evaluate(e,a,r,as_of='2026-09-12T17:01:00Z')['upper_bucket_above_source_max'] is not True


@pytest.mark.parametrize('field,value',[('icao','KSEA'),('local_date','2026-09-13'),
    ('market_unit','C'),('event_slug','other')])
def test_receipt_cannot_move_to_another_event(field,value):
    e,a,r=fixture(); e[field]=value
    assert evaluate(e,a,r,as_of='2026-09-12T17:01:00Z')['reason']=='EVENT_IDENTITY_MISMATCH'


def test_cached_max_and_fresh_api_status_are_not_sufficient():
    e,a,r=fixture()
    assert evaluate(e,a,{'status':'SUCCESS','maximum_c':1},as_of='2026-09-12T17:01:00Z')['status']=='UNAVAILABLE'
    assert evaluate(e,a,r,as_of='2026-09-12T17:06:00Z')['reason']=='FETCH_STALE'
    r=copy.deepcopy(r);r['raw']['STATION'][0]['OBSERVATIONS']['air_temp_set_1'][0]=1
    assert evaluate(e,a,r,as_of='2026-09-12T17:01:00Z')['reason']=='PAYLOAD_CHANGED'


def test_hko_cannot_use_noaa_proof():
    e,a,r=fixture();a['provider']='HKO'
    assert evaluate(e,a,r,as_of='2026-09-12T17:01:00Z')['reason']=='SEPARATE_PROVIDER_REQUIRED'
