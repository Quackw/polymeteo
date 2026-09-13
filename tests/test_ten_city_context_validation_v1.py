from copy import deepcopy
from datetime import datetime,timedelta,timezone
import pytest
from core.ten_city_context_validation_v1 import label_for, training_for, candidate_predictions, evaluate, ZONES


def passport():
    return dict(status='PROVEN',source_finalized=True,station_aligned=True,date_aligned=True,
        station='KAUS',market_date='2026-09-01',settlement_source_identity_status='PROVEN',
        collected_at_utc='2026-09-02T08:00:00Z',official_daily_max_c=35.,
        source_payload_sha256='a'*64,source_url='https://example.com/station',source_kind='noaa_wrh_timeseries')


def test_label_source_kind_and_us_day_boundary():
    p=passport()
    assert label_for(p,'KAUS','2026-09-01','2026-09-03T00:00:00Z')['family']=='noaa_wrh_timeseries'
    p['collected_at_utc']='2026-09-02T01:00:00Z'
    assert label_for(p,'KAUS','2026-09-01','2026-09-03T00:00:00Z') is None


@pytest.mark.parametrize('key,value',[('station','KHOU'),('source_finalized',False),('official_daily_max_c',float('nan')),('source_payload_sha256','x'*64)])
def test_reject_bad_label(key,value):
    p=passport();p[key]=value
    assert label_for(p,'KAUS','2026-09-01','2026-09-03T00:00:00Z') is None


def row(day):
    return dict(station='KAUS',day=day,cutoff=day+'T15:00:00+00:00',status='SCORED',
        complete_context=True,observation_family='metar',target_family_at_cutoff='noaa',
        label=dict(family='noaa',known_at=day+'T23:00:00+00:00',value_c=31.),
        local_hour=10,expected_sampled_remaining_gain_c=1.,known_high_c=29.,known_current_c=29.,baseline_c=30.,
        weather_values=dict(wind_speed_knots=5.,cloud_cover_category='FEW',dewpoint_c=20.,phenomena=[]))


def test_no_same_day_future_label_or_other_source_training():
    t=row('2026-09-09');old=row('2026-09-08');late=deepcopy(old);late['label']['known_at']='2026-09-10T00:00:00Z'
    wrong=deepcopy(old);wrong['label']['family']='wu'
    assert training_for([t,old,late,wrong],t)==[old]
    t['target_family_at_cutoff']=None
    assert training_for([old],t)==[]


def test_seven_distinct_days_required_not_repeat_polls():
    t=row('2026-09-09');old=row('2026-09-08')
    assert candidate_predictions([old]*100,t) is None
    train=[row('2026-09-%02d'%i) for i in range(1,8)]
    p=candidate_predictions(train,t)
    assert set(p)=={'matched_baseline','all_context','without_wind','without_cloud','without_moisture','without_phenomena'}
    assert all(v==31 for v in p.values())


def test_empty_export_reports_all_ten_no_false_success():
    p=dict(cases=[],labels={},exported_at_utc='2026-09-09T18:00:00Z',source_runs=0,current_events=[],passport_generated_at_utc='2026-09-09T18:00:00Z')
    result=evaluate(p)
    assert {r['station'] for r in result['cities']}==set(ZONES)
    assert result['context_candidate_evaluated']==0
    assert all(r['status']=='NO_MATCHED_PILOT_HISTORY' for r in result['cities'])
    assert result['promotion_allowed'] is False


def test_prepare_rejects_future_forecast_and_stale_context(monkeypatch):
    from core import ten_city_context_validation_v1 as m
    monkeypatch.setattr(m,'mean_max',lambda *_:30.)
    c=dict(station='KAUS',day='2026-09-09',cutoff='2026-09-09T15:00:00Z',ready='2026-09-09T15:01:00Z',mode='FORWARD_SHADOW_NO_ENTRY',
        model=dict(evaluation_cutoff_utc='2026-09-09T15:00:00Z',
            observation_used=dict(station='KAUS',local_date='2026-09-09',current_observed_at_utc='2026-09-09T14:50:00Z',current_available_at_utc='2026-09-09T14:51:00Z',sampled_high_water_received_at_utc='2026-09-09T14:51:00Z',sampled_high_water_c=29.,current_c=29.),
            forecast_inputs=[dict(available_at_utc='2026-09-09T14:00:00Z')]),
        original=dict(existing_model_weather=dict(heating_inputs=dict(fields=dict(wind_speed_knots=dict(status='FRESH',station='KAUS',observed_at_utc='2026-09-09T13:00:00Z',received_at_utc='2026-09-09T13:01:00Z',value=4))))))
    r=m.prepare(c,{},'2026-09-10T12:00:00Z')
    assert r['weather_fields']['wind_speed_knots']['status']=='STALE'
    assert r['weather_values']['wind_speed_knots'] is None
    c['model']['forecast_inputs'][0]['available_at_utc']='2026-09-09T16:00:00Z'
    assert m.prepare(c,{},'2026-09-10T12:00:00Z')['status']=='INPUT_CLOCK_OR_IDENTITY_REJECTED'
