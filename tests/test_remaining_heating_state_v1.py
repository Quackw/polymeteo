from datetime import datetime,timedelta,timezone
from copy import deepcopy
from zoneinfo import ZoneInfo
import unittest
from core.remaining_heating_state_v1 import evaluate,ZONES


def inputs(st='WSSS',values=(32,31.5,31)):
    now=datetime(2026,9,12,15,tzinfo=ZoneInfo(ZONES[st])).astimezone(timezone.utc)
    def row(t,v):return dict(station=st,source='test_station_feed',temperature_c=v,observed_at_utc=t.isoformat(),received_at_utc=(t+timedelta(seconds=5)).isoformat())
    seq=[row(now-timedelta(minutes=m),v) for m,v in zip((95,65,5),values)]
    current=seq[-1]
    e=dict(icao=st,local_date='2026-09-12',weather=dict(running_daily_max_c=32,heating_inputs={'fields':{'temperature_c':dict(station=st,source=current['source'],value=current['temperature_c'],observed_at_utc=current['observed_at_utc'],received_at_utc=current['received_at_utc'])}}))
    return now,e,seq[:-1]


def case_all_cities_cooling_is_not_peak_confirmation(st):
    now,e,h=inputs(st);r=evaluate(e,h,now.isoformat())
    assert r['observed_state']=='COOLING'
    assert r['remaining_heating_c'] is None and not r['post_peak_confirmed']
    assert r['reason']=='HOURLY_PATH_MISSING' and r['probability_override'] is None


def case_repeat_poll_not_independent_observation():
    now,e,h=inputs();r=evaluate(e,[h[0]]*25,now.isoformat())
    assert r['distinct_observations']==2 and r['observed_state']=='UNKNOWN'


def case_cross_station_and_source_not_merged():
    now,e,h=inputs();h[0]['station']='HKO';h[1]['source']='other'
    assert evaluate(e,h,now.isoformat())['distinct_observations']==1


def case_future_and_previous_day_cannot_supply_trend():
    now,e,h=inputs();h[0]['received_at_utc']=(now+timedelta(minutes=1)).isoformat();h[1]['observed_at_utc']=(now-timedelta(days=1)).isoformat()
    assert evaluate(e,h,now.isoformat())['distinct_observations']==1


def case_conflicting_revision_quarantined():
    now,e,h=inputs();other=deepcopy(h[0]);other['temperature_c']=20
    assert evaluate(e,h+[other],now.isoformat())['reason']=='OBSERVATION_REVISION_CONFLICT'


def case_reheat_after_temporary_cooling():
    now,e,h=inputs(values=(32,31,32))
    assert evaluate(e,h,now.isoformat())['observed_state']=='REHEATING'


def product(now,st='WSSS'):
    begin=now-timedelta(hours=12)
    return dict(station=st,local_date='2026-09-12',model='fixture',cycle_utc=(now-timedelta(hours=12)).isoformat(),received_at_utc=(now-timedelta(hours=1)).isoformat(),curve=[dict(valid_at_utc=(begin+timedelta(hours=i)).isoformat(),received_at_utc=(now-timedelta(hours=1)).isoformat(),temperature_c=30+(i%24)/10) for i in range(72)])


def case_complete_curve_exposes_remaining_gain_but_not_calibrated_probabilities():
    now,e,h=inputs();p=product(now);r=evaluate(e,h,now.isoformat(),p)
    assert r['status']=='AVAILABLE_RESEARCH' and r['remaining_heating_c']>=0
    assert not r['calibration_validated'] and not r['decision_influence'] and not r['post_peak_confirmed']


def case_future_forecast_receipt_rejected():
    now,e,h=inputs();p=product(now);p['received_at_utc']=(now+timedelta(minutes=1)).isoformat()
    assert evaluate(e,h,now.isoformat(),p)['forecast']['reason']=='FORECAST_CLOCK_OR_AGE_INVALID'


def case_last_hour_requires_next_midnight_bracket():
    now,e,h=inputs();p=product(now);end=datetime(2026,9,13,tzinfo=ZoneInfo(ZONES['WSSS'])).astimezone(timezone.utc).isoformat()
    p['curve']=[r for r in p['curve'] if r['valid_at_utc']!=end]
    assert evaluate(e,h,now.isoformat(),p)['forecast']['reason']=='REMAINING_HOURLY_GAP'


def case_stale_current_cannot_reuse_scalar_weather():
    now,e,h=inputs();e['weather']['heating_inputs']['fields']['temperature_c']['observed_at_utc']=(now-timedelta(hours=1)).isoformat()
    e['weather']['current_temp_c']=33
    assert evaluate(e,h,now.isoformat())['reason']=='OBSERVATION_STALE'


def case_newer_bound_field_wins_without_mixing_values():
    now,e,h=inputs('LTFM')
    e['weather']['current_observation']=dict(station='LTFM',source='old',temperature_c=25,
        observation_utc=(now-timedelta(minutes=35)).isoformat(),received_at_utc=(now-timedelta(minutes=30)).isoformat())
    r=evaluate(e,h,now.isoformat())
    assert r['observation']['temperature_c']==31
    assert r['observation']['input_field']=='heating_inputs.temperature_c'
    assert r['observation']['source']=='test_station_feed'


def case_new_receipt_does_not_make_old_observation_newer():
    now,e,h=inputs();e['weather']['current_observation']=dict(station='WSSS',source='other',temperature_c=25,
        observation_utc=(now-timedelta(minutes=15)).isoformat(),received_at_utc=now.isoformat())
    assert evaluate(e,h,now.isoformat())['observation']['temperature_c']==31


def case_equal_observation_time_conflict_blocks_estimate():
    now,e,h=inputs();f=e['weather']['heating_inputs']['fields']['temperature_c']
    e['weather']['current_observation']=dict(station='WSSS',source=f['source'],temperature_c=33,
        observation_utc=f['observed_at_utc'],received_at_utc=f['received_at_utc'])
    assert evaluate(e,h,now.isoformat())['reason']=='OBSERVATION_REVISION_CONFLICT'


def case_newer_invalid_field_does_not_supply_temperature():
    now,e,h=inputs();f=e['weather']['heating_inputs']['fields']['temperature_c']
    e['weather']['current_observation']=dict(station='WSSS',source=f['source'],temperature_c=31,
        observation_utc=f['observed_at_utc'],received_at_utc=f['received_at_utc'])
    f.update(station='HKO',value=50,observed_at_utc=now.isoformat(),received_at_utc=now.isoformat())
    assert evaluate(e,h,now.isoformat())['observation']['temperature_c']==31


def case_midnight_peak_is_inside_current_day_all_cities():
    for st in ZONES:
        now,e,h=inputs(st);p=product(now,st)
        for i,r in enumerate(p['curve']): r['temperature_c']=i/10
        r=evaluate(e,h,now.isoformat(),p)
        assert r['status']=='AVAILABLE_RESEARCH', (st,r)
        at=datetime.fromisoformat(r['estimated_remaining_peak_at_utc'])
        assert at.astimezone(ZoneInfo(ZONES[st])).date().isoformat()==e['local_date']
        assert r['forecast']['midnight_is_bracket']


def case_final_ten_minutes_interpolation_all_cities():
    for st in ZONES:
        now=datetime(2026,9,12,23,50,tzinfo=ZoneInfo(ZONES[st])).astimezone(timezone.utc)
        obs=now-timedelta(minutes=5);begin=now.replace(minute=0)-timedelta(hours=12)
        e=dict(icao=st,local_date='2026-09-12',weather={'current_observation':dict(station=st,source='fixture',temperature_c=18,observation_utc=obs.isoformat(),received_at_utc=(obs+timedelta(seconds=5)).isoformat())})
        f=dict(station=st,local_date='2026-09-12',model='fixture',cycle_utc=begin.isoformat(),received_at_utc=(now-timedelta(hours=1)).isoformat(),curve=[dict(valid_at_utc=(begin+timedelta(hours=i)).isoformat(),received_at_utc=(now-timedelta(hours=1)).isoformat(),temperature_c=10 if i<=12 else 20) for i in range(15)])
        r=evaluate(e,[],now.isoformat(),f)
        assert abs(r['remaining_heating_c']-2.5)<1e-6,(st,r)
        assert datetime.fromisoformat(r['estimated_remaining_peak_at_utc']).astimezone(ZoneInfo(ZONES[st])).day==12


def case_yesterday_observation_rejected_after_rollover_all_cities():
    for st in ZONES:
        now=datetime(2026,9,13,0,5,tzinfo=ZoneInfo(ZONES[st])).astimezone(timezone.utc)
        obs=now-timedelta(minutes=10)
        e=dict(icao=st,local_date='2026-09-13',weather={'current_observation':dict(station=st,source='fixture',temperature_c=18,observation_utc=obs.isoformat(),received_at_utc=(obs+timedelta(seconds=5)).isoformat())})
        assert evaluate(e,[],now.isoformat())['reason']=='OBSERVATION_WRONG_LOCAL_DAY'
        e['weather']['current_observation'].update(observation_utc=(now-timedelta(minutes=2)).isoformat(),received_at_utc=(now-timedelta(minutes=1)).isoformat())
        assert evaluate(e,[],now.isoformat())['temperature_c']==18


def case_no_gain_does_not_invent_peak_at_current_clock():
    now,e,h=inputs();p=product(now)
    for i,row in enumerate(p['curve']):row['temperature_c']=35-i/10
    r=evaluate(e,h,now.isoformat(),p)
    assert r['remaining_heating_c']==0
    assert r['estimated_remaining_peak_at_utc'] is None
    assert r['bias_adjusted_future_peak_c']<r['temperature_c']
    assert r['future_peak_time_kind']=='WINDOW_START'
    assert r['remaining_temperature_estimate_c']==r['temperature_c']


def case_reported_day_max_not_silently_used_as_verified_floor():
    now,e,h=inputs();e['weather']['running_daily_max_c']=50;p=product(now)
    r=evaluate(e,h,now.isoformat(),p)
    assert r['operational_running_max_c']==50
    assert r['reported_day_max_status']=='REPORTED_NOT_REVALIDATED_HERE'
    assert r['remaining_temperature_estimate_c']<50
    assert not r['settlement_floor_applied']


def case_positive_gain_retains_peak_and_binding():
    now,e,h=inputs();p=product(now)
    for i,row in enumerate(p['curve']):row['temperature_c']=i/10
    r=evaluate(e,h,now.isoformat(),p)
    assert r['remaining_heating_c']>0 and r['estimated_remaining_peak_at_utc']
    assert r['future_peak_time_kind']=='DAY_END_BOUNDARY'
    assert r['heating_reference_observation_utc']==r['observation']['observed_at_utc']
    assert r['estimate_scope'].endswith('NOT_DAILY_MAX')


def case_operational_max_is_separate_from_guarded_max():
    now,e,h=inputs('KSEA');e['weather'].update(running_daily_max_c=None,operational_running_daily_max_c=14,official_history_running_daily_max_c=None)
    r=evaluate(e,h,now.isoformat(),product(now,'KSEA'))
    assert r['reported_running_max_c'] is None
    assert r['operational_running_max_c']==14
    assert r['operational_max_origin']=='explicit_operational_field'
    assert not r['maxima_revalidated_here'] and not r['settlement_floor_applied']


class RemainingHeatingTests(unittest.TestCase):
    pass

for name, function in list(globals().items()):
    if name.startswith("case_"):
        if name == "case_all_cities_cooling_is_not_peak_confirmation":
            for station in ZONES:
                setattr(RemainingHeatingTests, "test_"+name[5:]+"_"+station, lambda self, fn=function, st=station: fn(st))
        else:
            setattr(RemainingHeatingTests, "test_"+name[5:], lambda self, fn=function: fn())

del name, function, station

if __name__ == "__main__":
    unittest.main()
