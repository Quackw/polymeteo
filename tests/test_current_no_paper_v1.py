from datetime import timedelta
from copy import deepcopy
import json,sqlite3
import pytest
from test_final_bucket_no_shadow_v1 import event,NOW
from core.current_no_paper_v1 import initial,step,candidate
SCOPE={'active_stations':['WSSS'],'live_orders_allowed':False,
       'external_owner_registry_status':'PROVEN','external_open_exposures':[],
       'current_bucket_no_new_entries_allowed':True}
def admissible_event():
 e=event();w=e['weather'];w.update(current_temp_c=31.,running_daily_max_c=31.,high_water_observed_at_utc=NOW.isoformat())
 w['settlement_source_authority']={
  'status':'PROVEN','provider':'WU','native_unit':'C','contract_hash':'h',
  'event_slug':'e','running_daily_max_role':'wu_daily_observations',
  'official_settlement_role':'wu_daily_observations'}
 w['heating_inputs']['fields']['temperature_c']['value']=31.
 f=e['final_bucket_probabilities'];f['calibration_validated']=True
 f['timing_conditioning']={'status':'VALIDATED','station':'WSSS','local_date':'2026-09-09'}
 return e
def snap(t=0,bid=.3):
 e=admissible_event();stamp=(NOW+timedelta(seconds=t)).isoformat();e['captured_at_utc']=stamp
 b=e['ladder_roles']['current_no'];b['received_at_utc']=stamp;b['bids_top']=[{'price':bid,'size':20}]
 return {'events':[e]}
def advance(s,t,bid=.3,cache=None,scope=SCOPE):return step(s,snap(t,bid),scope,cache or {},NOW+timedelta(seconds=t))
def opened():
 s,_=advance(initial(NOW-timedelta(seconds=1)),0)
 s,a=advance(s,60);assert any(x['action']=='OPEN' for x in a)
 return s

def test_prospective_and_no_duplicate():
 s,_=advance(initial(NOW),0);assert not s['pending']
 s,_=advance(s,60);assert not s['positions'] and s['pending']
 s,_=advance(s,120);assert len(s['positions'])==1
 cash=s['cash_usd'];s,_=advance(s,120);s,_=advance(s,180)
 assert len(s['positions'])==1 and s['cash_usd']==cash

def test_current_bucket_no_is_diagnostic_only_when_strategy_policy_blocks_entries():
 s,a=advance(initial(NOW-timedelta(seconds=1)),0,
  scope={**SCOPE,'current_bucket_no_new_entries_allowed':False})
 assert not s['pending'] and not s['positions']
 row=next(x for x in a if x['action']=='NO_ENTRY')
 assert row['reason']=='CURRENT_BUCKET_NO_DIAGNOSTIC_ONLY'
 assert 'CURRENT_BUCKET_NO_DIAGNOSTIC_ONLY' in row['paper_admission_reasons']

def test_blocked_decision_retains_authority_and_latency_diagnostics():
 e=admissible_event();e['final_bucket_probabilities']['calibration_validated']=False
 s,a=step(initial(NOW-timedelta(seconds=1)),{'events':[e]},SCOPE,{},NOW)
 row=next(x for x in a if x['action']=='NO_ENTRY')
 assert row['reason']=='MODEL_CALIBRATION_NOT_VALIDATED'
 assert row['settlement_source_authority']['status']=='PROVEN'
 assert row['delivery_latency']['observation_latency_sla_status']=='PASS'

def test_no_price_edge_still_retains_delivery_diagnostics():
 e=admissible_event();e['ladder_roles']['current_no']['asks_top']=[{'price':.8,'size':20}]
 r=candidate(e,NOW,['WSSS'])
 assert r['status']=='NO_PRICE_EDGE'
 assert r['settlement_source_authority']['status']=='PROVEN'
 assert r['delivery_latency']['observation_latency_sla_status']=='PASS'

def test_minimum_notional_and_depth():
 e=admissible_event();b=e['ladder_roles']['current_no'];b['asks_top']=[{'price':.19,'size':20}]
 c=candidate(e,NOW,['WSSS']);assert c['minimum_order_size']==6 and c['entry']['gross_usd']==pytest.approx(1.14)
 b['asks_top'][0]['size']=5;assert candidate(e,NOW,['WSSS'])['status']=='BLOCKED'

def test_paper_admission_blocks_the_three_loss_mechanism():
 e=event();w=e['weather'];w.update(current_temp_c=32.,running_daily_max_c=32.,high_water_observed_at_utc=NOW.isoformat())
 r=candidate(e,NOW,['WSSS'])
 assert r['status']=='BLOCKED' and r['reason']=='MODEL_CALIBRATION_NOT_VALIDATED'
 assert 'CURRENT_NO_TIMING_CONDITIONING_NOT_CALIBRATED' in r['paper_admission_reasons']
 assert 'CURRENT_NO_OPERATIONAL_REACH_WITHOUT_SETTLEMENT_AUTHORITY' in r['paper_admission_reasons']
 assert r['late_day_context']['cooling_from_running_max_c']==0

def test_reached_bucket_remains_blocked_even_with_validated_timing():
 e=admissible_event();e['weather'].update(current_temp_c=31.,running_daily_max_c=32.)
 r=candidate(e,NOW,['WSSS'])
 assert r['reason']=='CURRENT_NO_BUCKET_ALREADY_REACHED'

def test_native_f_requires_exact_noaa_authority_and_does_not_promote_converted_operational_reach():
 e=admissible_event();e['icao']='KAUS';e['market_unit']='F';e['local_date']='2026-09-09'
 e['weather']['heating_inputs']['fields']['temperature_c']['station']='KAUS'
 e['weather']['settlement_source_authority']={
  'status':'PROVEN','provider':'NOAA_WRH','native_unit':'F','contract_hash':'h',
  'event_slug':'e','running_daily_max_role':'accumulated_noaa_metar',
  'official_settlement_role':'noaa_wrh_timeseries_temp'}
 e['final_bucket_probabilities']['timing_conditioning']['station']='KAUS'
 e['final_bucket_probabilities']['rows'][0]['interval_c']={'low':31.9444444444,'high':33.0555555556}
 e['ladder_roles']['current_no']['bucket_interval_c']={'low':31.9444444444,'high':33.0555555556}
 e['weather']['running_daily_max_c']=32.
 r=candidate(e,NOW,['KAUS'])
 assert r['reason']=='CURRENT_NO_OPERATIONAL_REACH_WITHOUT_SETTLEMENT_AUTHORITY'
 assert r['settlement_source_authority']['status']=='PROVEN'
 assert r['settlement_source_authority']['running_max_is_settlement_authorized'] is False

 e['weather']['settlement_source_authority']['provider']='WU'
 r=candidate(e,NOW,['KAUS'])
 assert 'NATIVE_F_SETTLEMENT_AUTHORITY_NOT_PROVEN' in r['paper_admission_reasons']

def test_delivery_latency_is_retained_and_sla_is_explicit():
 e=admissible_event();t=e['weather']['heating_inputs']['fields']['temperature_c']
 t['observed_at_utc']=(NOW-timedelta(seconds=240)).isoformat()
 t['received_at_utc']=(NOW-timedelta(seconds=30)).isoformat()
 r=candidate(e,NOW,['WSSS'])
 assert r['delivery_latency']['observation_to_receipt_seconds']==210
 assert r['delivery_latency']['observation_latency_sla_status']=='PASS'
 t['observed_at_utc']=(NOW-timedelta(seconds=600)).isoformat()
 r=candidate(e,NOW,['WSSS'])
 assert r['delivery_latency']['observation_latency_sla_status']=='FAIL'

def test_fast_omo_latency_is_measured_but_never_promoted():
 e=admissible_event();e['weather']['fast_operational_observation']={
  'source':'NOAA_MADIS_OMO','observation_at_utc':(NOW-timedelta(seconds=90)).isoformat(),
  'received_at_utc':(NOW-timedelta(seconds=30)).isoformat(),'temperature_c':31.2,
  'decision_influence':False}
 r=candidate(e,NOW,['WSSS'])
 assert r['delivery_latency']['fast_observation_to_receipt_seconds']==60
 assert r['delivery_latency']['fast_observation_latency_sla_status']=='PASS'
 assert r['delivery_latency']['fast_operational_decision_influence'] is False

def test_omo_report_loader_requires_exact_identity_and_fresh_clock(tmp_path):
 from work.run_current_no_paper_v1 import load_fast_omo_context
 p=tmp_path/'omo.json';p.write_text(json.dumps({
  'generated_at_utc':NOW.isoformat(),'cities':[{'station':'KAUS','sources':{'omo':{
   'identity':'EXACT_STATION_CODE_NOT_SETTLEMENT_AUTHORITY',
   'observation_time':(NOW-timedelta(seconds=90)).isoformat(),
   'first_seen':(NOW-timedelta(seconds=30)).isoformat(),'temperature_c':31.2}}}]}))
 r=load_fast_omo_context(p,NOW)
 assert r['status']=='PROVEN' and r['stations']['KAUS']['decision_influence'] is False
 p.write_text(json.dumps({'generated_at_utc':NOW.isoformat(),'cities':[{'station':'KAUS','sources':{'omo':{
  'identity':'UNPROVEN','observation_time':NOW.isoformat(),'first_seen':NOW.isoformat(),'temperature_c':31.2}}}]}))
 assert load_fast_omo_context(p,NOW)['status']=='NO_EVIDENCE'

def test_yes_no_policy_fixes_yes_primary_and_current_no_diagnostic(tmp_path):
 from work.run_current_no_paper_v1 import load_yes_no_strategy_policy
 from pathlib import Path
 source=Path(__file__).resolve().parents[1]/'config/yes_no_strategy_policy_v1.json'
 p=tmp_path/'policy.json';p.write_bytes(source.read_bytes())
 policy,sha=load_yes_no_strategy_policy(p)
 assert policy['primary_lane']['side']=='YES'
 assert policy['secondary_lane']['strategy']=='POST_PEAK_UPPER_BUCKET_NO'
 assert policy['prohibited_lane']['new_paper_entries_allowed'] is False
 assert len(sha)==64

def test_reliable_price_exit_depth_and_owner_clearance_are_required():
 e=admissible_event();b=e['ladder_roles']['current_no'];b['asks_top']=[{'price':.001,'size':2000}]
 r=candidate(e,NOW,['WSSS'])
 assert 'ASK_BELOW_RELIABLE_ENTRY_FLOOR' in r['paper_admission_reasons']
 e=admissible_event();e['ladder_roles']['current_no']['bids_top']=[]
 r=candidate(e,NOW,['WSSS'])
 assert 'FULL_EXIT_DEPTH_NOT_PROVEN_AT_ENTRY' in r['paper_admission_reasons']
 e=admissible_event();r=candidate(e,NOW,['WSSS'],['WSSS|2026-09-09'])
 assert 'EXTERNAL_PAPER_OWNER_POSITION_CONFLICT' in r['paper_admission_reasons']

def test_missing_owner_registry_fails_closed():
 r=candidate(admissible_event(),NOW,['WSSS'],external_owner_registry_status='STALE')
 assert 'EXTERNAL_OWNER_REGISTRY_UNAVAILABLE' in r['paper_admission_reasons']

def test_exit_next_book_even_paused_and_accounting():
 s=opened();s,_=advance(s,120,.7);assert s['positions']['WSSS|2026-09-09']['status']=='OPEN'
 s,_=advance(s,180,.7,scope={**SCOPE,'active_stations':[]})
 p=s['positions']['WSSS|2026-09-09'];assert p['close_reason']=='REMAINING_EDGE_EXIT'
 assert s['cash_usd']==pytest.approx(100+s['realized_pnl_usd'])

@pytest.mark.parametrize('payout',[0,1])
def test_exact_settlement(payout):
 s=opened();r={'resolution_status':'resolved','closed_time':(NOW+timedelta(seconds=90)).isoformat(),'checked_at_utc':(NOW+timedelta(seconds=120)).isoformat(),'token_settlements':{'n':payout}}
 s,_=advance(s,120,cache={'e':r});p=s['positions']['WSSS|2026-09-09']
 assert p['exit_net_usd']==5*payout and s['cash_usd']==pytest.approx(100+p['realized_pnl_usd'])
 s2,_=advance(s,180,cache={'e':r});assert s2['cash_usd']==s['cash_usd']

def test_wrong_token_and_future_settlement_not_used():
 s=opened();r={'resolution_status':'resolved','closed_time':(NOW+timedelta(seconds=90)).isoformat(),'checked_at_utc':(NOW+timedelta(seconds=500)).isoformat(),'token_settlements':{'n':1}}
 s,_=advance(s,120,cache={'e':r});assert s['positions']['WSSS|2026-09-09']['status']=='OPEN'
 r['checked_at_utc']=(NOW+timedelta(seconds=120)).isoformat();r['token_settlements']={'wrong':1}
 s,_=advance(s,120,cache={'e':r});assert s['positions']['WSSS|2026-09-09']['status']=='OPEN'

def test_resolved_no_new_entry():
 s,_=advance(initial(NOW-timedelta(seconds=1)),0,cache={'e':{'resolution_status':'resolved'}});assert not s['pending']

def test_stale_no_exit():
 s=opened();s,_=step(s,snap(0,.8),SCOPE,{},NOW+timedelta(seconds=400))
 assert s['positions']['WSSS|2026-09-09']['status']=='OPEN' and not s['positions']['WSSS|2026-09-09'].get('exit_signal')

def test_uncalibrated_refresh_cannot_trigger_model_exit():
 s=opened();e=admissible_event();e['final_bucket_probabilities']['calibration_validated']=False
 stamp=(NOW+timedelta(seconds=120)).isoformat();e['captured_at_utc']=stamp
 e['ladder_roles']['current_no']['received_at_utc']=stamp;e['ladder_roles']['current_no']['bids_top']=[{'price':.9,'size':20}]
 s,a=step(s,{'events':[e]},SCOPE,{},NOW+timedelta(seconds=120))
 assert s['positions']['WSSS|2026-09-09']['status']=='OPEN'
 assert not any(x['action'] in ('EXIT_PENDING','CLOSE') for x in a)

def test_runner_restart_and_code_guard(tmp_path,monkeypatch):
 from work import run_current_no_paper_v1 as runner
 from pathlib import Path
 root=Path(__file__).resolve().parents[1]
 for name in ['core/current_no_paper_v1.py','core/final_bucket_no_shadow_v1.py','work/run_current_no_paper_v1.py']:
  p=tmp_path/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((root/name).read_bytes())
 (tmp_path/'config').mkdir();(tmp_path/'config/paper_city_scope_v1.json').write_text(json.dumps(SCOPE))
 (tmp_path/'config/yes_no_strategy_policy_v1.json').write_bytes(
  (root/'config/yes_no_strategy_policy_v1.json').read_bytes())
 p=tmp_path/'outputs/atomic_probability_passport/latest.json';p.parent.mkdir(parents=True);p.write_text(json.dumps(snap()))
 owner=tmp_path/'outputs/operator_paper_portfolio_v1/latest.json';owner.parent.mkdir(parents=True);owner.write_text(json.dumps({'generated_at_utc':NOW.isoformat(),'levels':{}}))
 class Clock:
  current=NOW
  @classmethod
  def now(cls,*_):return cls.current
 monkeypatch.setattr(runner,'datetime',Clock)
 out=tmp_path/'paper';runner.run(tmp_path,out,False)
 for t in (60,120):
  Clock.current=NOW+timedelta(seconds=t);p.write_text(json.dumps(snap(t)));runner.run(tmp_path,out,False)
 runner.run(tmp_path,out,False)
 with sqlite3.connect(out/'paper.sqlite') as db:
  assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
  actions=[json.loads(r[0]) for r in db.execute('select body from actions')]
  assert sum(a['action']=='OPEN' for a in actions)==0
  assert any(a.get('reason')=='CURRENT_BUCKET_NO_DIAGNOSTIC_ONLY' for a in actions)
  db.execute("update meta set v='wrong'")
 with pytest.raises(ValueError,match='CODE_IDENTITY'):runner.run(tmp_path,out,False)

def test_signal_survives_slow_passport_but_entry_needs_fresh_quote():
 s,_=advance(initial(NOW-timedelta(seconds=1)),0)
 s,_=step(s,snap(0),SCOPE,{},NOW+timedelta(seconds=240))
 assert s['pending'] and not s['positions']
 s,_=advance(s,300);assert len(s['positions'])==1
