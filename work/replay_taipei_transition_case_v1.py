"""Read-only diagnostic of a selected Taipei case. Never a strategy backtest."""
from pathlib import Path
from datetime import datetime, timezone
import json,math,hashlib,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core.free_paper_strategies_v2 import fee_upper


def fill(levels,quantity,buy,rate,ticks,tick):
 require(ticks==0,"no_unrecorded_price_changes")
 left=quantity;gross=fees=0.
 for level in sorted(levels,key=lambda x:float(x["price"]),reverse=not buy):
  price,size=float(level["price"]),float(level["size"])
  require(math.isfinite(price) and 0<price<1 and math.isfinite(size) and size>=0,"invalid_level")
  take=min(left,size);gross+=take*price;fees+=fee_upper(take,price,rate);left-=take
  if left<1e-9:break
 require(left<1e-9,"insufficient_depth")
 return dict(gross=gross,fees=fees,net=gross+fees if buy else gross-fees)


def require(ok,why):
 if not ok:raise ValueError(why)


def quote(row,bucket,side):
 return next(q for q in row['quotes'] if q['bucket_label']==bucket and q['side']==side)


def valid_leg(row,q,buy,quantity):
 require(q['capture_generation_id']==row['generation'],'generation')
 dt=lambda x:datetime.fromisoformat(x.replace('Z','+00:00'))
 capture=dt(q['captured_at_utc']);at=dt(row['at']);book=datetime.fromtimestamp(float(q['book_timestamp'])/1000,timezone.utc)
 require(0<=(at-capture).total_seconds()<=300 and 0<=(capture-book).total_seconds()<=300,'stale_book')
 require(q['fetch_status']=='ok' and q.get('book_hash') and q.get('token_id'),'book_identity')
 require(quantity+1e-9>=float(q['order_min_size'])>0,'below_recorded_share_minimum')
 key,top=('asks_top','best_ask') if buy else ('bids_top','best_bid')
 levels=q[key];require(levels and q[top] is not None,'missing_'+key)
 require(abs(float(levels[0]['price'])-float(q[top]))<1e-9,'top_mismatch')
 if q.get('best_bid') is not None and q.get('best_ask') is not None:
  require(float(q['best_bid'])<=float(q['best_ask']),'crossed_book')
 return levels


def trade(row,bucket,side,quantity,buy,rate):
 q=quote(row,bucket,side);levels=valid_leg(row,q,buy,quantity)
 return fill(levels,quantity,buy,rate,0,float(q['min_tick']))


def exit_path(rows,start,bucket,side,quantity,initial_cost,rate):
 path=[]
 for r in rows:
  if r['at']<=start:continue
  rec={'at':r['at'],'archive_sha256':r['archive_sha256']}
  try:
   v=trade(r,bucket,side,quantity,False,rate)
   rec.update(status='DEPTH_SCENARIO',average_bid=v['gross']/quantity,net_proceeds=v['net'],pnl_scenario=v['net']-initial_cost)
  except (ValueError,TypeError,KeyError) as e:rec.update(status='UNAVAILABLE',reason=str(e))
  path.append(rec)
 return path


def rules(path,entry_price):
 # Chosen after seeing coarse case. Outcomes are sensitivity, not validation.
 tests={'first_net_positive':lambda r:r['pnl_scenario']>0,
        'first_bid_50pct_above_entry':lambda r:r['average_bid']>=entry_price*1.5,
        'first_average_bid_50c':lambda r:r['average_bid']>=.5,
        'first_average_bid_80c':lambda r:r['average_bid']>=.8,
        'first_stop_bid_half_entry':lambda r:r['average_bid']<=entry_price*.5}
 return {name:next((r for r in path if r['status']=='DEPTH_SCENARIO' and condition(r)),None) for name,condition in tests.items()}


def run(directory):
 rows=json.load(open(directory/'timeline.json'));owner=json.load(open(directory/'owner_records.json'));inputs=json.load(open(directory/'entry_inputs.json'))
 for sha,body in inputs.items():require(hashlib.sha256(body.encode()).hexdigest()==sha,'raw_entry_hash')
 selected=next(x for x in owner['owners']['free_metar_paper_v1']['records'] if x['decision']['row']['cohort']=='saved_current_model/exact_yes' and x['decision']['row'].get('legs'))
 decision=selected['decision']['row'];f=selected['attempt']['row']['fills'][0];q=f['shares']
 book=json.loads(inputs[f['receipts'][1]['sha256']]);metadata=json.loads(inputs[f['receipts'][0]['sha256']]);require(book['asset_id']==f['token_id'] and book['hash']==f['book_hash'],'entry_identity')
 rate=metadata['fd']['r'];require(rate==decision['legs'][0]['fee_rate'],'entry_fee_metadata')
 replay=fill(book['asks'],q,True,rate,0,float(book['tick_size']))
 require(abs(replay['gross']-f['cost_usd'])<1e-9 and abs(replay['fees']-f['fee_upper_usd'])<1e-9,'entry_replay_mismatch')
 at=f['receipts'][1]['received_at_utc'];cost=f['cost_usd']+f['fee_upper_usd'];path=exit_path(rows,at,'32','YES',q,cost,rate)
 # Fee deducted in shares may leave less than the recorded order minimum.
 share_path=exit_path(rows,at,'32','YES',q-f['fee_share_deduction'],f['cost_usd'],rate)
 actual=dict(decision_id=selected['id'],cohort=decision['cohort'],entry_at_utc=at,quantity=q,price=f['cost_usd']/q,
  entry_cash_scenario_cost=cost,entry_fee_rate_metadata=rate,raw_entry_replayed=True,
  deduplicated_alternative_entries=3,original_closed_row=selected['closed'],actual_fill=False,
  entry_probability=decision['legs'][0]['probability'],entry_probability_source_conflict=True,
  cash_fee_exit_path=path,share_fee_exit_path=share_path,exit_rules=rules(path,f['cost_usd']/q),
  no_bid_snapshots=sum(x.get('reason')=='missing_bids_top' for x in path),
  worst_available_mark=min((x for x in path if x['status']=='DEPTH_SCENARIO'),key=lambda x:x['pnl_scenario']),
  exit_fee_rate_historical_attestation=False,exchange_acceptance_proven=False,realized_pnl=None)
 # Weather-only markers use past captured current observations, not eventual final high.
 cooling=None;rebound=None;low=90;cooling_seen=False
 for r in rows:
  c=r['weather'].get('current_temp_c')
  if c is None:continue
  wu=r['weather'].get('wu_intraday_settlement_station_observation') or {}
  primary_high=max((x['temp_native'] for x in wu.get('normalized_observations',[])),default=-90)
  # Use the archived primary observation high, not the unconfirmed fast 31C.
  if cooling is None and primary_high>=30 and c<=primary_high-1:cooling=r;cooling_seen=True;low=c
  if cooling_seen:
   if rebound is None and c>=low+2:rebound=r
   low=min(low,c)
 markers={'cooling_first':cooling,'rebound_first':rebound}
 scenarios=[]
 for name,r in markers.items():
  require(r is not None,'marker_missing')
  bucket='30' if name=='cooling_first' else '32'
  for qty in [5.,50.]:
   s=dict(marker=name,at=r['at'],bucket=bucket,side='YES',quantity=qty,post_hoc_recipe=True,probability_edge_validated=False)
   try:
    entry=trade(r,bucket,'YES',qty,True,rate);cost=entry['net'];p=exit_path(rows,r['at'],bucket,'YES',qty,cost,rate)
    s.update(entry=entry,exit_rules=rules(p,entry['gross']/qty),exit_path=p,
             entry_probability=next(x['probability'] for x in r['probability_surface']['rows'] if x['bucket_label']==bucket))
   except (ValueError,KeyError,TypeError) as e:s['rejected']=str(e)
   scenarios.append(s)
 # Reversal from an assumed YES30 position at first rebound: close vs hold vs NO30 vs YES32.
 r=rebound;replacement=[]
 for bucket,side in [('30','NO'),('32','YES')]:
  try:
   sale=trade(r,'30','YES',5,False,rate);purchase=trade(r,bucket,side,5,True,rate)
   p=exit_path(rows,r['at'],bucket,side,5,purchase['net'],rate)
   replacement.append(dict(bucket=bucket,side=side,at=r['at'],old_position_existence=False,old_entry_cost_unknown=True,
    sale=sale,purchase=purchase,cash_change=sale['net']-purchase['net'],exit_rules=rules(p,purchase['gross']/5),
    probability_edge_validated=False,simultaneous_fill_guaranteed=False))
  except (ValueError,KeyError,TypeError) as e:replacement.append(dict(bucket=bucket,side=side,rejected=str(e)))
 report=dict(registered_entry=actual,markers={k:dict(at=v['at'],weather=v['weather']['current_temp_c']) for k,v in markers.items()},
  hypothetical_entries=scenarios,replacement_alternatives=replacement,archive_count=len(rows),
  scope='selected single case, post-hoc exit rules, no strategy performance or realized profit claim',
  bid_ask_spread_included_once=True,depth_consumed=True,fees='entry32 metadata verified; exit rate held constant as assumption; cash/share scenarios separate',
  minimum_notional_at_execution='unverified; recorded share minimum checked; no authenticated order acceptance',
  validation='frozen inputs and same-token raw book replay; no future weather used for markers',
  code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
  fee_contract_sha256=hashlib.sha256(Path('core/free_paper_strategies_v2.py').read_bytes()).hexdigest())
 (directory/'trade_replay.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps({'registered':{k:actual[k] for k in ['entry_at_utc','quantity','price','entry_cash_scenario_cost','no_bid_snapshots','worst_available_mark','exit_rules']},'markers':report['markers'],'hypothetical':[{'marker':s['marker'],'quantity':s['quantity'],'entry':s.get('entry'),'rules':s.get('exit_rules'),'rejected':s.get('rejected')} for s in scenarios],'replacement':replacement},indent=2))

if __name__=='__main__':run(Path(sys.argv[1]))
