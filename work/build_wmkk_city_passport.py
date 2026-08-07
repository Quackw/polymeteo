#!/usr/bin/env python3
"""Build the WMKK city passport from books, models and observed truth."""
from __future__ import annotations
import argparse,json,statistics
from collections import defaultdict
from datetime import datetime,timezone
from pathlib import Path
from typing import Any
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/"outputs";STATION="WMKK"
def fnum(v:Any):
 try:return float(v)
 except (TypeError,ValueError):return None
def stream(paths):
 for p in paths:
  if not p.exists():continue
  with p.open(encoding="utf-8",errors="replace") as h:
   for line in h:
    try:x=json.loads(line)
    except:continue
    if isinstance(x,dict):yield x
def exact(v):return str(v or "").replace(".","",1).isdigit()
def sell(bids,shares):
 rem=shares;value=0.0
 for x in bids or []:
  p,s=fnum(x.get("price")),fnum(x.get("size"))
  if p is None or s is None:continue
  used=min(rem,s);value+=used*p;rem-=used
  if rem<=1e-9:break
 return None if rem>1e-9 else value
def observation_temps(value):
 out=[]
 def walk(x):
  if isinstance(x,dict):
   if x.get("class")=="observation" and fnum(x.get("temp")) is not None:out.append(float(x["temp"]))
   for v in x.values():walk(v)
  elif isinstance(x,list):
   for v in x:walk(v)
 walk(value);return out
def truths(out:Path):
 result={}
 for p in out.glob("peak_shift_wu_raw_*/WMKK_*.json"):
  try:x=json.loads(p.read_text())
  except:continue
  temps=observation_temps(x)
  if temps:
   date=p.stem.replace("WMKK_","");result[date]=max(temps)
 return result
def build(source,out:Path):
 truth=truths(out);cases={}
 for r in source:
  if r.get("icao")!=STATION or r.get("side")!="YES" or not exact(r.get("bucket_label")):continue
  date=str(r.get("local_date") or "");token=str(r.get("token_id") or "");fill=r.get("fill_1usd") if isinstance(r.get("fill_1usd"),dict) else {};entry=fnum(fill.get("avg_price"));key=(date,token)
  if key not in cases and fill.get("fully_filled") and entry is not None and entry<=.05:
   m=r.get("model_features",{});i=m.get("ifs",{});a=m.get("aifs",{});it,at=fnum(i.get("tmax_c")),fnum(a.get("tmax_c"));cases[key]={"date":date,"bucket":str(r.get("bucket_label")),"token_id":token,"entry_at_utc":r.get("captured_at_utc"),"entry_fill":entry,"entry_spread":fnum(r.get("spread")),"liquidity":fnum(r.get("liquidity")),"ifs_tmax_c":it,"aifs_tmax_c":at,"model_gap_c":round(abs(it-at),4) if it is not None and at is not None else None,"consensus":bool(i.get("relation")=="supports" and a.get("relation")=="supports" and it is not None and at is not None and abs(it-at)<=.5),"exact_probability":fnum(m.get("exact_bucket_probability",{}).get("probability")),"best_exit_pnl":None,"latest_exit_pnl":None,"exit_proven":False,"tp_25_hit":False}
  c=cases.get(key)
  if c and str(r.get("captured_at_utc") or "")>=str(c["entry_at_utc"]):
   value=sell(r.get("bids_top"),1/c["entry_fill"])
   if value is not None:
    pnl=value-1;c["exit_proven"]=True;c["latest_exit_pnl"]=round(pnl,6)
    if c["best_exit_pnl"] is None or pnl>c["best_exit_pnl"]:c["best_exit_pnl"]=round(pnl,6);c["best_exit_at_utc"]=r.get("captured_at_utc")
    if pnl>=.25:c["tp_25_hit"]=True
 data=sorted(cases.values(),key=lambda x:(x["date"],float(x["bucket"])))
 for c in data:
  c["truth_c"]=truth.get(c["date"]);c["truth_match"]=c["truth_c"] is not None and round(c["truth_c"])==round(float(c["bucket"]))
 proven=[x for x in data if x["exit_proven"]];vals=[x["best_exit_pnl"] for x in proven];trim=sorted(vals,reverse=True)[1:] if len(vals)>1 else []
 consensus=[x for x in data if x["consensus"]];non=[x for x in data if not x["consensus"]]
 def small(items):
  p=[x for x in items if x["exit_proven"]];v=[x["best_exit_pnl"] for x in p];return {"cases":len(items),"exit_proven":len(p),"tp25":sum(x["tp_25_hit"] for x in items),"median_best_pnl":round(statistics.median(v),6) if v else None,"sum_best_pnl":round(sum(v),6)}
 summary={"generated_at_utc":datetime.now(timezone.utc).replace(microsecond=0).isoformat(),"station":STATION,"dates":sorted({x["date"] for x in data}),"cheap_exact_cases":len(data),"exit_proven":len(proven),"tp25_hits":sum(x["tp_25_hit"] for x in data),"truth_matches":sum(x["truth_match"] for x in data),"median_best_pnl":round(statistics.median(vals),6) if vals else None,"sum_best_pnl":round(sum(vals),6),"sum_best_without_top":round(sum(trim),6),"consensus":small(consensus),"non_consensus":small(non),"policy":"shadow city passport; exact YES <=5c; full bid-level exits"};return data,summary
def main():
 p=argparse.ArgumentParser();p.add_argument("--outputs",type=Path,default=OUT);a=p.parse_args();data,s=build(stream(sorted((a.outputs/"temperature_ladder_books").glob("books_*.jsonl"))),a.outputs);base=a.outputs/"wmkk_city_passport";base.with_suffix(".json").write_text(json.dumps({"summary":s,"rows":data},ensure_ascii=False,indent=2)+"\n");lines=["# WMKK City Passport","",f"- dates: `{s['dates']}`",f"- cheap exact cases: `{s['cheap_exact_cases']}`",f"- exit proven: `{s['exit_proven']}`",f"- TP25 hits: `{s['tp25_hits']}`",f"- truth matches: `{s['truth_matches']}`",f"- median best PnL: `{s['median_best_pnl']}`",f"- sum best PnL: `{s['sum_best_pnl']}`",f"- sum without top: `{s['sum_best_without_top']}`",f"- consensus: `{s['consensus']}`",f"- non-consensus: `{s['non_consensus']}`"]
 base.with_suffix(".md").write_text("\n".join(lines)+"\n");print(json.dumps(s,ensure_ascii=False,sort_keys=True));return 0
if __name__=="__main__":raise SystemExit(main())
