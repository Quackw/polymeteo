from copy import deepcopy
import hashlib
import json

import pytest

from core.intraday_source_analog_snapshot_v1 import build
from core.intraday_source_analog_v1 import probabilities
from test_intraday_source_analog_v1 import model
from test_causal_weather_cases_v1 import fixture
from test_free_paper_strategies_v2 import sample


def bundle():
    passport,plan,extraction,_,_=fixture()
    passport=json.loads(json.dumps(passport).replace('2026-08-15','2026-09-08').replace('12:','14:'))
    e=passport['events'][0];event,gamma,_=sample();m,p=model()
    e.update(market_unit='C',bucket_rule='nearest_integer',market_ladder=[])
    components=[dict(mean_c=11,sigma_c=1.5,weight=1.)]
    for c in event['contracts']:
        q=dict(c['quote'],side='YES',token_id=c['token_id'],condition_id=c['condition_id'],bucket_label=c['bucket_label'],
            bucket_interval_c=c['interval_c'],capture_generation_id='g')
        e['market_ladder'].append(q)
    ps=probabilities([c['interval_c'] for c in event['contracts']],components)
    for c,value in zip(event['contracts'],ps):c['probabilities']['full']=value
    native_event=dict(station='TEST',local_date='2026-09-08',event_slug='test',contracts=event['contracts'],
        status='forecast_probability_available',variants=dict(full=dict(components=components)))
    raw=json.dumps(passport,sort_keys=True).encode()
    native=dict(model_identity=p['source_model_identity'],evaluation_mode='prospective_shadow',shadow_only=True,
        decision_influence=False,live_trading_allowed=False,generated_at_utc='2026-09-08T14:05:00Z',
        capture_generation_id='g',input_sha256=dict(passport=hashlib.sha256(raw).hexdigest()),events=[native_event])
    gamma.update(slug='test',resolutionSource='https://www.weather.gov/wrh/timeseries?site=TEST')
    gamma_raw=json.dumps(gamma,sort_keys=True)
    rules={'test':dict(body_utf8=gamma_raw,receipt=dict(sha256=hashlib.sha256(gamma_raw.encode()).hexdigest(),
        request_started_at_utc='2026-09-08T14:05:01Z',received_at_utc='2026-09-08T14:05:02Z'))}
    return native,raw,plan,rules,m,p,extraction


def test_exact_input_join_builds_normalized_source_specific_variants():
    args=bundle();result=build(*args,'2026-09-08T14:06:00Z',evaluation_mode='offline_replay')
    row=result['events'][0]
    assert row['status']=='INTRADAY_BLEND_AVAILABLE'
    assert row['source_role']['primary_source_family']=='noaa_wrh_primary'
    assert row['variants']['analog_full']['support_floor_c'] is None
    assert row['feature_case']['features']['forecast_mean_c'] is None
    assert row['feature_case']['feature_product_cohort']=='observations_only_v1'
    assert all('model' not in e for e in result['observation_projection']['events'])
    assert all(sum(v['yes_probabilities'])==pytest.approx(1) for v in row['variants'].values())
    assert len(row['variants'])==8 and result['economic_eligible'] is False


def test_absent_native_forecast_is_explicit_and_not_imputed():
    native,*rest=bundle();native['events'][0].update(status='unavailable',reason='hourly_anchor_missing',variants={},contracts=[])
    r=build(native,*rest,'2026-09-08T14:06:00Z',evaluation_mode='offline_replay')['events'][0]
    assert r['status']=='OBSERVATION_ONLY_NATIVE_PRIOR_UNAVAILABLE'
    assert set(r['variants'])=={'analog_full','analog_without_metar','analog_without_trends'}
    assert r['native_unavailable_reason']=='hourly_anchor_missing'


@pytest.mark.parametrize('failure',['wrong_passport','native_future','live_flag','source_identity','duplicate_event'])
def test_mismatched_input_generation_or_identity_blocks_snapshot(failure):
    args=list(bundle());n=args[0]
    if failure=='wrong_passport':n['input_sha256']['passport']='x'*64
    if failure=='native_future':n['generated_at_utc']='2026-09-08T15:00:00Z'
    if failure=='live_flag':n['live_trading_allowed']=True
    if failure=='source_identity':n['model_identity']='changed'
    if failure=='duplicate_event':n['events'].append(deepcopy(n['events'][0]))
    with pytest.raises(ValueError):build(*args,'2026-09-08T14:06:00Z',evaluation_mode='offline_replay')


@pytest.mark.parametrize('failure',['missing','wrong_hash','future','stale'])
def test_primary_rule_receipt_is_required_before_using_analogs(failure):
    args=list(bundle());rules=args[3]
    if failure=='missing':rules.clear()
    if failure=='wrong_hash':rules['test']['receipt']['sha256']='wrong'
    if failure=='future':rules['test']['receipt']['received_at_utc']='2026-09-08T15:00:00Z'
    if failure=='stale':
        rules['test']['receipt'].update(request_started_at_utc='2026-09-08T12:00:00Z',received_at_utc='2026-09-08T12:00:01Z')
    r=build(*args,'2026-09-08T14:06:00Z',evaluation_mode='offline_replay')['events'][0]
    assert r['status']=='UNAVAILABLE' and not r['variants']
