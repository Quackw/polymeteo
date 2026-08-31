#!/usr/bin/env python3
"""P11 shadow-only scanner for executable, model-supported 1-10c entries."""
from __future__ import annotations
import csv,json,urllib.parse,urllib.request
from datetime import datetime,timezone
from pathlib import Path
from typing import Any
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/"outputs";DATE=datetime.now().astimezone().date().isoformat();PACK=OUT/f"weather_live_launch_pack_{DATE}.csv";PROB=ROOT/"inputs/herbie/rolling_bucket_probabilities.jsonl";FUSION=OUT/"weather_herbie_live_fusion.json";CSV=OUT/"weather_bottom_entry_lab.csv";JSON=OUT/"weather_bottom_entry_lab.json";MD=OUT/"weather_bottom_entry_lab.md";JOURNAL=OUT/"weather_bottom_entry_journal.jsonl";STAKES=(1,5,10);MAX_PRICE=.10;RESERVE=.03
FIELDS=["rank","status","city","station","date","side","bucket","price","price_band","token_id","model_probability","edge_after_reserve","herbie_status","fusion_status","cycle_delta_tmax_c","trajectory_adjustment_c","fact_floor_applied","weather_alignment","hunt_type","fill_1","avg_1","fill_5","avg_5","fill_10","avg_10","max_proven_stake","blockers","reason","event_url"]
def fnum(x):
 try:return float(x) if x not in (None,"") else None
 except:return None
def read_csv(path):
 if not path.exists():return []
 with path.open(newline="") as f:return list(csv.DictReader(f))
def jsonlines(path):
 try:lines=path.read_text(errors="replace").splitlines()
 except FileNotFoundError:return []
 out=[]
 for x in lines:
  try:out.append(json.loads(x))
  except:pass
 return out
def price_band(p):return "0.1-1c" if p<=.01 else ("1-3c" if p<=.03 else ("3-5c" if p<=.05 else "5-10c"))
def simulate_fill(asks,stake):
 remaining=stake;cost=0;shares=0
 for level in sorted(asks,key=lambda x:float(x.get("price",99))):
  p=fnum(level.get("price"));size=fnum(level.get("size"))
  if p in (None,0) or size is None:continue
  available=p*size;take=min(remaining,available);shares+=take/p;cost+=take;remaining-=take
  if remaining<=1e-9:break
 return {"filled":remaining<=1e-9,"avg":None if shares==0 else round(cost/shares,6)}
def fetch_asks(token,timeout=8):
 try:
  req=urllib.request.Request("https://clob.polymarket.com/book?token_id="+urllib.parse.quote(token,safe=""),headers={"User-Agent":"PolymeteoBottomLab/1.0"})
  with urllib.request.urlopen(req,timeout=timeout) as r:x=json.loads(r.read())
  return x.get("asks") or [],""
 except Exception as e:return [],f"{type(e).__name__}: {e}"
def probability_index(rows):
 out={}
 for r in rows:
  key=(str(r.get("icao") or ""),str(r.get("local_date") or ""));out[key]=r
 return out
def exact_probability(row,prob):
 try:b=int(float(str(row.get("bucket") or "")))
 except:return None,"unsupported_bucket"
 if b>=60:return None,"unsupported_fahrenheit"
 source=prob.get((row.get("station"),row.get("date")))
 if not source:return None,"missing"
 p=fnum((source.get("probabilities") or {}).get(str(b)))
 if p is None:return None,"bucket_missing"
 return (round(1-p,6) if "NO" in str(row.get("side")) else p),"available"
def classify(price,model,fill1,catalyst,base_blockers):
 blockers=list(base_blockers);edge=None if model is None else model-price-RESERVE
 if not fill1:blockers.append("one_dollar_fill_missing")
 if model is None:blockers.append("model_probability_missing")
 elif edge<0:blockers.append("no_edge_after_reserve")
 if blockers:return "BOTTOM_LOTTERY",edge,blockers
 if catalyst:return "BOTTOM_EDGE_WATCH",edge,[]
 return "BOTTOM_EDGE_NEAR",edge,["catalyst_not_confirmed"]
def build(pack,prob,fusion,book_fetch=fetch_asks):
 fusion_idx={(r.get("station"),r.get("date")):r for r in fusion};out=[]
 for row in pack:
  price=fnum(row.get("best_ask") or row.get("signal_price"));token=str(row.get("token_id") or "")
  if price is None or not .001<=price<=MAX_PRICE:continue
  model,hstatus=exact_probability(row,prob);f=fusion_idx.get((row.get("station"),row.get("date")),{});asks,error=book_fetch(token) if token else ([],"token_missing");fills={s:simulate_fill(asks,s) for s in STAKES};base=[]
  if not token:base.append("token_missing")
  if error:base.append("book_error")
  alignment=str(row.get("weather_alignment") or "");catalyst=alignment in {"strong","aligned"} and (str(f.get("fusion_status") or "").startswith("active") or str(row.get("hunt_status"))=="WATCH_FAST")
  status,edge,blockers=classify(price,model,fills[1]["filled"],catalyst,base);maxstake=max([s for s in STAKES if fills[s]["filled"]],default=0)
  out.append({"status":status,"city":row.get("city"),"station":row.get("station"),"date":row.get("date"),"side":row.get("side"),"bucket":row.get("bucket"),"price":price,"price_band":price_band(price),"token_id":token,"model_probability":model,"edge_after_reserve":None if edge is None else round(edge,6),"herbie_status":hstatus,"fusion_status":f.get("fusion_status","missing"),"cycle_delta_tmax_c":f.get("cycle_delta_tmax_c"),"trajectory_adjustment_c":f.get("trajectory_adjustment_c"),"fact_floor_applied":f.get("fact_floor_applied"),"weather_alignment":alignment,"hunt_type":row.get("hunt_type"),"fill_1":fills[1]["filled"],"avg_1":fills[1]["avg"],"fill_5":fills[5]["filled"],"avg_5":fills[5]["avg"],"fill_10":fills[10]["filled"],"avg_10":fills[10]["avg"],"max_proven_stake":maxstake,"blockers":";".join(blockers),"reason":row.get("suggested_action"),"event_url":row.get("event_url")})
 out.sort(key=lambda r:({"BOTTOM_EDGE_WATCH":0,"BOTTOM_EDGE_NEAR":1,"BOTTOM_LOTTERY":2}[r["status"]],-(r["edge_after_reserve"] or -99),r["price"]));
 for i,r in enumerate(out,1):r["rank"]=i
 return out
def main():
 prob=probability_index(jsonlines(PROB));fusion=json.loads(FUSION.read_text()).get("rows",[]) if FUSION.exists() else [];rows=build(read_csv(PACK),prob,fusion);counts={s:sum(r["status"]==s for r in rows) for s in ("BOTTOM_EDGE_WATCH","BOTTOM_EDGE_NEAR","BOTTOM_LOTTERY")};summary={"generated_at_utc":datetime.now(timezone.utc).isoformat(),"shadow_only":True,"candidates":len(rows),"counts":counts,"policy":"0.1-10c; model edge after 3c reserve; real CLOB fills"}
 with CSV.open("w",newline="") as f:w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows({k:r.get(k,"") for k in FIELDS} for r in rows)
 JSON.write_text(json.dumps({"summary":summary,"rows":rows},ensure_ascii=False,indent=2)+"\n");
 with JOURNAL.open("a") as f:
  for r in rows:f.write(json.dumps({"captured_at_utc":summary["generated_at_utc"],**r},ensure_ascii=False,sort_keys=True)+"\n")
 lines=["# P11 Bottom Entry Lab","",f"- candidates: `{len(rows)}`",f"- counts: `{counts}`","","Cheap without model edge is classified as lottery, not opportunity.","","| # | Status | City | Side | Bucket | Price | Model p | Net edge | $1/$5/$10 | Blockers |","|---:|---|---|---|---:|---:|---:|---:|---|---|"]
 for r in rows:lines.append(f"| {r['rank']} | `{r['status']}` | {r['city']} | {r['side']} | {r['bucket']} | {r['price']} | {r['model_probability'] or ''} | {r['edge_after_reserve'] or ''} | {int(r['fill_1'])}/{int(r['fill_5'])}/{int(r['fill_10'])} | {r['blockers']} |")
 MD.write_text("\n".join(lines)+"\n");print(json.dumps(summary,ensure_ascii=False,sort_keys=True));return 0
if __name__=="__main__":raise SystemExit(main())
