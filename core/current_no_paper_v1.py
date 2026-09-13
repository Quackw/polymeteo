"""Isolated forward paper wallet. No broker calls; full-depth FOK simulations."""
from copy import deepcopy
from datetime import datetime,time,timedelta
import hashlib,json,math
from zoneinfo import ZoneInfo
from core.final_bucket_no_shadow_v1 import ZONES,evaluate_event,fill,fresh,clock,number

POLICY={'version':'current_no_paper_v2','revision':'current_no_admission_repair_v6',
 'initial_cash_usd':100.,'max_entry_usd':5.,
 'max_open_positions':10,'min_gross_buy_usd':1.,'min_net_edge_per_share':.08,
 'min_reliable_entry_ask':.005,'require_full_exit_depth_at_entry':True,
 'require_calibrated_probability':True,'block_physically_reached_bucket_no':True,
 'require_native_settlement_authority_for_f':True,
 'require_timing_conditioning':True,'require_external_owner_clearance':True,
 'strategy_role':'DIAGNOSTIC_ONLY','new_paper_entries_allowed':False,
 'approved_primary_lane':'CALIBRATED_CURRENT_OR_NEXT_BUCKET_YES',
 'approved_secondary_lane':'POST_PEAK_UPPER_BUCKET_NO',
 'fee_scenario_rate':.05,'pending_ttl_seconds':900,'paper_only':True,
 'live_orders_allowed':False,'main_portfolio_influence':False,'take_profit_25_rule':False}

def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,allow_nan=False).encode()).hexdigest()

def initial(at):
 return dict(schema_version=POLICY['version'],activation_utc=at.isoformat(),cash_usd=100.,
             positions={},pending={},seen_inputs=[],realized_pnl_usd=0.,last_marks={})

def size_for(book):
 try:minimum=float(book['order_min_size'])
 except (ValueError,TypeError,KeyError):return None
 if not math.isfinite(minimum) or minimum<=0:return None
 levels=book.get('asks_top') or []
 if not fill(levels,1,True):return None
 gross=qty=0.
 for l in sorted(levels,key=lambda x:x['price']):
  n=min(l['size'],max(0.,(1.-gross)/l['price']));qty+=n;gross+=n*l['price']
  if gross>=1.-1e-9:break
 if gross<1.-1e-9:return None
 return math.ceil(max(minimum,qty)-1e-9)

def interval_contains(interval,value):
 if not isinstance(interval,dict) or not number(value):return False
 low,high=interval.get('low'),interval.get('high')
 if low is not None and (not number(low) or value<low-1e-9):return False
 if high is not None and (not number(high) or value>=high-1e-9):return False
 return low is not None or high is not None

def settlement_authority(event):
 """Describe the source allowed to interpret a reached market bucket.

 Operational airport observations remain useful for fast detection.  They do
 not acquire settlement authority through a C/F conversion.
 """
 weather=event.get('weather') or {};a=weather.get('settlement_source_authority') or {}
 unit=str(event.get('market_unit') or '').upper()
 proven=bool(a.get('status')=='PROVEN' and str(a.get('native_unit') or '').upper()==unit
  and a.get('contract_hash') and a.get('event_slug')==event.get('event_slug'))
 same_role=bool(a.get('running_daily_max_role') and
  a.get('running_daily_max_role')==a.get('official_settlement_role'))
 return dict(status='PROVEN' if proven else 'UNPROVEN',provider=a.get('provider'),
  native_unit=a.get('native_unit'),running_daily_max_role=a.get('running_daily_max_role'),
  official_settlement_role=a.get('official_settlement_role'),
  running_max_is_settlement_authorized=proven and same_role,
  operational_value_decision_influence=False)

def delivery_latency(event,at):
 weather=event.get('weather') or {};h=weather.get('heating_inputs') or {}
 t=(h.get('fields') or {}).get('temperature_c') or {}
 observed,received=clock(t.get('observed_at_utc')),clock(t.get('received_at_utc'))
 b=(event.get('ladder_roles') or {}).get('current_no') or {};book=clock(b.get('received_at_utc'))
 def seconds(later,earlier):
  return None if not later or not earlier or later<earlier else round((later-earlier).total_seconds(),3)
 observation_to_receipt=seconds(received,observed)
 fast=weather.get('fast_operational_observation') or {}
 fast_observed=clock(fast.get('observation_at_utc'))
 fast_received=clock(fast.get('received_at_utc'))
 fast_observation_to_receipt=seconds(fast_received,fast_observed)
 return dict(
  observation_to_receipt_seconds=observation_to_receipt,
  receipt_to_decision_seconds=seconds(at,received),
  observation_to_decision_seconds=seconds(at,observed),
  receipt_to_book_seconds=seconds(book,received),
  book_to_decision_seconds=seconds(at,book),
  observation_latency_sla_seconds=300,
  observation_latency_sla_status=(
   'PASS' if number(observation_to_receipt) and observation_to_receipt<=300
   else 'FAIL' if number(observation_to_receipt) else 'NO_EVIDENCE'),
  fast_source=fast.get('source'),
  fast_observation_at_utc=fast.get('observation_at_utc'),
  fast_received_at_utc=fast.get('received_at_utc'),
  fast_temperature_c=fast.get('temperature_c'),
  fast_observation_to_receipt_seconds=fast_observation_to_receipt,
  fast_receipt_to_decision_seconds=seconds(at,fast_received),
  fast_observation_latency_sla_status=(
   'PASS' if number(fast_observation_to_receipt) and fast_observation_to_receipt<=300
   else 'FAIL' if number(fast_observation_to_receipt) else 'NO_EVIDENCE'),
  fast_observation_lead_vs_primary_seconds=(
   round((fast_observed-observed).total_seconds(),3)
   if fast_observed and observed else None),
  fast_operational_decision_influence=False)

def timing_context(event,at):
 s=event.get('icao');zone=ZoneInfo(ZONES[s])
 local=at.astimezone(zone);weather=event.get('weather') or {}
 current=weather.get('current_temp_c');running=weather.get('running_daily_max_c')
 peak=clock(weather.get('high_water_observed_at_utc'))
 end=datetime.combine(local.date()+timedelta(days=1),time(),zone)
 return dict(local_decision_time=local.isoformat(),remaining_local_day_minutes=max(0.,(end-at).total_seconds()/60),
  current_temperature_c=current,running_daily_max_c=running,
  cooling_from_running_max_c=(running-current if number(running) and number(current) else None),
  high_water_observed_at_utc=peak.isoformat() if peak else None,
  minutes_since_high_water=((at-peak).total_seconds()/60 if peak and peak<=at else None),
  high_water_matches_local_day=bool(peak and peak.astimezone(zone).date()==local.date()))

def timing_calibrated(event):
 f=event.get('final_bucket_probabilities') or {};c=f.get('timing_conditioning') or {}
 return bool(isinstance(c,dict) and c.get('status')=='VALIDATED' and
  c.get('station')==event.get('icao') and c.get('local_date')==event.get('local_date'))

def external_owner_conflict(event,external_open_exposures=()):
 exposure=str(event.get('icao'))+'|'+str(event.get('local_date'))
 if exposure in set(external_open_exposures or ()):return True
 if event.get('active_position_exit_observation') is True:return True
 return any(isinstance(q,dict) and q.get('active_paper_position') is True
  for q in (event.get('retained_position_quotes') or []))

def candidate(event,at,active,external_open_exposures=(),external_owner_registry_status='PROVEN'):
 e=deepcopy(event);b=(e.get('ladder_roles') or {}).get('current_no') or {};size=size_for(b)
 if size is None:return dict(status='BLOCKED',reason='MINIMUM_NOTIONAL_OR_SIZE_UNAVAILABLE')
 original=b.get('order_min_size');b['order_min_size']=size
 r=evaluate_event(e,at,active);r['exchange_minimum_size']=original
 authority=settlement_authority(e);r['settlement_source_authority']=authority
 r['delivery_latency']=delivery_latency(e,at)
 if r.get('entry') and r['entry']['gross_usd']<1.-1e-9:
  r.update(status='BLOCKED',reason='MINIMUM_GROSS_NOTIONAL')
 if r.get('status')!='SHADOW_CANDIDATE':return r
 reasons=[];f=e.get('final_bucket_probabilities') or {};weather=e.get('weather') or {}
 context=timing_context(e,at);r['late_day_context']=context
 if f.get('calibration_validated') is not True:reasons.append('MODEL_CALIBRATION_NOT_VALIDATED')
 if not timing_calibrated(e):reasons.append('CURRENT_NO_TIMING_CONDITIONING_NOT_CALIBRATED')
 if not context['high_water_matches_local_day']:reasons.append('LOCAL_DAY_HIGH_WATER_NOT_PROVEN')
 interval=r.get('interval_c')
 if interval_contains(interval,weather.get('running_daily_max_c')):
  reasons.append('CURRENT_NO_BUCKET_ALREADY_REACHED' if authority['running_max_is_settlement_authorized']
   else 'CURRENT_NO_OPERATIONAL_REACH_WITHOUT_SETTLEMENT_AUTHORITY')
 if (e.get('market_unit')=='F' and POLICY['require_native_settlement_authority_for_f']
     and not (authority['status']=='PROVEN' and authority['provider']=='NOAA_WRH'
             and authority['native_unit']=='F')):
  reasons.append('NATIVE_F_SETTLEMENT_AUTHORITY_NOT_PROVEN')
 asks=b.get('asks_top') or []
 if asks and min(x['price'] for x in asks)<POLICY['min_reliable_entry_ask']:
  reasons.append('ASK_BELOW_RELIABLE_ENTRY_FLOOR')
 exit_now=r.get('exit_now')
 if not exit_now or not exit_now.get('full'):
  reasons.append('FULL_EXIT_DEPTH_NOT_PROVEN_AT_ENTRY')
 if external_owner_registry_status!='PROVEN':
  reasons.append('EXTERNAL_OWNER_REGISTRY_UNAVAILABLE')
 if external_owner_conflict(e,external_open_exposures):
  reasons.append('EXTERNAL_PAPER_OWNER_POSITION_CONFLICT')
 r['paper_admission_reasons']=reasons
 r['paper_admission_revision']=POLICY['revision']
 if reasons:r.update(status='BLOCKED',reason=reasons[0])
 return r

def final_p(event,position,at):
 if not fresh(event.get('captured_at_utc'),at,180) or event.get('source_missing'):return None
 t=((event.get('weather') or {}).get('heating_inputs') or {}).get('fields',{}).get('temperature_c',{})
 if not (t.get('status')=='FRESH' and t.get('station')==position['station'] and fresh(t.get('observed_at_utc'),at,1800) and clock(t.get('received_at_utc')) and clock(t['observed_at_utc'])<=clock(t['received_at_utc'])<=at):return None
 f=event.get('final_bucket_probabilities') or {};rows=f.get('rows') or []
 if f.get('probability_target')!='FINAL_BUCKET' or f.get('status')!='AVAILABLE_RESEARCH':return None
 if f.get('calibration_validated') is not True or not timing_calibrated(event):return None
 if not rows or any(not number(r.get('yes_probability')) or not 0<=r['yes_probability']<=1 for r in rows):return None
 if abs(sum(r['yes_probability'] for r in rows)-1)>.001:return None
 match=[r for r in rows if r.get('bucket_label')==position['bucket_label'] and r.get('interval_c')==position['interval_c']]
 if len(match)!=1:return None
 if not number(match[0].get('no_probability')) or abs(match[0]['no_probability']-(1-match[0]['yes_probability']))>1e-8:return None
 return 1-match[0]['yes_probability']

def held_book(event,position,at):
 books=list(event.get('market_ladder') or [])+list((event.get('ladder_roles') or {}).values())+list(event.get('retained_position_quotes') or [])
 valid=[b for b in books if isinstance(b,dict) and b.get('token_id')==position['token_id']
  and b.get('condition_id')==position['condition_id'] and b.get('side')=='NO'
  and b.get('event_slug')==position['event_slug'] and b.get('bucket_interval_c')==position['interval_c']
  and b.get('fetch_status')=='ok' and fresh(b.get('received_at_utc'),at,180)
  and b.get('capture_generation_id')==event.get('capture_generation_id')]
 return max(valid,key=lambda b:b['received_at_utc'],default=None)

def settlement(position,cache,at):
 r=cache.get(position['event_slug']) or {};p=(r.get('token_settlements') or {}).get(position['token_id'])
 checked=clock(r.get('checked_at_utc'));closed=clock(r.get('closed_time'))
 if (r.get('resolution_status')=='resolved' and r.get('event_slug',position['event_slug'])==position['event_slug']
     and number(p) and p in (0,1) and checked and closed and
     clock(position['opened_at'])<closed<=checked<=at):
  return dict(payout=p,checked_at=checked.isoformat(),closed_at=closed.isoformat(),source_sha256=digest(r))
 return None

def step(state,snapshot,scope,cache,at):
 state=deepcopy(state);actions=[];marks={};active=scope.get('active_stations',[])
 if scope.get('live_orders_allowed') is not False:raise ValueError('PAPER_SCOPE_REQUIRED')
 events=snapshot.get('events') or [];events=list(events.values()) if isinstance(events,dict) else events
 byevent={e['event_slug']:e for e in events}
 def record(action,**kwargs):actions.append(dict(action=action,at=at.isoformat(),**kwargs))
 def close(p,net,reason,evidence):
  pnl=net-p['entry_total_usd'];state['cash_usd']+=net;state['realized_pnl_usd']+=pnl
  p.update(status='CLOSED',closed_at=at.isoformat(),exit_net_usd=net,realized_pnl_usd=pnl,close_reason=reason,close_evidence=evidence)
  record('CLOSE',position_id=p['id'],reason=reason,net_usd=net,pnl_usd=pnl,evidence=evidence)
 for p in state['positions'].values():
  if p['status']!='OPEN':continue
  settled=settlement(p,cache,at)
  if settled:
   close(p,p['shares']*settled['payout'],'EXACT_TOKEN_SETTLEMENT',settled);continue
  e=byevent.get(p['event_slug'],{});b=held_book(e,p,at);f=fill(b.get('bids_top'),p['shares'],False) if b else None
  if not f or not f['full']:
   marks[p['id']]=dict(status='NO_FULL_EXIT_DEPTH');p.pop('exit_signal',None);continue
  marks[p['id']]=dict(status='EXECUTABLE_SIMULATION',net_usd=f['net_usd'],unrealized_pnl_usd=f['net_usd']-p['entry_total_usd'],book_at=b['received_at_utc'])
  prob=final_p(e,p,at)
  if prob is None:
   p.pop('exit_signal',None);continue
  if f['net_usd']>=prob*p['shares']:
   sig=p.get('exit_signal')
   if sig and clock(b['received_at_utc'])>clock(sig) and (at-clock(sig)).total_seconds()<=POLICY['pending_ttl_seconds']:
    close(p,f['net_usd'],'REMAINING_EDGE_EXIT',dict(fill=f,book_at=b['received_at_utc'],signal_at=sig,model_no_probability=prob));marks.pop(p['id'],None)
   elif not sig or (at-clock(sig)).total_seconds()>POLICY['pending_ttl_seconds']:
    p['exit_signal']=at.isoformat();record('EXIT_PENDING',position_id=p['id'])
  else:p.pop('exit_signal',None)
 # No import of historical candidates; each entry must start with a new post-activation capture.
 for e in events:
  s=e.get('icao');key=str(s)+'|'+str(e.get('local_date'))
  if s not in active or key in state['positions']:continue
  if (cache.get(e.get('event_slug')) or {}).get('resolution_status')=='resolved':continue
  capture=clock(e.get('captured_at_utc'))
  if not capture or capture<=clock(state['activation_utc']):continue
  c=candidate(e,at,active,scope.get('external_open_exposures') or (),
   scope.get('external_owner_registry_status','UNAVAILABLE'))
  if (c.get('status')=='SHADOW_CANDIDATE' and
      scope.get('current_bucket_no_new_entries_allowed') is not True):
   c.update(status='BLOCKED',reason='CURRENT_BUCKET_NO_DIAGNOSTIC_ONLY')
   c.setdefault('paper_admission_reasons',[]).append('CURRENT_BUCKET_NO_DIAGNOSTIC_ONLY')
  if c.get('status')!='SHADOW_CANDIDATE':
   if c.get('reason') not in ('STALE_EVENT','STALE_NO_BOOK'):state['pending'].pop(key,None)
   record('NO_ENTRY',station=s,day=e.get('local_date'),reason=c.get('reason',c.get('status')),
    paper_admission_reasons=c.get('paper_admission_reasons'),
    settlement_source_authority=c.get('settlement_source_authority'),
    delivery_latency=c.get('delivery_latency'),late_day_context=c.get('late_day_context'))
   continue
  prior=state['pending'].get(key)
  if prior and (prior['token_id']!=c['token_id'] or (at-clock(prior['signal_at'])).total_seconds()>POLICY['pending_ttl_seconds']):
   state['pending'].pop(key,None);prior=None
  if not prior:
   state['pending'][key]=dict(signal_at=at.isoformat(),token_id=c['token_id'],p_no=c['model_no_probability'],evidence=c)
   record('ENTRY_PENDING',station=s,day=e['local_date'],candidate=c);continue
  if clock(c['book_received_time'])<=clock(prior['signal_at']):continue
  cost=c['entry']['net_usd'];shares=c['minimum_order_size'];p_no=min(prior['p_no'],c['model_no_probability'])
  if p_no-cost/shares<.08:
   state['pending'].pop(key,None);record('NO_ENTRY',station=s,reason='EDGE_GONE_ON_NEXT_BOOK');continue
  if sum(p['status']=='OPEN' for p in state['positions'].values())>=10 or cost>state['cash_usd']:
   record('NO_ENTRY',station=s,reason='PAPER_CAPITAL_LIMIT');continue
  p=dict(id=key,station=s,day=e['local_date'],event_slug=e['event_slug'],token_id=c['token_id'],condition_id=c['condition_id'],
    bucket_label=c['bucket_label'],interval_c=c['interval_c'],market_unit=c['market_unit'],side='NO',status='OPEN',shares=shares,
    opened_at=at.isoformat(),signal_at=prior['signal_at'],entry_total_usd=cost,entry_evidence=c,signal_evidence=prior['evidence'],
    fees_status='SCENARIO_NOT_VERIFIED_MARKET_FEES',fill_status='PUBLIC_DEPTH_FOK_SIMULATION_NOT_EXCHANGE_FILL')
  state['positions'][key]=p;state['cash_usd']-=cost;state['pending'].pop(key,None)
  record('OPEN',position_id=key,position=p)
 # Expire unattended pending ideas, including paused cities, without touching existing positions.
 state['pending']={k:v for k,v in state['pending'].items() if (at-clock(v['signal_at'])).total_seconds()<=POLICY['pending_ttl_seconds']}
 state['last_marks']=marks;state['updated_at']=at.isoformat()
 assert state['cash_usd']>=-1e-8
 open_cost=sum(p['entry_total_usd'] for p in state['positions'].values() if p['status']=='OPEN')
 assert abs(state['cash_usd']+open_cost-100.-state['realized_pnl_usd'])<1e-6,'ACCOUNTING_IDENTITY'
 return state,actions
