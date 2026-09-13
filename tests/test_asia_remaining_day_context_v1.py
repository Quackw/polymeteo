from copy import deepcopy
from datetime import datetime, timedelta, timezone
import pytest
from core.asia_remaining_day_context_v1 import calculate, attach


def fixture(st='HKO', at='2026-09-09T13:30:00+00:00'):
    day='2026-09-09';now=datetime.fromisoformat(at)
    observed=(now-timedelta(minutes=15)).isoformat()
    weather=dict(date_aligned=True,market_station=st,settlement_station=st,
        source='hko_regional_weather_running_max',source_status='verified_live_provisional',
        hko_running_daily_max_c=32.2,running_daily_max_c=32.2,current_temp_c=28.8,
        source_observed_at_utc=observed,source_snapshot_utc=at,max_observation_age_minutes=30)
    if st=='WSSS':
        weather.update(source='accumulated_noaa_metar',running_daily_max_c=33,current_temp_c=29,
            current_observation=dict(station=st,source='aviationweather_metar',local_date=day),
            aviation_context=dict(station_day_high_water_evidence=dict(status='PROVEN',station=st,
                local_date=day,retained_station_day_high_water_c=33)))
    event=dict(icao=st,local_date=day,event_slug='event',weather=weather)
    station=dict(icao=st,tz='Asia/Hong_Kong' if st=='HKO' else 'Asia/Singapore')
    cycle='2026-09-09T06:00:00+00:00';received='2026-09-09T10:00:00+00:00'
    rows=[]
    for model in ['gfs','icon']:
        for target,start,count in [(day,datetime(2026,9,9,6,tzinfo=timezone.utc),10),
                                   ('2026-09-10',datetime(2026,9,9,16,tzinfo=timezone.utc),24)]:
            points=[dict(valid_at_utc=(start+timedelta(hours=h)).isoformat(),received_at_utc=received,temperature_c=28.) for h in range(count)]
            rows.append(dict(station=st,model=model,local_date=target,timezone=station['tz'],cycle_utc=cycle,
                available_at_utc=received,curve=points,point_count=count,sampled_tmax_c=28.,hourly_day_complete=count==24))
    product=dict(schema_version='free_forecast_shadow_v1',status='ok',shadow_only=True,
        decision_influence=False,live_trading_allowed=False,cycle_utc=cycle,completed_at_utc=received,rows=rows)
    return event,station,product,at


@pytest.mark.parametrize('station',['HKO','WSSS'])
def test_partial_day_can_cover_remaining_window(station):
    args=fixture(station);r=calculate(*args)
    assert r['status']=='REMAINING_DAY_CONTEXT_AVAILABLE'
    assert r['raw_day_max_estimate_c']==args[0]['weather']['running_daily_max_c']
    assert r['decision_influence'] is False and r['settlement_floor_applied'] is False
    assert len(r['models'])==2


def test_last_hour_uses_next_midnight_bracket_without_observed_max_claim():
    e,s,p,at=fixture(at='2026-09-09T15:30:00+00:00')
    for row in p['rows']:
        if row['local_date']=='2026-09-10':
            row['curve'][0]['temperature_c']=35.;row['sampled_tmax_c']=35.
    r=calculate(e,s,p,at)
    assert r['raw_day_max_estimate_c']==35.
    assert r['reached_max_c']==32.2
    assert r['midnight_is_forecast_bracket_not_observed_max'] is True


@pytest.mark.parametrize('mutation',['gap','missing_boundary','cycle','future_receipt','wrong_station','stale','new_day','max_below_current','vhhh'])
def test_invalid_inputs_fail_closed(mutation):
    e,s,p,at=fixture()
    if mutation=='gap':
        p['rows'][0]['curve'].pop(8);p['rows'][0]['point_count']-=1
    elif mutation=='missing_boundary':p['rows']=[r for r in p['rows'] if r['local_date']=='2026-09-09']
    elif mutation=='cycle':p['rows'][1]['cycle_utc']='2026-09-09T00:00:00+00:00'
    elif mutation=='future_receipt':e['weather']['source_snapshot_utc']='2026-09-09T14:00:00+00:00'
    elif mutation=='wrong_station':e['weather']['market_station']='VHHH'
    elif mutation=='stale':e['weather']['source_observed_at_utc']='2026-09-09T12:00:00+00:00'
    elif mutation=='new_day':at='2026-09-09T16:00:00+00:00'
    elif mutation=='max_below_current':e['weather']['current_temp_c']=34
    elif mutation=='vhhh':e['weather']['source']='aviationweather_metar'
    with pytest.raises(ValueError):calculate(e,s,p,at)


def test_context_does_not_replace_full_day_availability_or_other_cities():
    e,s,p,at=fixture(); original=dict(station='HKO',local_date=e['local_date'],event_slug='event',status='unavailable',reason='hourly_anchor_missing',contracts=[])
    other=dict(station='KAUS',status='available')
    result=attach(dict(events=[deepcopy(original),deepcopy(other)]),dict(events=[e]),p,dict(stations=[s]),at)
    assert result['events'][1]==other
    assert {k:v for k,v in result['events'][0].items() if k!='remaining_day_context'}==original


def test_wsss_current_requires_proven_matching_receipt():
    from core.weather_market_source_contract import _current_wsss_observation
    at=datetime.fromisoformat('2026-09-09T13:30:00+00:00')
    state=dict(date='2026-09-09',last_good_metar=dict(icao='WSSS',obs_dt='2026-09-09T13:00:00+00:00',temp_c=29),
        last_good_metar_source='metar_noaa_fast_batch',last_good_metar_first_seen_status='PROVEN',
        last_good_metar_observation_id='evidence-id',last_good_metar_first_seen_at='2026-09-09T13:01:00+00:00')
    assert _current_wsss_observation(state,{},'WSSS',state['date'],at)['temperature_c']==29
    for change in [dict(date='2026-09-08'),dict(last_good_metar_observation_id=None),
                   dict(last_good_metar_first_seen_status='NO_EVIDENCE'),dict(last_good_metar_source='unknown'),
                   dict(last_good_metar_first_seen_at='2026-09-09T13:31:00+00:00')]:
        bad=dict(state,**change)
        assert _current_wsss_observation(bad,{},'WSSS','2026-09-09',at) is None
    assert _current_wsss_observation(state,{},'HKO','2026-09-09',at) is None


def test_current_source_candidates_choose_newer_without_high_water_clock():
    from core.weather_market_source_contract import _current_wsss_observation
    at=datetime.fromisoformat('2026-09-09T14:10:00+00:00')
    old=dict(date='2026-09-09',last_good_metar=dict(icao='WSSS',obs_dt='2026-09-09T13:30:00+00:00',temp_c=29),
        last_good_metar_source='metar_noaa_fast_batch',last_good_metar_first_seen_status='PROVEN',
        last_good_metar_observation_id='old',last_good_metar_first_seen_at='2026-09-09T13:31:00+00:00')
    fresh=deepcopy(old);fresh.update(last_good_metar_source='metar_noaa',last_good_metar_observation_id='new',last_good_metar_first_seen_at='2026-09-09T14:00:54+00:00')
    fresh['last_good_metar']['obs_dt']='2026-09-09T14:00:00+00:00'
    state=dict(_current_metar_source_candidates=[old,fresh],day_max_source_first_seen_at='2026-09-09T06:00:00+00:00')
    r=_current_wsss_observation(state,{},'WSSS','2026-09-09',at)
    assert r['source']=='noaa_metar' and r['source_observation_id']=='new'
    fresh['last_good_metar_first_seen_at']='2026-09-09T14:20:00+00:00'
    r=_current_wsss_observation(state,{},'WSSS','2026-09-09',at)
    assert r['source_observation_id']=='old'
