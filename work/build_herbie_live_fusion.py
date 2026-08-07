#!/usr/bin/env python3
"""Shadow fusion of Herbie cycle trend, local bias memory, and live temperature trajectory."""
from __future__ import annotations
import csv,json,math,os,statistics
from collections import defaultdict
from datetime import datetime,timezone
from pathlib import Path
from typing import Any
ROOT=Path(os.environ.get("WEATHER_HUNT_ROOT",Path(__file__).resolve().parents[1]));OUT=ROOT/"outputs";INP=ROOT/"inputs/herbie"
PROB=INP/"rolling_bucket_probabilities.jsonl";TMAX=INP/"rolling_tmax_shadow.json";HISTORY=INP/"cycle_history.jsonl";DAY=Path("/opt/polymeteo_executor/data/day_state.json")
OUTCOME=OUT/f"weather_case_outcome_tracker_{datetime.now().astimezone().date().isoformat()}.csv";BIAS=OUT/"herbie_bias_official_observations_v2.jsonl";CSV=OUT/"weather_herbie_live_fusion.csv";JSON=OUT/"weather_herbie_live_fusion.json";MD=OUT/"weather_herbie_live_fusion.md"
FIELDS=["station","date","city","cycle_utc","forecast_tmax_c","cycle_delta_tmax_c","current_temp_c","observed_max_c","observation_utc","model_temp_same_time_c","trajectory_error_c","trajectory_adjustment_c","bias_status","bias_samples","bias_c","fact_floor_applied","adjusted_tmax_c","source_quality_grade","fusion_status","decision_influence","bias_truth_policy"]
def fnum(x):
 try:return float(x) if x not in (None,"") else None
 except:return None
def lines(path):
 try:return [json.loads(x) for x in path.read_text(errors="replace").splitlines() if x.strip()]
 except FileNotFoundError:return []
def dt(x):
 try:return datetime.fromisoformat(str(x).replace("Z","+00:00"))
 except:return None
def lead_band(cycle,date):
 c=dt(cycle)
 try:d=datetime.fromisoformat(date).replace(tzinfo=timezone.utc)
 except:return "unknown"
 if not c:return "unknown"
 h=(d-c).total_seconds()/3600
 return "0-24h" if h<=24 else ("25-48h" if h<=48 else "49-72h")
def bias_estimate(observations,station,band,min_samples=5):
 vals=[fnum(r.get("error_c")) for r in observations if r.get("station")==station and r.get("lead_band")==band];vals=[x for x in vals if x is not None]
 if len(vals)<min_samples:return {"status":"insufficient_samples","samples":len(vals),"bias_c":0.0}
 return {"status":"active","samples":len(vals),"bias_c":round(statistics.median(vals),3)}
def trajectory_adjustment(error,grade,age_min):
 if error is None or age_min is None or age_min>45:return 0.0,"unusable_observation"
 weight=.5 if grade in {"A","B"} else (.25 if grade=="C" else 0.0)
 return round(max(-2,min(2,error*weight)),3),("active" if weight else "low_quality")
def nearest_model_temp(lead_rows,station,obs_utc):
 target=dt(obs_utc)
 if not target:return None
 groups=defaultdict(list)
 for r in lead_rows:
  if r.get("icao")!=station or r.get("download_status")!="ok":continue
  when=dt(r.get("valid_utc"));temp=fnum(r.get("temperature_c"))
  if when and temp is not None:groups[when].append(temp)
 if not groups:return None
 when=min(groups,key=lambda x:abs((x-target).total_seconds()))
 if abs((when-target).total_seconds())>4*3600:return None
 return round(statistics.median(groups[when]),3)
def update_bias_memory(history,outcome_rows,path):
 existing=lines(path);seen={(r.get("station"),r.get("date"),r.get("cycle_utc")) for r in existing};truth={}
 for r in outcome_rows:
  finality=str(r.get("truth_finality") or r.get("settlement_status") or "").lower()
  if finality not in {"official","official_final","settled","final"}:continue
  value=fnum(r.get("official_final_max_c") if r.get("official_final_max_c") not in (None,"") else r.get("official_bucket"));station=r.get("station");date=r.get("date")
  if value is not None and value<60 and station and date:truth[(station,date)]=value
 added=[]
 for h in history:
  key=(h.get("icao"),h.get("local_date"));forecast=fnum(h.get("tmax_p50_c"))
  if key not in truth or forecast is None or (key[0],key[1],h.get("cycle_utc")) in seen:continue
  added.append({"station":key[0],"date":key[1],"cycle_utc":h.get("cycle_utc"),"lead_band":lead_band(h.get("cycle_utc"),key[1]),"forecast_tmax_c":forecast,"truth_c":truth[key],"error_c":round(truth[key]-forecast,3)})
 if added:
  with path.open("a") as f:
   for r in added:f.write(json.dumps(r,sort_keys=True)+"\n")
 return existing+added,len(added)
def build(prob,tmax,history,day,bias):
 latest_prob={}
 for r in prob:latest_prob[(r.get("icao"),r.get("local_date"))]=r
 latest_hist={}
 for r in history:latest_hist[(r.get("icao"),r.get("local_date"))]=r
 lead=tmax.get("lead_rows") or [];rows=[]
 for (station,date),p in latest_prob.items():
  state=day.get(station) or {}; aligned=str(state.get("date") or "")==str(date);metar=(state.get("last_good_metar") or {}) if aligned else {};obs_utc=metar.get("obs_dt");current=fnum(metar.get("temp_c"));model=nearest_model_temp(lead,station,obs_utc);error=None if current is None or model is None else current-model
  grade=str((state.get("last_source_qc_info") or {}).get("source_quality_grade") or "");age=fnum(metar.get("obs_age_min"));traj,traj_status=trajectory_adjustment(error,grade,age)
  h=latest_hist.get((station,date),{});band=lead_band(p.get("cycle_utc"),date);b=bias_estimate(bias,station,band);forecast=fnum(p.get("forecast_tmax_c"));adjusted=None if forecast is None else round(forecast+b["bias_c"]+traj,3);observed_max=fnum(state.get("day_max")) if aligned else None;floor=adjusted is not None and observed_max is not None and observed_max>adjusted
  if floor:adjusted=observed_max
  rows.append({"station":station,"date":date,"city":p.get("city"),"cycle_utc":p.get("cycle_utc"),"forecast_tmax_c":forecast,"cycle_delta_tmax_c":h.get("cycle_delta_tmax_c"),"current_temp_c":current,"observed_max_c":observed_max,"observation_utc":obs_utc,"model_temp_same_time_c":model,"trajectory_error_c":None if error is None else round(error,3),"trajectory_adjustment_c":traj,"bias_status":b["status"],"bias_samples":b["samples"],"bias_c":b["bias_c"],"fact_floor_applied":floor,"adjusted_tmax_c":adjusted,"source_quality_grade":grade,"fusion_status":(("active_fact_floor" if floor else traj_status) if aligned else "market_date_not_current_local_day"),"decision_influence":False,"bias_truth_policy":"official_final_only"})
 return rows
def main():
 prob=lines(PROB);tmax=json.loads(TMAX.read_text());history=lines(HISTORY);day=json.loads(DAY.read_text());outcomes=list(csv.DictReader(OUTCOME.open())) if OUTCOME.exists() else [];bias,added=update_bias_memory(history,outcomes,BIAS);rows=build(prob,tmax,history,day,bias)
 with CSV.open("w",newline="") as f:w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(rows)
 summary={"generated_at_utc":datetime.now(timezone.utc).isoformat(),"rows":len(rows),"trajectory_active":sum(str(r["fusion_status"]).startswith("active") for r in rows),"fact_floor_applied":sum(bool(r["fact_floor_applied"]) for r in rows),"bias_active":sum(r["bias_status"]=="active" for r in rows),"bias_observations_added":added,"shadow_only":True,"decision_influence":False,"bias_truth_policy":"official_final_only"};JSON.write_text(json.dumps({"summary":summary,"rows":rows},ensure_ascii=False,indent=2)+"\n")
 text=["# Herbie Live Fusion","",f"- rows: `{summary['rows']}`",f"- trajectory active: `{summary['trajectory_active']}`",f"- bias active: `{summary['bias_active']}`",f"- new bias observations: `{added}`","","Bias requires at least 5 settled city/lead observations. Fusion is shadow-only.","","| City | Date | Herbie | Cycle Δ | Fact-model now | Traj adj | Bias | Adjusted Tmax |","|---|---|---:|---:|---:|---:|---|---:|"]
 for r in rows:text.append(f"| {r['city']} | {r['date']} | {r['forecast_tmax_c']} | {r['cycle_delta_tmax_c'] or ''} | {r['trajectory_error_c'] or ''} | {r['trajectory_adjustment_c']} | `{r['bias_status']}:{r['bias_samples']}` | {r['adjusted_tmax_c']} |")
 MD.write_text("\n".join(text)+"\n");print(json.dumps(summary,sort_keys=True));return 0
if __name__=="__main__":raise SystemExit(main())
