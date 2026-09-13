"""Reproduce frozen Exact probabilities and compare primary official outcomes."""
import json,math,hashlib,sys
from pathlib import Path
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
 sys.path.insert(0,str(ROOT))
from work.exact_boundary_source_archive_v2 import source_read_cycle,load_receipt,decode_json
root=ROOT;p=root/'outputs/exact_boundary_final_v2';raw=(p/'state.json').read_bytes();state=json.loads(raw);rows=[]
def arr(v):return json.loads(v) if isinstance(v,str) else v
with source_read_cycle():
 for key,pos in state['positions'].items():
  if not pos.get('official'):continue
  ev=next(x['evidence'] for x in state['events'] if x['event_id']==pos['source_event_id']);sha=ev['probability_receipt']['source_sha256']
  _,fb=load_receipt(p/'primary_archive',sha);payload=decode_json(fb)
  e=next(e for e in payload['events'] if e['icao']==pos['entry']['station'] and e['local_date']==pos['entry']['local_date'])
  w=e['weather'];proof=w['wu_intraday_settlement_station_observation'];model=e['model'];floor=e['probability_surface']['conditioning_floor_c'];mean=model['mean_true_tmax_c'];std=model['std_true_tmax_c'];bounds=pos['entry']['interval_c']
  cdf=lambda t:0.5*(1+math.erf((t-mean)/(std*math.sqrt(2))))
  unconditioned=cdf(bounds['high'])-cdf(bounds['low']);survival=max(1-cdf(floor),1e-12);conditioned=(cdf(bounds['high'])-cdf(max(bounds['low'],floor)))/survival
  _,ob=load_receipt(p/'primary_archive',pos['official']['source_sha256']);official=decode_json(ob); winners=[]
  for m in official[0]['markets']:
   if m.get('closed') is not True or m.get('umaResolutionStatus')!='resolved':continue
   for token,outcome,price in zip(arr(m.get('clobTokenIds')),arr(m.get('outcomes')),arr(m.get('outcomePrices'))):
    if str(outcome).lower()=='yes' and float(price)==1:
     qs=[q for q in e['market_ladder'] if q.get('token_id')==token]
     winners.append({'label':m.get('groupItemTitle'),'token':token,'interval_c':qs[0]['bucket_interval_c'] if len(qs)==1 else None})
  interval=winners[0]['interval_c'] if len(winners)==1 else None
  contains_floor=interval is not None and (interval['low'] is None or interval['low']<=floor) and (interval['high'] is None or floor<interval['high'])
  below_floor=interval is not None and interval['high'] is not None and interval['high']<=floor
  local=datetime.fromisoformat(pos['entered_at_utc']).astimezone(ZoneInfo(proof['timezone']))
  rows.append({'opportunity_id':key,'entered_local':local.isoformat(),'local_hour':local.hour+local.minute/60,'target_interval_c':bounds,'observed_floor_c':floor,'current_temperature_c':w.get('current_temp_c'),'mean_c':mean,'std_c':std,'unconditioned_probability':unconditioned,'published_final_probability':pos['decision']['final_probability'],'reproduced_conditioned_probability':conditioned,'probability_reproduced':abs(conditioned-pos['decision']['final_probability'])<2e-7,'all_in_price':pos['decision']['all_in_price'],'official_payout':pos['official']['payout'],'official_winners':winners,'official_winner_contains_entry_floor':contains_floor,'official_winner_below_entry_floor':below_floor,'paper_pnl_usd':pos['lanes']['HOLD']['pnl_usd'],'forecast_source_sha256':sha,'official_source_sha256':pos['official']['source_sha256']})
out={'schema_version':'exact_boundary_loss_mechanism_audit_v2','created_at_utc':datetime.now(timezone.utc).isoformat(),'cohort_id':state['cohort_id'],'state_sha256':hashlib.sha256(raw).hexdigest(),'rows':rows,'summary':{'official_closed':len(rows),'losses':sum(r['official_payout']==0 for r in rows),'pnl_usd':sum(r['paper_pnl_usd'] for r in rows),'winner_contains_entry_floor':sum(r['official_winner_contains_entry_floor'] for r in rows),'winner_below_entry_floor':sum(r['official_winner_below_entry_floor'] for r in rows),'all_probabilities_reproduced':all(r['probability_reproduced'] for r in rows),'local_hour_range':[min(r['local_hour'] for r in rows),max(r['local_hour'] for r in rows)]},'interpretation':{'proven':'Published probabilities equal the full-day normal distribution conditioned only on final Tmax >= running maximum; this numerical conditioning has no time-of-day input.','supported_hypothesis':'Late-day remaining warming was overstated; requires independently time-conditioned calibration, not a hindsight hour cutoff.','additional_issue':'NZWN operational floor 11C carries a previous-local-day source timestamp; approved intraday evidence was 10C, matching the official winner. See floor_consistency_audit_v3.json for all 19 entries. Primary NOAA vs WU fallback binding still requires a future entry implementation.','tp_scope':'Monitoring gap prevents a complete TP-strategy result; official HOLD losses remain proven.'}}
path=root/'outputs/exact_boundary_repair_v2/loss_mechanism_audit.json';path.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps(out['summary'],indent=2))
