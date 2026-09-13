from copy import deepcopy
from datetime import datetime,timedelta,timezone
import hashlib
import json
from pathlib import Path

import pytest

from core.causal_weather_cases_v1 import extract_cases
from core.free_forecast_pair_v1 import pack
from core.free_market_model_v2 import fingerprint as native_fingerprint
from core.native_intraday_inputs_v1 import (case_id,forecast_fields,interpolate,make_case,observation_projection,prepare)
from test_intraday_source_analog_snapshot_v1 import bundle

ROOT=Path(__file__).resolve().parents[1]


def policy():return json.loads((ROOT/'config/native_intraday_collection_v1.json').read_bytes())


def curve(kind='direct',start_hour=6):
    base=datetime(2026,9,8,tzinfo=timezone.utc);step=1 if kind=='direct' else 6
    points=[dict(valid_at_utc=(base+timedelta(hours=h)).isoformat(),received_at_utc='2026-09-08T13:00:00Z',temperature_c=float(h)) for h in range(start_hour,24,step)]
    row=dict(station='TEST',local_date='2026-09-08',timezone='UTC',model='gfs' if kind=='direct' else 'ifs',
        cycle_utc='2026-09-07T18:00:00Z',curve=points,point_count=len(points),available_at_utc='2026-09-08T13:00:00Z',
        sampled_tmax_c=max(p['temperature_c'] for p in points))
    row['hourly_day_complete' if kind=='direct' else 'sampling_day_complete']=start_hour==0
    product=dict(cycle_utc=row['cycle_utc'],completed_at_utc='2026-09-08T13:00:01Z',rows=[row])
    return row,product


def fields(row=None,product=None,kind='direct',at='2026-09-08T14:06:00Z',observation='2026-09-08T14:00:00Z'):
    if row is None:row,product=curve(kind)
    return forecast_fields(row,product,kind,dict(tz='UTC'),'2026-09-08',at,observation)


def test_missing_morning_does_not_hide_complete_remaining_grid():
    r=fields()
    assert not r['full_local_day_available'] and r['status']=='REMAINING_GRID_AVAILABLE'
    assert r['expected_remaining_points']==r['remaining_points']==9
    assert r['remaining_sampled_max_c']==23 and r['temperature_at_observation_c']==14
    assert r['temperature_at_cutoff_c']==pytest.approx(14.1)
    assert r['modeled_change_from_observation_to_remaining_peak_c']==9


def test_future_hole_is_explicit_and_never_becomes_a_complete_curve():
    row,p=curve();row['curve']=[point for point in row['curve'] if 'T18:' not in point['valid_at_utc']];row['point_count']-=1
    result=fields(row,p)
    assert result['status']=='REMAINING_GRID_INCOMPLETE' and result['remaining_sampled_max_c'] is None
    assert result['missing_remaining_times_utc']==['2026-09-08T18:00:00+00:00']


def test_last_six_hour_point_past_cutoff_is_not_a_future_forecast():
    r=fields(kind='aligned',at='2026-09-08T20:00:00Z')
    assert r['status']=='NO_REMAINING_GRID_POINTS' and r['remaining_sampled_max_c'] is None


@pytest.mark.parametrize('failure',['late_receipt','wrong_zone','off_grid','duplicate','false_full_day','bad_max','bad_count'])
def test_unproven_forecast_points_are_rejected(failure):
    row,p=curve()
    if failure=='late_receipt':row['curve'][0]['received_at_utc']='2026-09-08T15:00:00Z'
    if failure=='wrong_zone':row['timezone']='Europe/London'
    if failure=='off_grid':row['curve'][0]['valid_at_utc']='2026-09-08T06:15:00Z'
    if failure=='duplicate':row['curve'].append(deepcopy(row['curve'][0]))
    if failure=='false_full_day':row['hourly_day_complete']=True
    if failure=='bad_max':row['sampled_tmax_c']=99
    if failure=='bad_count':row['point_count']=99
    with pytest.raises(ValueError):fields(row,p)


def test_interpolation_never_extrapolates_across_absent_or_wide_brackets():
    stamp=lambda h:datetime(2026,9,8,h,tzinfo=timezone.utc)
    assert interpolate({stamp(12):10.,stamp(18):16.},stamp(14),6)==12
    assert interpolate({stamp(12):10.,stamp(18):16.},stamp(14),1) is None
    assert interpolate({stamp(12):10.,stamp(18):16.},stamp(19),6) is None


def prepared_fixture():
    native,raw,plan,rules,_,_,extraction=bundle();passport=json.loads(raw)
    station=plan['stations'][0];station['tz']='UTC'
    # The shared fixture uses UTC and one TEST event already.
    features,_=extract_cases(observation_projection(passport),plan,extraction,{})
    event=native['events'][0];event['timezone']='UTC'
    key=('TEST','2026-09-08','test');direct,product=curve()
    prepared=dict(native=native,passport=passport,passport_events={key:passport['events'][0]},features={key:features[0]},
        stations={'TEST':station},products={'direct':product},envelope={'pair_id':'pair-test'})
    return prepared,event,rules['test']


def exact_bundle():
    native,passport_raw,plan,_,_,_,extraction=bundle();native['events'][0]['timezone']='UTC'
    native['input_sha256']=dict(native['input_sha256'])
    scope=native_fingerprint(plan['stations'])
    products={}
    for kind in ['direct','aligned']:
        _,product=curve(kind)
        product.update(schema_version='free_forecast_shadow_v1' if kind=='direct' else 'free_forecast_aligned_v1',
            scope_sha256=scope,status='ok',shadow_only=True,decision_influence=False,live_trading_allowed=False,errors=[],
            max_lead_hours=48,field_count=147 if kind=='direct' else 45,
            models=['gfs','icon','icon_eu'] if kind=='direct' else ['gfs','icon','icon_eu','ifs','aifs'])
        if kind=='aligned':product.update(sampling_hours=6,base_payload_sha256=hashlib.sha256(products['direct']).hexdigest())
        products[kind]=json.dumps(product,sort_keys=True).encode()
    pair_raw=json.dumps(pack(products['direct'],products['aligned'],'2026-09-08T13:30:00Z'),sort_keys=True).encode()
    plan_raw=json.dumps(plan,sort_keys=True).encode()
    native['input_sha256'].update(forecast_pair=hashlib.sha256(pair_raw).hexdigest(),plan=hashlib.sha256(plan_raw).hexdigest())
    return [json.dumps(native,sort_keys=True).encode(),passport_raw,pair_raw,plan_raw,extraction,policy(),'2026-09-08T14:06:00Z']


def test_prepare_requires_exact_native_input_bytes_and_coordinate_scope():
    args=exact_bundle();r=prepare(*args)
    assert len(r['features'])==1 and r['envelope']['cycle_utc']=='2026-09-07T18:00:00Z'
    for index in [1,2,3]:
        altered=list(args);altered[index]+=b' '
        with pytest.raises(ValueError,match='exact_input_mismatch'):prepare(*altered)


@pytest.mark.parametrize('failure',['wrong_timezone','duplicate','stale','nonshadow','scope'])
def test_prepare_rejects_untrusted_clock_mode_or_identity(failure):
    args=exact_bundle();native=json.loads(args[0])
    if failure=='wrong_timezone':native['events'][0]['timezone']='Asia/Tokyo'
    if failure=='duplicate':native['events'].append(deepcopy(native['events'][0]))
    if failure=='stale':native['generated_at_utc']='2026-09-08T12:00:00Z'
    if failure=='nonshadow':native['live_trading_allowed']=True
    if failure=='scope':
        plan=json.loads(args[3]);plan['stations'][0]['lat']+=1;args[3]=json.dumps(plan).encode()
        native['input_sha256']['plan']=hashlib.sha256(args[3]).hexdigest()
    args[0]=json.dumps(native).encode()
    with pytest.raises(ValueError):prepare(*args)


def test_collection_keeps_partial_native_cases_and_source_role_without_predictions():
    prepared,event,rule=prepared_fixture();event.update(status='unavailable',reason='hourly_anchor_missing',contracts=[])
    row=make_case(prepared,event,rule,policy(),'i','2026-09-08T14:06:00Z')
    assert row['remaining_grid_products']==1 and row['observation_anchored_products']==1
    assert row['native_full_day_status']=='unavailable' and row['predictions']=={} and row['outcome'] is None
    assert row['source_role']['primary_source_family']=='noaa_wrh_primary' and not row['economic_eligible']
    assert row['observation']['features']['forecast_mean_c'] is None


def test_missing_observation_does_not_erase_forecast_or_become_zero():
    prepared,event,rule=prepared_fixture();observation=next(iter(prepared['features'].values()))
    observation['feature_quality']['wu']={'status':'UNAVAILABLE'}
    row=make_case(prepared,event,rule,policy(),'i','2026-09-08T14:06:00Z')
    assert row['remaining_grid_products']==1 and row['observation_anchored_products']==0
    assert row['forecast_inputs'][0]['temperature_at_observation_c'] is None and not row['wu_current_fresh_at_case_cutoff']


@pytest.mark.parametrize('failure',['future','stale','hash'])
def test_market_rule_must_be_available_at_capture(failure):
    prepared,event,rule=prepared_fixture()
    if failure=='future':rule['receipt']['received_at_utc']='2026-09-08T15:00:00Z'
    if failure=='stale':rule['receipt'].update(request_started_at_utc='2026-09-08T12:00:00Z',received_at_utc='2026-09-08T12:00:01Z')
    if failure=='hash':rule['receipt']['sha256']='bad'
    with pytest.raises(ValueError):make_case(prepared,event,rule,policy(),'i','2026-09-08T14:06:00Z')


def test_capture_key_is_not_changed_by_native_availability_or_selection():
    prepared,event,rule=prepared_fixture();p=policy();at='2026-09-08T14:06:00Z'
    before=case_id('id',event,at,p);event['status']='unavailable'
    assert case_id('id',event,'2026-09-08T14:59:00Z',p)==before
    assert case_id('id',event,'2026-09-08T15:00:00Z',p)!=before
