#!/usr/bin/env python3
"""Build the narrow Kuala Lumpur-like shadow cohort with bid-level exits."""
from __future__ import annotations
import argparse,csv,json
import itertools
from datetime import datetime,timezone,timedelta
from pathlib import Path
from typing import Any
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/"outputs"
OPERATIONAL_TAIL_BYTES=64*1024*1024
def fnum(v:Any):
 try:return float(v)
 except (TypeError,ValueError):return None
def read_json(p:Path):
 try:return json.loads(p.read_text())
 except:return {}
def read_jsonl(p:Path,max_bytes:int|None=None):
 if not p.exists():return
 with p.open(encoding="utf-8",errors="replace") as h:
  if max_bytes and p.stat().st_size>max_bytes:
   h.seek(p.stat().st_size-max_bytes);h.readline()
  for line in h:
   try:x=json.loads(line)
   except:continue
   if isinstance(x,dict):yield x
def exact(label:Any):return str(label or "").strip().replace(".","",1).isdigit()
def sell(bids:list[dict[str,Any]],shares:float):
 remaining=shares;proceeds=0.0
 for x in bids or []:
  price,size=fnum(x.get("price")),fnum(x.get("size"))
  if price is None or size is None:continue
  used=min(remaining,size);proceeds+=used*price;remaining-=used
  if remaining<=1e-9:break
 sold=shares-remaining
 return {"fully_filled":remaining<=1e-9,"avg_price":proceeds/sold if sold else None,"proceeds_usd":proceeds}
def qualifies(c:dict[str,Any]):
 m=c.get("model_features",{});i=m.get("ifs",{});a=m.get("aifs",{});proxy=m.get("exact_bucket_probability",{});entry=fnum(c.get("entry_fill"));it=fnum(i.get("tmax_c"));at=fnum(a.get("tmax_c"));prob=fnum(proxy.get("probability"))
 return c.get("side")=="YES" and exact(c.get("bucket")) and entry is not None and entry<=.05 and i.get("relation")=="supports" and a.get("relation")=="supports" and it is not None and at is not None and abs(it-at)<=.5 and (prob is None or prob>=entry+.05)
def build(cases:list[dict[str,Any]],books, date:str, prior:list[dict[str,Any]]|None=None):
 selected={str(c["token_id"]):{**c,"cohort":"cheap_exact_yes_ifs_aifs","exit_proof":"not_seen_with_bid_levels","tp25_closed":False,"proven_exit_pnl_usd":None,"proven_exit_avg_bid":None,"proven_exit_at_utc":None,"peak_depth_pnl_usd":None,"latest_depth_pnl_usd":None} for c in cases if c.get("date")==date and qualifies(c)}
 paths={token:[] for token in selected}
 for r in books:
  token=str(r.get("token_id") or "")
  if token in selected and str(r.get("captured_at_utc") or "")>=str(selected[token].get("opened_at_utc") or ""):paths[token].append(r)
 for token,c in selected.items():
  shares=1/float(c["entry_fill"])
  for r in sorted(paths[token],key=lambda x:str(x.get("captured_at_utc") or "")):
   result=sell(r.get("bids_top") or [],shares)
   if not result["fully_filled"] or result["avg_price"] is None:continue
   pnl=round(result["proceeds_usd"]-1,6);c["exit_proof"]="full_bid_level_fill";c["latest_depth_pnl_usd"]=pnl
   if c["peak_depth_pnl_usd"] is None or pnl>c["peak_depth_pnl_usd"]:c["peak_depth_pnl_usd"]=pnl
   if not c["tp25_closed"] and pnl>=.25:
    c["tp25_closed"]=True;c["proven_exit_pnl_usd"]=pnl;c["proven_exit_avg_bid"]=round(result["avg_price"],8);c["proven_exit_at_utc"]=r.get("captured_at_utc")
 rows=sorted(selected.values(),key=lambda x:str(x.get("opened_at_utc")))
 closed=[x for x in rows if x["tp25_closed"]];open_rows=[x for x in rows if not x["tp25_closed"]]
 policy_pnl=sum(fnum(x.get("proven_exit_pnl_usd")) or 0 for x in closed)+sum(fnum(x.get("latest_depth_pnl_usd")) or 0 for x in open_rows)
 summary={"generated_at_utc":datetime.now(timezone.utc).replace(microsecond=0).isoformat(),"date":date,"cases":len(rows),"full_exit_proof":sum(x["exit_proof"]=="full_bid_level_fill" for x in rows),"tp25_closes":len(closed),"open":len(open_rows),"realized_tp25_pnl_usd":round(sum(fnum(x.get("proven_exit_pnl_usd")) or 0 for x in closed),6),"open_latest_mark_pnl_usd":round(sum(fnum(x.get("latest_depth_pnl_usd")) or 0 for x in open_rows),6),"policy_pnl_usd":round(policy_pnl,6),"policy":"shadow only; exact YES <=5c; IFS+AIFS support; model spread <=0.5C; first full-depth +25% exit; unclosed valued at latest full-depth bid"};return rows,summary
def main():
 p=argparse.ArgumentParser();p.add_argument("--date",default=datetime.now(timezone.utc).date().isoformat());p.add_argument("--outputs",type=Path,default=OUT);a=p.parse_args();payload=read_json(a.outputs/f"weather_causal_candidates_{a.date}.json");d=datetime.fromisoformat(a.date).date();paths=[a.outputs/"temperature_ladder_books"/f"books_{(d-timedelta(days=1)).isoformat()}.jsonl",a.outputs/"temperature_ladder_books"/f"books_{a.date}.jsonl"];books=itertools.chain.from_iterable(read_jsonl(x,OPERATIONAL_TAIL_BYTES) or [] for x in paths);base=a.outputs/f"weather_cheap_exact_yes_cohort_{a.date}";prior=read_json(base.with_suffix(".json"));rows,s=build(payload.get("rows",[]),books,a.date,prior.get("rows",[]));base.with_suffix(".json").write_text(json.dumps({"summary":s,"rows":rows},ensure_ascii=False,indent=2)+"\n");base.with_suffix(".md").write_text("# Cheap Exact YES Shadow Cohort\n\n"+"\n".join(f"- {k}: `{v}`" for k,v in s.items())+"\n");print(json.dumps(s,ensure_ascii=False,sort_keys=True));return 0
if __name__=="__main__":raise SystemExit(main())
