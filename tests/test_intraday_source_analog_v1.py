from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from core.causal_weather_cases_v1 import fingerprint
from core.intraday_source_analog_v1 import (FEATURE_SCALES,FAMILIES,blend,distance,fit,
    left_cdf,observation_vector,probabilities,select_analogs,summary,validate_model)

ROOT=Path(__file__).resolve().parents[1]


def policy():
    p=json.loads((ROOT/'config/intraday_source_analog_v1.json').read_text())
    p.update(neighbors=6,minimum_neighbor_station_days=5,minimum_neighbor_dates=3,source_dataset_sha256='a'*64)
    return p


def case(station='TEST',day='2026-09-01',delta=1.,family='archived_wrh_timeseries',hour=14):
    observed=f'{day}T{hour:02d}:00:00+00:00';cutoff=f'{day}T{hour:02d}:05:00+00:00'
    features=dict.fromkeys(FEATURE_SCALES,0.)
    features.update(local_hour=hour+5/60,latitude=50,longitude=1,wu_high_water_c=20,
        wu_cooling_from_high_water_c=1,wu_hours_since_high_water=2,lead_days=0,
        metar_dewpoint_depression_c=5,metar_wind_knots=10,metar_cloud_fraction=.5,
        forecast_mean_c=123456)
    quality={k:dict(status='AVAILABLE_AS_RECORDED',observed_at_utc=observed,available_at_utc=cutoff,
        current_within_research_age_limit=True) for k in ['wu','metar']}
    known=(datetime.fromisoformat(day)+timedelta(days=1)).replace(hour=10,tzinfo=timezone.utc).isoformat()
    return dict(case_id=fingerprint([station,day,hour]),station=station,target_date=day,timezone='UTC',
        features=features,feature_quality=quality,feature_sha256=fingerprint(features),feature_cutoff_utc=cutoff,
        label_status='LABEL_BELOW_OBSERVED_HIGH_WATER' if delta<0 else 'WEATHER_LABEL_AVAILABLE',
        outcome=dict(status='FINAL_STATION_DAY_AS_RECORDED',source_family=family,final_tmax_c=20+delta,
            known_by_utc=known,label_row_sha256='b'*64,source_payload_sha256='c'*64),evidence=dict(archive_sha256='d'*64))


def training():
    return [case(station='ST'+str(n),day='2026-09-0'+str(n%3+1),delta=-1 if n%2 else 2) for n in range(6)]+[
        case(station='WU'+str(n),day='2026-09-0'+str(n%3+1),delta=1,family=FAMILIES['wu_history_primary']) for n in range(6)]


def model():
    p=policy();return fit(training(),p,p['source_dataset_sha256'],fitted_at='2026-09-08T00:00:00Z'),p


def test_noaa_uses_signed_proxy_residuals_and_wu_only_its_own_labels():
    m,p=model();validate_model(m,p);q=case(day='2026-09-08');at='2026-09-08T14:06:00Z'
    noaa=select_analogs(q,'noaa_wrh_primary',m,p,at)
    wu=select_analogs(q,'wu_history_primary',m,p,at)
    assert noaa['support_floor_c'] is None and wu['support_floor_c']==20
    assert any(c['mean_c']<20 for c in noaa['components'])
    assert all(n['station'].startswith('ST') for n in noaa['neighbors'])
    assert all(n['station'].startswith('WU') for n in wu['neighbors'])
    assert noaa['neighbor_station_days']==6 and noaa['neighbor_dates']==3
    assert sum(n['weight'] for n in noaa['neighbors'])==pytest.approx(1)


def test_same_source_negative_gain_is_rejected_and_noaa_negative_is_preserved():
    p=policy();a=case(delta=-3);b=case(station='WU',delta=-3,family=FAMILIES['wu_history_primary'])
    m=fit([a,b],p,p['source_dataset_sha256'],fitted_at='2026-09-08T00:00:00Z')
    assert len(m['training_rows'])==1 and m['training_rows'][0]['target_minus_wu_high_c']==-3
    assert m['rejected_rows']['analog_same_source_negative_gain']==1


def test_floor_atom_belongs_to_right_hand_bucket_and_noaa_has_no_floor():
    components=[dict(mean_c=19,sigma_c=.35,weight=1.)]
    intervals=[dict(low=None,high=20),dict(low=20,high=21),dict(low=21,high=None)]
    bounded=probabilities(intervals,components,20);signed=probabilities(intervals,components,None)
    assert bounded[0]==0 and bounded[1]>.99 and sum(bounded)==pytest.approx(1)
    assert signed[0]>.99 and sum(signed)==pytest.approx(1)
    assert left_cdf(20,components,20)==0


def test_censored_quantiles_equal_floor_exactly_and_keep_floor_outcomes_covered():
    components=[dict(mean_c=19,sigma_c=.35,weight=1.)]
    result=summary(components,20)
    assert result['quantiles_c']=={'0.1':20,'0.5':20,'0.9':20}
    assert result['quantiles_c']['0.1']<=20<=result['quantiles_c']['0.9']
    assert 20 < result['mean_c'] < 20.001


def test_normal_and_half_censored_normal_moments_and_quantiles():
    import math
    components=[dict(mean_c=0.,sigma_c=1.,weight=1.)]
    normal=summary(components);censored=summary(components,0.)
    assert normal['mean_c']==0
    assert normal['quantiles_c']['0.1']==pytest.approx(-1.2815515655446004)
    assert normal['quantiles_c']['0.9']==pytest.approx(1.2815515655446004)
    assert censored['mean_c']==pytest.approx(1/math.sqrt(2*math.pi))
    assert censored['quantiles_c']['0.1']==censored['quantiles_c']['0.5']==0.
    assert censored['quantiles_c']['0.9']==pytest.approx(normal['quantiles_c']['0.9'])


def test_a_station_day_does_not_gain_votes_from_extra_samples():
    m,p=model();q=case(day='2026-09-08')
    original=deepcopy(m['training_rows'][0]);original['case_id']='extra';original['vector']['local_hour']+=1
    m['training_rows'].append(original)
    result=select_analogs(q,'noaa_wrh_primary',m,p,'2026-09-08T14:06:00Z')
    keys=[(n['station'],n['target_date']) for n in result['neighbors']]
    assert len(keys)==len(set(keys))==6 and 'extra' not in [n['case_id'] for n in result['neighbors']]


def test_remaining_day_distance_does_not_wrap_midnight():
    a=dict.fromkeys(FEATURE_SCALES,0.);b=deepcopy(a);a['local_hour']=23.5;b['local_hour']=.5
    assert distance(a,b)>4


def test_legacy_forecast_or_old_prediction_changes_do_not_change_analogs():
    rows=training();m,p=model()
    for r in rows:
        r['features']['forecast_mean_c']=-999;r['reference_predictions']={'saved_calibrated_mean_c':100}
        r['feature_sha256']=fingerprint(r['features'])
    altered=fit(rows,p,p['source_dataset_sha256'],fitted_at=m['fitted_at_utc'])
    q=case(day='2026-09-08');a=select_analogs(q,'noaa_wrh_primary',m,p,'2026-09-08T14:06:00Z')
    b=select_analogs(q,'noaa_wrh_primary',altered,p,'2026-09-08T14:06:00Z')
    assert a['components']==b['components']


@pytest.mark.parametrize('failure',['future_fit','stale_model','future_observation','future_receipt','wrong_hash','stale_current','paused','wrong_hour','hko'])
def test_unproven_or_stale_observation_never_becomes_probability(failure):
    m,p=model();q=case(day='2026-09-08');at='2026-09-08T14:06:00Z';family='noaa_wrh_primary'
    if failure=='future_fit':m['fitted_at_utc']='2026-09-09T00:00:00Z'
    if failure=='stale_model':m['fitted_at_utc']='2026-08-01T00:00:00Z'
    if failure=='future_observation':q['feature_quality']['wu']['observed_at_utc']='2026-09-08T15:00:00Z'
    if failure=='future_receipt':q['feature_quality']['wu']['available_at_utc']='2026-09-08T15:00:00Z'
    if failure=='wrong_hash':q['feature_sha256']='bad'
    if failure=='stale_current':at='2026-09-08T16:00:00Z'
    if failure=='paused':q['station']='ZSJN'
    if failure=='wrong_hour':q['features']['local_hour']=99;q['feature_sha256']=fingerprint(q['features'])
    if failure=='hko':family='hko_primary'
    with pytest.raises(ValueError):select_analogs(q,family,m,p,at)


def test_few_dates_and_conflicting_labels_fail_closed():
    m,p=model();q=case(day='2026-09-08')
    for r in m['training_rows']:r['target_date']='2026-09-01'
    with pytest.raises(ValueError,match='too_few_dates'):select_analogs(q,'noaa_wrh_primary',m,p,'2026-09-08T14:06:00Z')
    rows=training();other=case(station=rows[0]['station'],day=rows[0]['target_date'],hour=16,delta=99)
    other['outcome']['final_tmax_c']=19
    with pytest.raises(ValueError,match='conflicting_station_day'):fit(rows+[other],p,p['source_dataset_sha256'],fitted_at='2026-09-08T00:00:00Z')


def test_model_content_identity_and_probability_partition_are_checked():
    m,p=model();m['training_rows'][0]['target_minus_wu_high_c']=100
    with pytest.raises(ValueError,match='content_changed'):validate_model(m,p)
    with pytest.raises(ValueError,match='gap_or_overlap'):probabilities(
        [dict(low=None,high=10),dict(low=11,high=None)],[dict(mean_c=10,sigma_c=1,weight=1)])
