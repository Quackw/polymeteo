#!/usr/bin/env python3
"""Open and mark causal paper candidates from model-enriched ladder books."""
from __future__ import annotations
import argparse,csv,json,os
import itertools
from collections import defaultdict
from datetime import datetime,timezone,timedelta
from pathlib import Path
from typing import Any
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/"outputs";MAX_ENTRY=.35;MAX_SPREAD=.08;MIN_MODELS=2;TP=.25;FEE_RATE=.05
OPERATIONAL_TAIL_BYTES=64*1024*1024
def is_range_bucket(v:Any):
 text=str(v or "").strip().lower();return text.startswith(("<=",">=","<",">","≤","≥")) or "or below" in text or "or higher" in text
def exact_bucket_value(v:Any):
 if is_range_bucket(v):return None
 try:return float(str(v or "").strip().replace("°c","").replace("°f","").replace("°","").strip())
 except (TypeError,ValueError):return None
def fnum(v:Any):
 try:return float(v)
 except (TypeError,ValueError):return None
def read_jsonl(p:Path,max_bytes:int|None=None):
 if not p.exists():return
 with p.open(encoding="utf-8",errors="replace") as h:
  if max_bytes and p.stat().st_size>max_bytes:
   h.seek(p.stat().st_size-max_bytes);h.readline()
  for line in h:
   try:x=json.loads(line)
   except json.JSONDecodeError:continue
   if isinstance(x,dict):yield x
def read_json(p:Path):
 try:x=json.loads(p.read_text());return x if isinstance(x,dict) else {}
 except (FileNotFoundError,json.JSONDecodeError):return {}
def atomic(p:Path,x:Any):
 p.parent.mkdir(parents=True,exist_ok=True);t=p.with_suffix(p.suffix+".tmp");t.write_text(json.dumps(x,ensure_ascii=False,indent=2)+"\n");os.replace(t,p)
def taker_fee(shares:float,price:float):return shares*FEE_RATE*price*(1-price)
def sell_fill(bids:Any,shares:float):
 remaining=shares;proceeds=0.0
 levels=[]
 for x in bids if isinstance(bids,list) else []:
  if not isinstance(x,dict):continue
  price,size=fnum(x.get("price")),fnum(x.get("size"))
  if price is not None and size is not None and 0<price<=1 and size>0:levels.append((price,size))
 for price,size in sorted(levels,reverse=True):
  used=min(remaining,size);proceeds+=used*price;remaining-=used
  if remaining<=1e-9:break
 sold=shares-remaining
 return {"fully_filled":remaining<=1e-9,"shares_sold":sold,"avg_price":proceeds/sold if sold else None,"proceeds_usd":proceeds}
def physical_no_lock(case:dict[str,Any],facts:Any,settlement_proof:Any=None):
 """Return proof that an exact NO bucket is impossible after a higher official maximum."""
 if str(case.get("side") or "").upper()!="NO" or not isinstance(facts,dict) or not isinstance(settlement_proof,dict):return None
 bucket=exact_bucket_value(case.get("bucket"));observed=fnum(settlement_proof.get("historical_wu_max_native"))
 if bucket is None or observed is None or observed<=bucket:return None
 if not facts.get("verification_ready") or not facts.get("date_aligned") or not facts.get("fresh"):return None
 if (fnum(facts.get("source_consistency_score")) or 0)<.60:return None
 if settlement_proof.get("historical_confirmation_status")!="aligned" or settlement_proof.get("historical_wu_status")!="OK":return None
 return {"bucket":bucket,"observed_max":observed,"source":settlement_proof.get("source"),"source_snapshot_utc":settlement_proof.get("captured_at_utc"),"weather_snapshot_utc":facts.get("weather_snapshot_utc"),"evidence":"wunderground_history_aligned","reason":"settlement-source history maximum is above exact NO bucket"}
def load_wu_settlement_proofs(paths:list[Path]):
 proofs={}
 for path in paths:
  for row in read_jsonl(path,16*1024*1024) or []:
   if row.get("historical_confirmation_status")!="aligned" or row.get("historical_wu_status")!="OK":continue
   key=(str(row.get("station") or ""),str(row.get("market_date") or ""))
   if all(key) and str(row.get("captured_at_utc") or "")>=str((proofs.get(key) or {}).get("captured_at_utc") or ""):proofs[key]=row
 return proofs
def apply_token_settlement(case:dict[str,Any],cache:dict[str,Any]):
 if case.get("closed_at_utc") or str(case.get("status") or "").startswith("invalidated_"):return
 slug=str(case.get("event_url") or "").split("/event/")[-1].split("?")[0].strip("/")
 record=cache.get(slug) if isinstance(cache,dict) else None
 prices=record.get("token_settlements") if isinstance(record,dict) else None;token=str(case.get("token_id") or "")
 if not isinstance(prices,dict) or token not in prices or record.get("resolution_status")!="resolved":return
 payout=(fnum(case.get("entry_shares")) or 0)*(fnum(prices[token]) or 0);pnl=round(payout-(fnum(case.get("entry_cash_usd")) or 1),6)
 case["closed_at_utc"]=record.get("closed_time") or record.get("checked_at_utc");case["realized_pnl_usd"]=pnl;case["policy_pnl_usd"]=pnl;case["status"]="settled_win" if pnl>0 else "settled_loss";case["settlement_evidence"]="polymarket_resolved_token_outcome"
def model_vote(row:dict[str,Any]):
 f=row.get("model_features") if isinstance(row.get("model_features"),dict) else {}; votes={m:(f.get(m,{}).get("relation") if isinstance(f.get(m),dict) else "missing") for m in ("herbie","ifs","aifs")}
 return votes,sum(v=="supports" for v in votes.values()),sum(v=="against" for v in votes.values())
def source_authority_blockers(row:dict[str,Any]):
 """Fail closed for new exact-NO research entries when WU authority is degraded."""
 if str(row.get("side") or "").upper()!="NO":return []
 bucket=exact_bucket_value(row.get("bucket_label"))
 if bucket is None:return []
 weather=row.get("weather_facts") if isinstance(row.get("weather_facts"),dict) else {}
 contract=weather.get("market_source_contract_v10") if isinstance(weather.get("market_source_contract_v10"),dict) else {}
 proof=contract.get("wu_intraday_settlement_station_observation") if isinstance(contract.get("wu_intraday_settlement_station_observation"),dict) else None
 # Other source families retain their existing contracts. This guard applies
 # only when the row explicitly carries the WU settlement-station receipt.
 if proof is None:return []
 if proof.get("status")!="PROVEN":return ["source_degraded_no_new_opposite_position"]
 observed=fnum(proof.get("station_day_max_native"))
 if observed is None or observed<bucket:return []
 features=row.get("model_features") if isinstance(row.get("model_features"),dict) else {}
 interval=features.get("bucket_interval_c") if isinstance(features.get("bucket_interval_c"),dict) else {}
 low=fnum(interval.get("low"));model_tmax=[]
 for name in ("herbie","ifs","aifs"):
  model=features.get(name) if isinstance(features.get(name),dict) else {}
  value=fnum(model.get("adjusted_tmax_c") if name=="herbie" else model.get("tmax_c"))
  if value is not None:model_tmax.append(value)
 if low is not None and model_tmax and max(model_tmax)<low:return ["reached_bucket_conflicts_with_model_below_no"]
 return []
def qualify(row:dict[str,Any]):
 fill=row.get("fill_1usd") if isinstance(row.get("fill_1usd"),dict) else {};price=fnum(fill.get("avg_price"));bid=fnum(row.get("best_bid"));votes,supports,against=model_vote(row); blockers=[]
 if is_range_bucket(row.get("bucket_label")) and not isinstance((row.get("model_features") or {}).get("bucket_interval_c"),dict):blockers.append("range_interval_missing")
 if not row.get("model_features",{}).get("captured_with_book"):blockers.append("models_not_captured_with_book")
 if supports<MIN_MODELS:blockers.append("model_consensus_below_two")
 if against:blockers.append("model_disagreement")
 if not fill.get("fully_filled") or price is None:blockers.append("one_dollar_fill_missing")
 elif price>MAX_ENTRY:blockers.append("entry_above_35c")
 if bid is None:blockers.append("exit_bid_missing")
 elif price is not None and price-bid>MAX_SPREAD:blockers.append("spread_above_8c")
 if row.get("fetch_status")!="ok":blockers.append("book_error")
 blockers.extend(source_authority_blockers(row))
 return not blockers,price,votes,blockers
def build(rows:list[dict[str,Any]],date:str,state:dict[str,Any],settlement_proofs:dict[tuple[str,str],dict[str,Any]]|None=None,settlement_cache:dict[str,Any]|None=None):
 settlement_proofs=settlement_proofs or {}
 cases=state.get("cases",{}) if isinstance(state.get("cases"),dict) else {};opened=0;blocked_admissions={}
 for c in cases.values():
  if isinstance(c,dict) and c.get("physical_lock") and (c.get("physical_lock") or {}).get("evidence")!="wunderground_history_aligned" and not c.get("closed_at_utc"):
   c.pop("physical_lock",None);c.pop("physical_lock_at_utc",None)
   if c.get("status")=="hold_physical_no_lock":c["status"]="open"
 for c in cases.values():
  if not isinstance(c,dict) or not is_range_bucket(c.get("bucket")) or isinstance((c.get("model_features") or {}).get("bucket_interval_c"),dict):continue
  if str(c.get("status") or "").startswith("invalidated_range_semantics"):continue
  c["legacy_status_before_range_fix"]=c.get("status");c["legacy_realized_pnl_usd_before_range_fix"]=c.get("realized_pnl_usd");c["legacy_latest_pnl_usd_before_range_fix"]=c.get("latest_pnl_usd");c["invalidated_at_utc"]=datetime.now(timezone.utc).replace(microsecond=0).isoformat();c["invalidation_reason"]="entry snapshot did not contain open-ended interval semantics";c["status"]="invalidated_range_semantics_missing_interval";c["tp_25_hit"]=False;c["closed_at_utc"]=None;c["realized_pnl_usd"]=None;c["policy_pnl_usd"]=None;c["latest_pnl_usd"]=None;c["latest_liquidation_pnl_usd"]=None
 for r in rows:
  if str(r.get("local_date"))!=date or not r.get("token_id"):continue
  token=str(r["token_id"])
  if token not in cases:
   ok,price,votes,blockers=qualify(r)
   authority_blockers=[reason for reason in blockers if reason in {"source_degraded_no_new_opposite_position","reached_bucket_conflicts_with_model_below_no"}]
   if authority_blockers:
     blocked_admissions.setdefault(token,{"schema_version":"causal_candidate_blocked_admission_v1","status":"BLOCKED_PROPOSAL","station":r.get("icao"),"date":date,"side":r.get("side"),"bucket":r.get("bucket_label"),"token_id":token,"captured_at_utc":r.get("captured_at_utc"),"reasons":authority_blockers,"accounting_eligible":False,"paper_position_created":False,"decision_influence":False})
   if ok:
     lane = "promising_cheap_exact_yes" if str(r.get("side"))=="YES" and price<=.05 and str(r.get("bucket_label") or "").replace(".","",1).isdigit() else ("research_no" if str(r.get("side"))=="NO" else "research_5_35c")
     shares=1/price;entry_fee=taker_fee(shares,price)
     cases[token]={"schema_version":"causal_candidate_v4","candidate_key":"|".join([str(r.get("icao")),date,str(r.get("side")),str(r.get("bucket_label")),token]),"opened_at_utc":r.get("captured_at_utc"),"station":r.get("icao"),"city":r.get("city"),"date":date,"side":r.get("side"),"bucket":r.get("bucket_label"),"token_id":token,"entry_fill":price,"entry_bid":fnum(r.get("best_bid")),"entry_shares":shares,"entry_fee_usd":round(entry_fee,8),"entry_cash_usd":round(1+entry_fee,8),"admission_lane":lane,"model_votes":votes,"model_features":r.get("model_features"),"entry_weather_facts":r.get("weather_facts") if isinstance(r.get("weather_facts"),dict) else {},"event_url":r.get("event_url"),"status":"open","max_bid":fnum(r.get("best_bid")),"latest_bid":fnum(r.get("best_bid")),"tp_25_hit":False};opened+=1
  if token in cases:
   c=cases[token];bid=fnum(r.get("best_bid"))
   if str(c.get("status") or "").startswith("invalidated_range_semantics"):continue
   if c.get("tp_25_hit") and not c.get("closed_at_utc") and c.get("realized_pnl_usd") is None:
    c["tp_25_hit"]=False;c["tp_25_touch_unproven"]=True;c["status"]="tp_25_touch_unproven"
   if str(r.get("captured_at_utc") or "")>=str(c["opened_at_utc"]):
    if not c.get("entry_weather_facts") and isinstance(r.get("weather_facts"),dict):c["entry_weather_facts"]=r.get("weather_facts")
    if isinstance(r.get("weather_facts"),dict):c["latest_weather_facts"]=r.get("weather_facts")
    proof=settlement_proofs.get((str(c.get("station") or ""),str(c.get("date") or "")))
    lock=physical_no_lock(c,r.get("weather_facts"),proof)
    if lock:
     c["physical_lock"]=lock;c["physical_lock_at_utc"]=r.get("captured_at_utc")
     if not c.get("closed_at_utc"):c["status"]="hold_physical_no_lock"
   if str(r.get("captured_at_utc") or "")>=str(c["opened_at_utc"]) and bid is not None:
    shares=fnum(c.get("entry_shares")) or 1/float(c["entry_fill"]);entry_fee=fnum(c.get("entry_fee_usd"));entry_fee=taker_fee(shares,float(c["entry_fill"])) if entry_fee is None else entry_fee;entry_cash=fnum(c.get("entry_cash_usd")) or 1+entry_fee
    c["entry_shares"]=shares;c["entry_fee_usd"]=round(entry_fee,8);c["entry_cash_usd"]=round(entry_cash,8);c["latest_bid"]=bid;c["max_bid"]=max(fnum(c.get("max_bid")) or 0,bid)
    fill=sell_fill(r.get("bids_top"),shares)
    if fill["fully_filled"] and fill["avg_price"] is not None:
     exit_fee=taker_fee(float(fill["shares_sold"]),float(fill["avg_price"]));pnl=round(float(fill["proceeds_usd"])-exit_fee-entry_cash,6)
     c["latest_liquidation_pnl_usd"]=pnl;c["latest_pnl_usd"]=pnl;c["max_pnl_usd"]=max(fnum(c.get("max_pnl_usd")) or pnl,pnl)
     if not c.get("closed_at_utc") and not c.get("physical_lock") and pnl>=entry_cash*TP:
      c["tp_25_hit"]=True;c["tp_25_exit_at_utc"]=r.get("captured_at_utc");c["closed_at_utc"]=r.get("captured_at_utc");c["exit_average_bid"]=round(float(fill["avg_price"]),8);c["exit_shares_sold"]=round(float(fill["shares_sold"]),8);c["exit_proceeds_usd"]=round(float(fill["proceeds_usd"]),8);c["exit_fee_usd"]=round(exit_fee,8);c["realized_pnl_usd"]=pnl;c["policy_pnl_usd"]=pnl;c["status"]="closed_tp_25_depth_proven"
    elif not c.get("closed_at_utc") and not c.get("physical_lock") and c["max_bid"]>=c["entry_fill"]*(1+TP):
     c["tp_25_touch_unproven"]=True;c["status"]="tp_25_touch_unproven"
 for c in cases.values():
  if isinstance(c,dict):apply_token_settlement(c,settlement_cache or {})
 blocked_admission_rows=sorted(blocked_admissions.values(),key=lambda row:(str(row.get("captured_at_utc")),str(row.get("token_id"))))
 state={"schema_version":"causal_candidate_state_v1","updated_at_utc":datetime.now(timezone.utc).replace(microsecond=0).isoformat(),"cases":cases,"last_blocked_admissions":blocked_admission_rows}
 selected=sorted((c for c in cases.values() if str(c.get("date"))==date),key=lambda c:str(c.get("opened_at_utc")))
 invalidated=[c for c in selected if str(c.get("status") or "").startswith("invalidated_range_semantics")];closed=[c for c in selected if c not in invalidated and c.get("closed_at_utc") and c.get("realized_pnl_usd") is not None];open_cases=[c for c in selected if c not in closed and c not in invalidated]
 summary={"generated_at_utc":state["updated_at_utc"],"date":date,"opened_this_run":opened,"blocked_source_authority_admissions":len(blocked_admissions),"causal_candidates":len(selected),"open":len(open_cases),"physical_no_locks":sum(bool(c.get("physical_lock")) and not c.get("closed_at_utc") for c in open_cases),"invalidated_range_semantics":len(invalidated),"tp_25_hits":len(closed),"tp_25_touches_unproven":sum(bool(c.get("tp_25_touch_unproven")) for c in open_cases),"realized_pnl_usd":round(sum(fnum(c.get("realized_pnl_usd")) or 0 for c in closed),6),"open_latest_pnl_usd":round(sum(fnum(c.get("latest_pnl_usd")) or 0 for c in open_cases),6),"latest_pnl_usd":round(sum(fnum(c.get("realized_pnl_usd")) or 0 for c in closed)+sum(fnum(c.get("latest_pnl_usd")) or 0 for c in open_cases),6),"policy":"paper-only; new WU exact-NO admissions fail closed when settlement authority is degraded or a reached bucket conflicts with model-below NO; existing positions are immutable; other positions use full-depth post-entry TP exit with fees; unproven price touches stay open; malformed legacy range entries excluded; token dedup"}
 return state,selected,summary
def write(out:Path,date:str,state,rows,summary):
 atomic(out/"causal_candidate_state.json",state);atomic(out/f"weather_causal_candidates_{date}.json",{"summary":summary,"rows":rows,"blocked_admissions":state.get("last_blocked_admissions") or []})
 fields=["candidate_key","opened_at_utc","station","city","date","side","bucket","entry_fill","entry_bid","status","max_bid","latest_bid","tp_25_hit","tp_25_exit_at_utc","realized_pnl_usd","max_pnl_usd","latest_pnl_usd","token_id","event_url"]
 with (out/f"weather_causal_candidates_{date}.csv").open("w",encoding="utf-8",newline="") as h:w=csv.DictWriter(h,fieldnames=fields);w.writeheader();w.writerows({k:r.get(k,"") for k in fields} for r in rows)
 lines=["# P15 Causal Candidate Journal","",f"- date: `{date}`",f"- candidates: `{summary['causal_candidates']}`",f"- opened this run: `{summary['opened_this_run']}`",f"- depth-proven TP +25% closes: `{summary['tp_25_hits']}`",f"- realized PnL: `${summary['realized_pnl_usd']}`",f"- open liquidation mark, not realized: `${summary['open_latest_pnl_usd']}`",f"- unproven TP touches: `{summary['tp_25_touches_unproven']}`","","Only candidates whose models and executable book were captured together before the measured movement are admitted. Open marks and unproven price touches are excluded from realized PnL."]
 (out/f"weather_causal_candidates_{date}.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
def main():
 p=argparse.ArgumentParser();p.add_argument("--date",default=datetime.now(timezone.utc).date().isoformat());p.add_argument("--outputs",type=Path,default=OUT);a=p.parse_args();market_date=datetime.fromisoformat(a.date).date();days=[(market_date-timedelta(days=1)).isoformat(),a.date];paths=[a.outputs/"temperature_ladder_books"/f"books_{day}.jsonl" for day in days];wu_paths=[a.outputs/f"wu_fast_current_snapshots_{day}.jsonl" for day in days];stream=itertools.chain.from_iterable(read_jsonl(path,OPERATIONAL_TAIL_BYTES) or [] for path in paths);state,rows,summary=build(stream,a.date,read_json(a.outputs/"causal_candidate_state.json"),load_wu_settlement_proofs(wu_paths),read_json(a.outputs/"pair_market_settlement_cache.json"));write(a.outputs,a.date,state,rows,summary);print(json.dumps(summary,ensure_ascii=False,sort_keys=True));return 0
if __name__=="__main__":raise SystemExit(main())
