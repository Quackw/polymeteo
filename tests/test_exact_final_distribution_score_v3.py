from copy import deepcopy
from core.exact_final_distribution_score_v3 import score


def fixture():
    intervals=[{'low':None,'high':29.5},{'low':29.5,'high':30.5},{'low':30.5,'high':None}]
    e=dict(icao='TEST',local_date='2026-09-07',event_slug='event',probability_surface={'rows':[dict(interval_c=i,probability=p) for i,p in zip(intervals,[.1,.4,.5])]},ladder_roles={'higher_step_1_yes':dict(bucket_interval_c=intervals[1],token_id='token')})
    c=dict(icao='TEST',local_date='2026-09-07',event_slug='event',contract_fetched_at_utc='2026-09-07T09:00:00Z',polymarket_resolution_family='NOAA_WRH',resolution_source_url='https://www.weather.gov/wrh/timeseries?site=test')
    p=dict(status='PROVEN',source_finalized=True,station_aligned=True,date_aligned=True,station='TEST',market_date='2026-09-07',settlement_source_event_slug='event',source_kind='noaa_wrh_timeseries',source_url='https://www.weather.gov/wrh/timeseries?site=TEST',settlement_source_identity_status='PROVEN',source_detail={'market_contract_freeze_trigger_observed':True},market_contract_frozen_at_utc='2026-09-08T00:00:00Z',collected_at_utc='2026-09-08T00:05:00Z',market_contract_frozen_official_daily_max_c=31,official_daily_max_c=31)
    return e,c,p


def run(e,c,p):
    return score(e,c,p,decision_at_utc='2026-09-07T10:00:00Z',outcome_received_at_utc='2026-09-08T00:10:00Z')


def test_overshoot_loses_exact_but_wins_next_or_hotter():
    r=run(*fixture())
    assert r['exact_next_outcome']==0 and r['next_or_hotter_outcome']==1
    assert r['exact_next_probability']==.4 and r['next_or_hotter_probability']==.9
    assert r['entry_authorized'] is False


def test_predecision_known_outcome_not_scored():
    e,c,p=fixture();p['market_contract_frozen_at_utc']='2026-09-07T09:59:00Z'
    assert 'FINAL_OUTCOME_NOT_CAUSALLY_AFTER_DECISION' in run(e,c,p)['reasons']


def test_wu_label_does_not_substitute_noaa():
    e,c,p=fixture();p['source_kind']='wu_daily'
    assert 'PRIMARY_SOURCE_OR_FREEZE_RULE_UNPROVEN' in run(e,c,p)['reasons']


def test_missing_probability_mass_not_renormalized():
    e,c,p=fixture();e['probability_surface']['rows'][0]['probability']=0
    assert 'FINAL_DISTRIBUTION_INVALID' in run(e,c,p)['reasons']


def test_wrong_station_url_is_rejected():
    e,c,p=fixture();p['source_url']='https://www.weather.gov/wrh/timeseries?site=OTHER'
    assert 'PRIMARY_SOURCE_OR_FREEZE_RULE_UNPROVEN' in run(e,c,p)['reasons']


def test_matching_unrelated_urls_do_not_prove_noaa_product():
    e,c,p=fixture()
    c['resolution_source_url']=p['source_url']='https://example.com/wrh/timeseries?site=TEST'
    assert 'PRIMARY_SOURCE_OR_FREEZE_RULE_UNPROVEN' in run(e,c,p)['reasons']
