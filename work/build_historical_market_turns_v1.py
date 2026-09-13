#!/usr/bin/env python3
"""Archive lead/lag intervals and two-leg reversal book feasibility, not PnL."""
import argparse
from collections import Counter,defaultdict
from datetime import datetime,timezone
import gzip,hashlib,json,math,sys,tarfile
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.active_station_scope_v1 import PAUSED_STATIONS
from core.free_market_model_v2 import fingerprint,utc
from work.build_causal_weather_dataset_v1 import read_archive
from work.build_historical_heating_peak_v1 import require,quantile


def usable_quote(q,at,generation):
 try:
  require(q['capture_generation_id']==generation,'quote_generation')
  age=(utc(at)-utc(q['captured_at_utc'])).total_seconds()
  source=datetime.fromtimestamp(float(q['book_timestamp'])/1000,timezone.utc)
  require(0<=age<=300 and 0<=(utc(q['captured_at_utc'])-source).total_seconds()<=300,'quote_stale_or_future')
  require(q['fetch_status']=='ok' and q.get('book_hash') and q.get('token_id') and q.get('condition_id'),'quote_identity')
  bid,ask=q.get('best_bid'),q.get('best_ask')
  require(bid is not None and ask is not None and 0<float(bid)<=float(ask)<1,'quote_not_two_sided')
  require(q['bids_top'] and q['asks_top'],'book_levels_missing')
  require(abs(float(q['bids_top'][0]['price'])-float(bid))<1e-9 and abs(float(q['asks_top'][0]['price'])-float(ask))<1e-9,'book_top_mismatch')
  return True
 except (ValueError,KeyError,TypeError,OverflowError):return False


def consume(levels,quantity,buy):
 ordered=sorted(levels,key=lambda r:float(r['price']),reverse=not buy);left=quantity;value=0.
 for level in ordered:
  price,size=float(level['price']),float(level['size'])
  require(math.isfinite(price) and math.isfinite(size) and 0<price<1 and size>=0,'invalid_level')
  take=min(left,size);value+=take*price;left-=take
  if left<1e-9:break
 return value,left<1e-9


def reversal_book(before,after,at,generation):
 if not before or not after:return {'status':'MISSING_SIDE'}
 if not all(usable_quote(q,at,generation) for q in [before,after]):return {'status':'STALE_OR_INCOMPLETE_BOOK'}
 if before['condition_id']!=after['condition_id'] or before['side']==after['side']:return {'status':'CONTRACT_MISMATCH'}
 try:
  minimum=[float(q['order_min_size']) for q in [before,after]];require(all(math.isfinite(x) and x>0 for x in minimum),'minimum_unknown')
  quantity=max(5.,*minimum);exit_value,exit_full=consume(before['bids_top'],quantity,False);entry_cost,entry_full=consume(after['asks_top'],quantity,True)
  return dict(status='GROSS_BOOK_FEASIBLE_FEES_UNVERIFIED' if exit_full and entry_full else 'INSUFFICIENT_DEPTH',quantity=quantity,
   gross_exit_proceeds=exit_value,gross_entry_cost=entry_cost,gross_cash_change=exit_value-entry_cost,exit_full=exit_full,entry_full=entry_full,
   fee_verified=False,old_position_existence_verified=False,old_entry_cost_unknown=True,net_profit=None,
   simultaneous_execution_guaranteed=False,exit_token=before['token_id'],entry_token=after['token_id'])
 except (KeyError,ValueError,TypeError):return {'status':'MINIMUM_OR_LEVELS_INVALID'}


def lag_bounds(model_left,model_right,market_left,market_right):
 low=(utc(market_left)-utc(model_right)).total_seconds()/60
 high=(utc(market_right)-utc(model_left)).total_seconds()/60
 return dict(lower_minutes=low,upper_minutes=high,
  ordering='MODEL_FIRST' if low>0 else 'MARKET_FIRST' if high<0 else 'ORDER_UNRESOLVED_SAMPLING_OVERLAP')


def build(archive_dir,server_tar,output):
 require(not output.exists(),'output_exists');zones={r['icao']:r['tz'] for r in json.loads((ROOT/'config/free_forecast_plan_v1.json').read_text())['stations']};policy=json.loads((ROOT/'config/causal_weather_dataset_v1.json').read_text());events=defaultdict(list);receipts=[];rejects=Counter()
 for path in sorted(archive_dir.glob('*.gz')):
  s,receipt=read_archive(path,policy);receipts.append(receipt);at=s['generated_at_utc'];generation=s['capture_generation_id']
  if not 0<=(utc(at)-utc(s['captured_at_utc'])).total_seconds()<=300:rejects['generation_clock']+=1;continue
  for e in s['events']:
   if e['icao'] in PAUSED_STATIONS or e['icao']=='HKO' or e['icao'] not in zones:continue
   lead=(datetime.fromisoformat(e['local_date']).date()-utc(at).astimezone(ZoneInfo(zones[e['icao']])).date()).days
   if lead not in (0,1):rejects['event_outside_current_or_next_day']+=1;continue
   if e.get('capture_generation_id')!=generation:rejects['event_generation']+=1;continue
   surface=e.get('probability_surface') or {};prob=surface.get('rows') or []
   if surface.get('status')!='available' or not prob:rejects['surface_unavailable']+=1;continue
   if abs(sum(float(r['probability']) for r in prob)-1)>1e-5:rejects['probability_mass']+=1;continue
   ladder=e.get('market_ladder') or [];quotes={};ps={}
   for q in ladder:
    if q.get('event_slug')!=e['event_slug'] or q.get('capture_generation_id')!=generation:continue
    if q.get('side') not in ('YES','NO'):continue
    quotes[q['condition_id'],q['side']]=q
    if q['side']=='YES':
     matching=[r for r in prob if r['bucket_label']==q['bucket_label'] and r['interval_c']==q['bucket_interval_c']]
     if len(matching)==1:ps[q['condition_id']]=float(matching[0]['probability'])
   if not ps:continue
   winner=max(ps,key=lambda c:ps[c]);second=sorted(ps.values(),reverse=True)[1] if len(ps)>1 else 0
   events[e['icao'],e['local_date'],e['event_slug']].append(dict(at=at,generation=generation,probabilities=ps,quotes=quotes,
    model_favorite=winner if ps[winner]-second>1e-8 else None,archive_sha256=receipt['archive_sha256'],
    city=e['city'],weather=e.get('weather',{}),calibration_causality='NOT_REAUDITED'))
 flips=[];reversals=[];gaps=[]
 for key,series in sorted(events.items()):
  series.sort(key=lambda x:utc(x['at']))
  for i,(a,b) in enumerate(zip(series,series[1:]),1):
   gap=(utc(b['at'])-utc(a['at'])).total_seconds()/60;gaps.append(gap)
   if gap<=0 or gap>360:continue
   base=dict(station=key[0],local_date=key[1],event_slug=key[2],city=b['city'],model_change_left_utc=a['at'],model_change_right_utc=b['at'],gap_minutes=gap,
    source_archive_before=a['archive_sha256'],source_archive_after=b['archive_sha256'],model_cohort='saved_legacy_probability_surface',calibration_training_causality='NOT_REAUDITED')
   if a['model_favorite'] and b['model_favorite'] and a['model_favorite']!=b['model_favorite']:
    flips.append(dict(base,before_condition=a['model_favorite'],after_condition=b['model_favorite'],reversed_back_next_snapshot=i+1<len(series) and series[i+1]['model_favorite']==a['model_favorite']))
   for c in sorted(set(a['probabilities']) & set(b['probabilities'])):
    pa,pb=a['probabilities'][c],b['probabilities'][c]
    direction='YES_TO_NO' if pa>=.6 and pb<=.4 else 'NO_TO_YES' if pa<=.4 and pb>=.6 else None
    if not direction:continue
    old,new=('YES','NO') if direction=='YES_TO_NO' else ('NO','YES')
    execution=reversal_book(b['quotes'].get((c,old)),b['quotes'].get((c,new)),b['at'],b['generation'])
    q=b['quotes'].get((c,'YES'),{});record=dict(base,condition_id=c,bucket=q.get('bucket_label'),direction=direction,probability_before=pa,probability_after=pb,execution=execution,lag={'ordering':'INSUFFICIENT_QUOTES'})
    # Crossing is interval-censored; never interpolate an unseen price path.
    previous=None
    for sample in series:
     if utc(sample['at'])<utc(a['at']) or (utc(sample['at'])-utc(b['at'])).total_seconds()>21600:continue
     current_probability=sample['probabilities'].get(c)
     if utc(sample['at'])>utc(b['at']) and current_probability is not None and (current_probability>=.6 if direction=='YES_TO_NO' else current_probability<=.4):
      record['lag']={'ordering':'MODEL_REVERSED_BEFORE_MARKET_RESPONSE'};break
     quote=sample['quotes'].get((c,'YES'))
     if not quote or not usable_quote(quote,sample['at'],sample['generation']):continue
     midpoint=(float(quote['best_bid'])+float(quote['best_ask']))/2
     switched=midpoint<=.4 if direction=='YES_TO_NO' else midpoint>=.6
     if switched:
      if previous:
       record['lag']=lag_bounds(a['at'],b['at'],previous,quote['captured_at_utc'])
       record['market_crossing_left_utc']=previous;record['market_crossing_right_utc']=quote['captured_at_utc']
      else:record['lag']={'ordering':'ALREADY_CROSSED_AT_FIRST_USABLE_QUOTE'}
      break
     previous=quote['captured_at_utc']
    if record['lag']['ordering']=='INSUFFICIENT_QUOTES' and previous:record['lag']={'ordering':'CROSSING_NOT_OBSERVED_WITHIN_WINDOW'}
    record['profit_verified']=False;reversals.append(record)
 # Dense post-cooling milestones: freeze first/last/confirmation, never choose best historical entry.
 with tarfile.open(server_tar) as tar:
  manifest=json.load(tar.extractfile('receipt.json'));name='post_peak_upper_no_timing_price_v1/state.json';raw=tar.extractfile(name).read();entry=next(x for x in manifest['files'] if x['path']==name)
  require(hashlib.sha256(raw).hexdigest()==entry['sha256'],'timing_state_hash');state=json.loads(raw)
 dense=[];markers=Counter()
 for key,r in sorted(state['cases'].items()):
  if r['icao'] in PAUSED_STATIONS or r['icao']=='HKO':continue
  confirmation=r.get('confirmation')
  if not confirmation:continue
  samples=[r.get('first_seen'),r.get('last_pre_confirmation'),confirmation,*r.get('milestones',{}).values()]
  samples=[x for x in samples if isinstance(x,dict) and x.get('decision_at_utc')];samples.sort(key=lambda x:utc(x['decision_at_utc']))
  quotes=[]
  for x in samples:
   q=x.get('quote') or {};shares=q.get('fill_1usd_shares')
   if q.get('entry_executable') and shares is not None and shares<5:markers['flagged_1usd_sample_under_5_shares']+=1
   bid,ask=q.get('best_bid'),q.get('best_ask')
   if bid is None or ask is None or not 0<float(bid)<=float(ask)<1:continue
   if not q.get('captured_at_utc') or not 0<=(utc(x['decision_at_utc'])-utc(q['captured_at_utc'])).total_seconds()<=120:continue
   quotes.append(dict(decision_at_utc=x['decision_at_utc'],quote_at_utc=q['captured_at_utc'],bid=bid,ask=ask,mid=(bid+ask)/2,
    observed_at_utc=x.get('source_observed_at_utc'),source_status=x.get('source_status'),confirmed=x.get('confirmed_post_peak_cooling'),generation=x.get('capture_generation_id')))
  before=[q for q in quotes if utc(q['quote_at_utc'])<=utc(confirmation['decision_at_utc'])]
  after=[q for q in quotes if utc(q['quote_at_utc'])>utc(confirmation['decision_at_utc'])]
  dedup={q['quote_at_utc']:q for q in quotes};ordered=sorted(dedup.values(),key=lambda q:utc(q['quote_at_utc']))
  prev=None;cross=None
  for q in ordered:
   if q['mid']>=.6:
    cross=({'lower_minutes':(utc(prev['quote_at_utc'])-utc(confirmation['decision_at_utc'])).total_seconds()/60,
     'upper_minutes':(utc(q['quote_at_utc'])-utc(confirmation['decision_at_utc'])).total_seconds()/60} if prev else None);break
   prev=q
  dense.append(dict(case_id=key,station=r['icao'],local_date=r['local_date'],bucket=r['bucket_label'],token_id=r['token_id'],
   confirmation_at_utc=confirmation['decision_at_utc'],source=confirmation.get('source'),source_status=confirmation.get('source_status'),
   late_cross_observed_after_confirmation=r.get('late_cross_observed_after_confirmation'),
   quote_before=before[-1] if before else None,quote_after=after[0] if after else None,
   NO_midpoint_60pct_crossing_minutes_vs_confirmation=cross,quotes=ordered,
   execution_verified=False,reason='summary lacks exact order minimum, complete levels and fees; legacy executable flag not trusted'))
 report=dict(schema_version='historical_market_turns_v1',archive_files=len(receipts),event_station_days=len(events),snapshot_gap_minutes={'p10':quantile(gaps,.1),'median':quantile(gaps,.5),'p90':quantile(gaps,.9)},
  model_favorite_flips=len(flips),flip_station_days=len({(x['station'],x['local_date']) for x in flips}),flips_back_next_snapshot=sum(x['reversed_back_next_snapshot'] for x in flips),
  model_60_40_reversals=len(reversals),reversal_station_days=len({(x['station'],x['local_date']) for x in reversals}),
  lag_ordering=dict(Counter(x['lag']['ordering'] for x in reversals)),reversal_book_status=dict(Counter(x['execution']['status'] for x in reversals)),
  dense_confirmation_cases=len(dense),dense_station_days=len({(x['station'],x['local_date']) for x in dense}),legacy_marker_audit=dict(markers),
  exclusions=dict(rejects),shadow_only=True,orders_sent=False,profit_verified=False,
  limitations=['selected archive cadence is coarse','no new independent holdout','saved old model calibration causality not reaudited','price midpoint is not execution','position existence and fees unverified','dense observer only records selected NO upper buckets'])
 output.mkdir(parents=True)
 for name,data in [('favorite_flips',flips),('reversals',reversals),('cooling_timing',dense),('archive_receipts',receipts)]:
  (output/(name+'.jsonl.gz')).write_bytes(gzip.compress(b''.join(json.dumps(r,sort_keys=True).encode()+b'\n' for r in data),mtime=0))
 (output/'report.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n');print(json.dumps(report,indent=2))

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--archive-dir',type=Path,required=True);p.add_argument('--server-tar',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();build(a.archive_dir,a.server_tar,a.output)
