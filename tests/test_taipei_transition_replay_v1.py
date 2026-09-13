import pytest
from work.replay_taipei_transition_case_v1 import fill,valid_leg,exit_path,rules


def row(at='2026-09-08T06:00:00+00:00',bid=.8,size=5):
 return {'at':at,'generation':'g','archive_sha256':'a','quotes':[{'bucket_label':'32','side':'YES','capture_generation_id':'g','captured_at_utc':at,'book_timestamp':1788847200000,'fetch_status':'ok','book_hash':'h','token_id':'t','order_min_size':5,'min_tick':.01,'best_bid':bid,'best_ask':None,'bids_top':[] if bid is None else [{'price':bid,'size':size}],'asks_top':[]}]}


def test_fee_uses_archived_paper_contract_ceiling():
 result=fill([{'price':.03,'size':5}],5,True,.05,0,.01)
 assert result['fees']==.00728
 assert result['net']==pytest.approx(.15728)


def test_sell_does_not_require_opposite_ask():
 r=row();assert valid_leg(r,r['quotes'][0],False,5)
 with pytest.raises(ValueError,match='below_recorded_share_minimum'):
  valid_leg(r,r['quotes'][0],False,4.757333333333)


def test_no_bids_are_not_zero_price_fill():
 r=row(bid=None);path=exit_path([r],'2026-09-08T05:00:00+00:00','32','YES',5,.15728,.05)
 assert path[0]['status']=='UNAVAILABLE'
 assert 'pnl_scenario' not in path[0]
 assert all(v is None for v in rules(path,.03).values())


def test_depth_consumed_and_incomplete_fill_rejected():
 result=fill([{'price':.8,'size':5},{'price':.4,'size':45}],50,False,.05,0,.01)
 assert result['gross']/50==pytest.approx(.44)
 with pytest.raises(ValueError,match='insufficient_depth'):
  fill([{'price':.8,'size':5}],50,False,.05,0,.01)


def test_exit_never_uses_pre_entry_quote():
 r=row();assert exit_path([r],r['at'],'32','YES',5,.15,.05)==[]
