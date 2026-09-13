from copy import deepcopy
import pytest
from core.wu_source_authority_repair_v1 import repair
from core.exit_safe_sizing_repair_v1 import plan

AT='2026-09-08T04:00:00+00:00'

def example():
 rule=dict(station='RCSS',local_date='2026-09-08',event_slug='taipei',received_at_utc='2026-09-08T03:00:00+00:00',family='wu_history_primary',source_url='https://www.wunderground.com/history/daily/tw/taipei/RCSS',native_unit='C')
 obs=dict(station='RCSS',observation_id='RCSS',local_date='2026-09-08',native_unit='C',observed_at_utc='2026-09-08T02:00:00+00:00',temp_native=30.)
 proof=dict(schema_version='wu_intraday_settlement_station_capture_v1',station='RCSS',local_date='2026-09-08',native_unit='C',capture_generation_id='g',fetched_at_utc='2026-09-08T03:00:00+00:00',timezone='Asia/Taipei',normalized_observations=[obs])
 event=dict(icao='RCSS',local_date='2026-09-08',event_slug='taipei',capture_generation_id='g',weather=dict(running_daily_max_c=31.,wu_intraday_settlement_station_observation=proof),model=dict(mean_true_tmax_c=31.584,std_true_tmax_c=1.303),probability_surface=dict(status='available',conditioning_floor_c=31.,rows=[dict(bucket_label='<=29',interval_c=dict(low=None,high=29.5),probability=0),dict(bucket_label='30',interval_c=dict(low=29.5,high=30.5),probability=0),dict(bucket_label='>=31',interval_c=dict(low=30.5,high=None),probability=1)]))
 return event,rule


def test_fast31_cannot_eliminate_primary30_and_original_is_immutable():
 e,r=example();before=deepcopy(e);v=repair(e,r,AT)
 assert e==before
 assert v['status']=='RESEARCH_ONLY' and v['primary_observed_high_c']==30
 assert v['source_disagreement_c']==1
 assert v['probability_surface']['conditioning_floor_c'] is None
 assert v['probability_surface']['rows'][1]['probability']>0
 assert sum(x['probability'] for x in v['probability_surface']['rows'])==pytest.approx(1)
 assert v['entry_authorized'] is False and v['promotion_allowed'] is False


@pytest.mark.parametrize('field,value', [('station','OTHER'),('family','archived_wrh_timeseries'),('received_at_utc','2026-09-08T05:00:00+00:00'),('source_url','https://fake.example/history/daily/tw/taipei/RCSS')])
def test_unbound_rule_blocks_recalculation(field,value):
 e,r=example();r[field]=value;v=repair(e,r,AT)
 assert v['status']=='BLOCKED' and v['probability_surface'] is None


@pytest.mark.parametrize('kind', ['future','wrong_day','wrong_station','wrong_unit'])
def test_bad_primary_evidence_never_grants_floor(kind):
 e,r=example();p=e['weather']['wu_intraday_settlement_station_observation'];o=p['normalized_observations'][0]
 if kind=='future':o['observed_at_utc']='2026-09-08T05:00:00+00:00'
 if kind=='wrong_day':o['observed_at_utc']='2026-09-07T00:00:00+00:00'
 if kind=='wrong_station':o['observation_id']='OTHER'
 if kind=='wrong_unit':p['native_unit']='F'
 v=repair(e,r,AT)
 assert v['primary_observed_high_c'] is None and v['primary_proof_status']=='UNVERIFIED'
 assert v['probability_surface']['conditioning_floor_c'] is None


def test_ladder_gap_is_blocked_instead_of_normalized_away():
 e,r=example();e['probability_surface']['rows'][1]['interval_c']['low']=29.7
 assert repair(e,r,AT)['status']=='BLOCKED'


def test_fee_safe_size_retains_minimum_without_automatic_trade():
 v=plan([dict(price=.3,size=100)],[dict(price=.29,size=100)],5,.05,2,minimum_buy_usd=1,visible_fraction=1)
 assert v['status']=='RESEARCH_SIZE_AVAILABLE'
 assert v['requested_shares']>5 and v['remaining_after_share_fee']>=5
 assert v['reservation_usd']<=2 and v['entry_authorized'] is False


def test_no_bid_and_budget_overflow_are_hard_rejections():
 asks=[dict(price=.03,size=1000)]
 assert plan(asks,[],5,.05,2)['reason']=='no_immediate_exit_bids'
 assert plan(asks,[dict(price=.02,size=1000)],5,.05,.5)['reason']=='exit_safe_size_exceeds_budget'


def test_exit_depth_checked_for_entire_size():
 v=plan([dict(price=.03,size=1000)],[dict(price=.02,size=5)],5,.05,2,visible_fraction=1)
 assert v['status']=='BLOCKED' and v['reason']=='depth_insufficient'
