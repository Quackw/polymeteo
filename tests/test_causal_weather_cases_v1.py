from copy import deepcopy
from datetime import datetime,timedelta,timezone
import gzip,hashlib,json
from pathlib import Path

import pytest

from core.causal_weather_cases_v1 import (FEATURE_NAMES,build_labels,extract_cases,fingerprint,
    join_label,stamp,wu_features)
from work.build_causal_weather_dataset_v1 import assemble,read_archive

ROOT=Path(__file__).resolve().parents[1]


def fixture():
    cutoff='2026-08-15T12:05:00+00:00';day='2026-08-15'
    plan=dict(stations=[dict(icao='TEST',tz='UTC',lat=50,lon=1)])
    policy=json.loads((ROOT/'config/causal_weather_dataset_v1.json').read_text())
    provenance=dict(cycle_utc='2026-08-15T00:00:00+00:00',generated_at_utc='2026-08-15T08:00:00+00:00',full_day_coverage=True,first_local_hour=0,last_local_hour=23)
    model=dict(forecast_models=['ifs','aifs'],values_c=[4,6],forecast_run_provenance=dict(ifs=deepcopy(provenance),aifs=deepcopy(provenance)),mean_true_tmax_c=999)
    observations=[dict(station='TEST',local_date=day,timezone='UTC',query_role='settlement',source_payload_sha256='a'*64,
        observation_id='TEST',observed_at_utc=f'{day}T{h}:00:00+00:00',native_unit='C',temp_native=0) for h in ['11','12']]
    wu=dict(station='TEST',local_date=day,timezone='UTC',query_role='settlement',settlement_source_identity_status='PROVEN',
        settlement_query_matches_registry=True,capture_generation_id='g',source_payload_sha256='a'*64,
        fetched_at_utc='2026-08-15T12:02:00+00:00',expected_observation_id='TEST',normalized_observations=observations)
    aviation=dict(station='TEST',observation_utc='2026-08-15T12:00:00+00:00',current_temp_c=0,dewpoint_c=0,
        wind_speed_knots=0,wind_direction_deg=0,cloud_cover_category='CLR')
    event=dict(icao='TEST',local_date=day,event_slug='test',capture_generation_id='g',captured_at_utc='2026-08-15T12:04:00+00:00',
        model=model,weather=dict(aviation_context=aviation,wu_intraday_settlement_station_observation=wu,official_final_c=99))
    snapshot=dict(schema_version='atomic_probability_passport_v1',capture_generation_id='g',generated_at_utc=cutoff,
        captured_at_utc=event['captured_at_utc'],events=[event])
    truth=dict(station='TEST',market_date=day,status='PROVEN',source_finalized=True,date_aligned=True,
        source_kind='wu_daily_history',official_source_family='wu_web_history_station_observations',
        settlement_source_identity_status='PROVEN',collected_at_utc='2026-08-16T01:00:00+00:00',
        source_detail=dict(fetched_at_utc='2026-08-16T01:00:02+00:00'),official_daily_max_native=5,
        official_source_unit='C',official_daily_max_c=5,market_contract_frozen_official_daily_max_c=5,source_payload_sha256='b'*64)
    receipt=dict(archive_sha256='c'*64,payload_sha256='d'*64)
    return snapshot,plan,policy,receipt,truth


def test_zero_values_and_zero_trends_are_valid_and_outcomes_never_become_features():
    s,plan,p,r,truth=fixture();rows,_=extract_cases(s,plan,p,r);case=rows[0]
    assert set(case['features'])==set(FEATURE_NAMES)
    assert case['features']['metar_temp_c']==case['features']['wu_current_c']==case['features']['wu_change_60m_c']==0
    assert case['features']['forecast_mean_c']==5
    assert case['outcome'] is None and case['economic_eligible'] is False
    original=deepcopy(case['features'])
    assert case['reference_predictions']['saved_calibrated_mean_c'] is None  # out-of-range999
    s['events'][0]['model'].update(mean_true_tmax_c=-999,forecast_mean_c=777,std_true_tmax_c=100)
    s['events'][0]['weather'].update(official_final_c=-30,pnl_usd=100000,future_winning_bucket=500)
    assert extract_cases(s,plan,p,r)[0][0]['features']==original
    labels,_=build_labels(dict(passports=[truth]),plan,stamp('2026-08-20T00:00:00Z'))
    joined=join_label(case,labels,p)
    assert joined['features']==original and joined['outcome']['known_by_utc']=='2026-08-16T01:00:02+00:00'


@pytest.mark.parametrize('kind',['future_receipt','future_observation','wrong_day','wrong_station','hash','conflicting_duplicate','naive_clock','bad_unit'])
def test_bad_wu_group_is_missing_without_poisoning_other_sources(kind):
    s,plan,p,r,_=fixture();wu=s['events'][0]['weather']['wu_intraday_settlement_station_observation']
    if kind=='future_receipt':wu['fetched_at_utc']='2026-08-15T13:00:00+00:00'
    elif kind=='future_observation':wu['normalized_observations'][1]['observed_at_utc']='2026-08-15T12:04:00+00:00'
    elif kind=='wrong_day':wu['normalized_observations'][0]['observed_at_utc']='2026-08-14T11:00:00+00:00'
    elif kind=='wrong_station':wu['normalized_observations'][0]['observation_id']='OTHER'
    elif kind=='hash':wu['normalized_observations'][0]['source_payload_sha256']='x'*64
    elif kind=='conflicting_duplicate':wu['normalized_observations'].append(dict(wu['normalized_observations'][0],temp_native=1))
    elif kind=='naive_clock':wu['fetched_at_utc']='2026-08-15T12:02:00'
    else:wu['normalized_observations'][0]['native_unit']='K'
    case=extract_cases(s,plan,p,r)[0][0]
    assert case['features']['wu_current_c'] is None and case['features']['wu_high_water_c'] is None
    assert case['feature_quality']['wu']['status']=='UNAVAILABLE' and case['features']['forecast_mean_c']==5


def test_stale_current_does_not_erase_causal_high_water_or_create_a_trend():
    s,plan,p,r,_=fixture();s['generated_at_utc']='2026-08-15T15:05:00+00:00';s['captured_at_utc']='2026-08-15T15:04:00+00:00'
    case=extract_cases(s,plan,p,r)[0][0]
    assert case['features']['wu_high_water_c']==0
    assert case['features']['wu_current_c'] is None and case['features']['wu_change_60m_c'] is None
    assert case['feature_quality']['wu']['current_within_research_age_limit'] is False


def test_metar_without_first_receipt_uses_only_generation_upper_bound():
    s,plan,p,r,_=fixture();case=extract_cases(s,plan,p,r)[0][0]
    q=case['feature_quality']['metar'];assert q['clock_basis']=='archived_generation_upper_bound'
    assert q['available_at_utc']==s['generated_at_utc']
    s['events'][0]['weather']['aviation_context'].update(source_first_seen_status='PROVEN',source_first_seen_at_utc='2026-08-15T11:00:00Z')
    assert extract_cases(s,plan,p,r)[0][0]['features']['metar_temp_c'] is None


@pytest.mark.parametrize('kind',['future','missing','duplicate','nonfinite'])
def test_forecast_requires_unambiguous_model_binding_and_receipt(kind):
    s,plan,p,r,_=fixture();m=s['events'][0]['model']
    if kind=='future':m['forecast_run_provenance']['ifs']['generated_at_utc']='2026-08-15T13:00:00Z'
    elif kind=='missing':del m['forecast_run_provenance']['ifs']['cycle_utc']
    elif kind=='nonfinite':m['values_c'][0]=float('nan')
    else:m['forecast_models']=['ifs','ifs']
    c=extract_cases(s,plan,p,r)[0][0];assert c['features']['ifs_tmax_c'] is None


def test_wrong_local_day_is_recomputed_despite_claimed_alignment():
    s,plan,p,r,_=fixture();plan['stations'][0]['tz']='Asia/Tokyo'
    s['generated_at_utc']='2026-08-15T15:05:00Z';s['captured_at_utc']='2026-08-15T15:04:00Z'
    s['events'][0]['local_date']='2026-08-16';s['events'][0]['weather']['date_aligned']=True
    c=extract_cases(s,plan,p,r)[0][0]
    assert c['features']['metar_temp_c'] is None
    assert c['feature_quality']['metar']['reason']=='observation_local_day_mismatch'


def test_paused_city_is_excluded_even_if_registry_includes_it():
    s,plan,p,r,_=fixture();plan['stations'].append(dict(icao='ZSJN',tz='UTC',lat=1,lon=1));s['events'][0]['icao']='ZSJN'
    rows,errors=extract_cases(s,plan,p,r);assert not rows and errors['station_outside_active_scope']==1


def test_labels_cannot_precede_day_end_or_change_unit_or_hide_revisions():
    s,plan,p,r,truth=fixture()
    for change in [dict(collected_at_utc='2026-08-15T14:00:00Z',source_detail={}),dict(official_daily_max_c=7),dict(market_contract_frozen_official_daily_max_c=6)]:
        labels,errors=build_labels(dict(passports=[dict(truth,**change)]),plan,stamp('2026-08-20T00:00:00Z'))
        assert not labels and errors
    modified=dict(truth,official_daily_max_c=6,official_daily_max_native=6)
    labels,errors=build_labels(dict(passports=[truth,modified]),plan,stamp('2026-08-20T00:00:00Z'))
    assert not labels and errors['label_key_quarantined_by_contradiction']==1


def test_conflicting_labels_and_high_water_conflicts_never_train():
    s,plan,p,r,truth=fixture();other=dict(truth,official_daily_max_c=6,official_daily_max_native=6,market_contract_frozen_official_daily_max_c=6)
    labels,errors=build_labels(dict(passports=[truth,other]),plan,stamp('2026-08-20T00:00:00Z'))
    assert not labels and errors['conflicting_labels']==1
    truth.update(official_daily_max_native=-1,official_daily_max_c=-1,market_contract_frozen_official_daily_max_c=-1)
    labels,_=build_labels(dict(passports=[truth]),plan,stamp('2026-08-20T00:00:00Z'))
    case=join_label(extract_cases(s,plan,p,r)[0][0],labels,p)
    assert case['label_status']=='LABEL_BELOW_OBSERVED_HIGH_WATER' and not case['weather_fit_eligible']
    assert case['outcome']['remaining_gain_from_wu_c']==-1  # no silent clamp


def test_delayed_label_is_not_available_for_historical_model_fit():
    s,plan,p,r,truth=fixture();truth['collected_at_utc']='2026-09-03T01:00:00Z'
    labels,_=build_labels(dict(passports=[truth]),plan,stamp('2026-09-04T00:00:00Z'))
    c=join_label(extract_cases(s,plan,p,r)[0][0],labels,p)
    assert c['weather_fit_eligible'] and not c['label_available_for_development_fit'] and not c['label_available_for_final_fit']


def test_hko_requires_final_observatory_day_not_airport():
    _,plan,_,_,truth=fixture();plan['stations']=[dict(icao='HKO',tz='Asia/Hong_Kong',lat=22,lon=114)]
    truth.update(station='HKO',source_kind='hko_daily_extract',station_aligned=True,
        source_detail=dict(station='HKO',date='2026-08-15',final_published=True,source_finalized=True))
    labels,_=build_labels(dict(passports=[truth]),plan,stamp('2026-08-20T00:00:00Z'))
    assert labels['HKO','2026-08-15']['source_family']=='hko_official_final_extract'
    truth['source_detail']['station']='VHHH'
    assert not build_labels(dict(passports=[truth]),plan,stamp('2026-08-20T00:00:00Z'))[0]


def test_hko_direct_extract_uses_outer_identity_and_target_month():
    _,plan,_,_,truth=fixture();plan['stations']=[dict(icao='HKO',tz='Asia/Hong_Kong',lat=22,lon=114)]
    truth.update(station='HKO',source_kind='hko_daily_extract',station_aligned=True,
        source_url='https://www.weather.gov.hk/cis/dailyExtract/dailyExtract_202608.xml',
        source_detail=dict(date='2026-08-15',final_published=True,
            final_source_status='published_from_target_date_daily_extract'))
    board=lambda r:build_labels(dict(passports=[r]),plan,stamp('2026-08-20T00:00:00Z'))[0]
    assert board(truth)['HKO','2026-08-15']['source_family']=='hko_official_final_extract'
    for field,value in [('settlement_source_identity_status',None),('station_aligned',False),
                        ('source_url','https://www.weather.gov.hk/cis/dailyExtract/dailyExtract_202607.xml'),
                        ('source_url','https://example.com/cis/dailyExtract/dailyExtract_202608.xml')]:
        changed=deepcopy(truth);changed[field]=value;assert not board(changed)
    for field,value in [('station','VHHH'),('source_finalized',False),('final_published',False),('date','2026-08-14')]:
        changed=deepcopy(truth);changed['source_detail'][field]=value;assert not board(changed)


def write_snapshot(directory,snapshot,name):
    p=directory/(name+'.json.gz');p.write_bytes(gzip.compress(json.dumps(snapshot).encode(),mtime=0))
    receipt=dict(path='outputs/atomic_probability_passport/archive/'+p.name,sha256=hashlib.sha256(p.read_bytes()).hexdigest(),bytes=p.stat().st_size,fetched_at_utc='2026-09-07T23:00:00Z')
    p.with_suffix(p.suffix+'.receipt.json').write_text(json.dumps(receipt))
    return p


def test_assembler_keeps_first_case_even_when_later_sample_has_better_features(tmp_path):
    s,plan,p,r,truth=fixture();archive=tmp_path/'archive';archive.mkdir()
    earlier=deepcopy(s);earlier['generated_at_utc']='2026-08-15T12:04:30+00:00';earlier['events'][0]['model']={}
    paths=[write_snapshot(archive,s,'later'),write_snapshot(archive,earlier,'earlier')]
    sample=tmp_path/'sampling.json';sample.write_text(json.dumps(dict(selected=[dict(path=str(q)) for q in paths])))
    for name,value in [('plan',plan),('policy',p),('labels',dict(passports=[truth]))]:(tmp_path/(name+'.json')).write_text(json.dumps(value))
    result=assemble(archive,sample,tmp_path/'labels.json',tmp_path/'plan.json',tmp_path/'policy.json',tmp_path/'out','2026-09-08T00:00:00Z')
    assert result['rows']==1 and result['eligible_weather_fit_rows']==0
    with gzip.open(tmp_path/'out/cases.jsonl.gz','rt') as f:case=json.loads(f.readline())
    assert case['feature_cutoff_utc']==earlier['generated_at_utc']
    assert case['features']['forecast_mean_c'] is None and case['outcome']['final_tmax_c']==5
    assert result['archive_failures']==[]


def test_archive_must_match_receipt_and_size_bound(tmp_path):
    s,_,p,_,_=fixture();path=write_snapshot(tmp_path,s,'one')
    read_archive(path,p)
    path.write_bytes(path.read_bytes()+b'x')
    with pytest.raises((ValueError,OSError,EOFError)):read_archive(path,p)
