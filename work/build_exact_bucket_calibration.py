#!/usr/bin/env python3
"""Calibrate model Tmax errors by city and lead time from immutable history."""
from __future__ import annotations
import argparse,csv,json,math
from collections import defaultdict
from datetime import datetime,timezone
from pathlib import Path
from statistics import mean,median
from typing import Any
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/"outputs"
def fnum(v:Any):
 try:return float(v)
 except (TypeError,ValueError):return None
def dt(v:Any):
 try:return datetime.fromisoformat(str(v).replace("Z","+00:00"))
 except:return None
def truth_c(v:Any):
 x=fnum(v)
 if x is None:return None
 return (x-32)*5/9 if x>55 else x
def read_jsonl(p:Path):
 if not p.exists():return
 with p.open(encoding="utf-8",errors="replace") as h:
  for line in h:
   try:x=json.loads(line)
   except:continue
   if isinstance(x,dict):yield x
def outcomes(out:Path):
 idx={}
 for p in sorted(out.glob("weather_case_outcome_tracker_*.csv")):
  with p.open(encoding="utf-8",errors="replace",newline="") as h:
   for r in csv.DictReader(h):
    value=truth_c(r.get("latest_observed_max_c"));key=(str(r.get("station") or "").upper(),str(r.get("date") or ""))
    status=str(r.get("outcome_status") or "")
    if value is not None and key[0] and key[1] and ("provisional" in status or "closed" in status):idx[key]=value
 return idx
def lead_bin(hours:float):
 if hours<=24:return "0-24h"
 if hours<=48:return "25-48h"
 return "49-72h"
def build(out:Path):
 truth=outcomes(out);samples=[]
 for model in ("ifs","aifs"):
  for r in read_jsonl(out/"models"/f"{model}_tmax_shadow_history.jsonl") or []:
   key=(str(r.get("icao") or "").upper(),str(r.get("local_date") or ""));actual=truth.get(key);forecast=fnum(r.get("tmax_c"));cycle=dt(r.get("cycle_utc"));valid=dt(r.get("tmax_valid_utc"))
   if actual is None or forecast is None or cycle is None or valid is None:continue
   lead=max(0,(valid-cycle).total_seconds()/3600);samples.append({"model":model,"station":key[0],"date":key[1],"lead_hours":round(lead,2),"lead_bin":lead_bin(lead),"forecast_c":forecast,"truth_c":actual,"error_c":forecast-actual})
 groups=defaultdict(list)
 for s in samples:
  groups[(s["model"],s["station"],s["lead_bin"])].append(s["error_c"]);groups[(s["model"],"ALL",s["lead_bin"])].append(s["error_c"])
 rows=[]
 for (model,station,lead),errors in sorted(groups.items()):
  bias=mean(errors);mae=mean(abs(x) for x in errors);rmse=math.sqrt(mean(x*x for x in errors));rows.append({"model":model,"station":station,"lead_bin":lead,"samples":len(errors),"status":"usable" if len(errors)>=5 else "insufficient_samples","bias_c":round(bias,4),"mae_c":round(mae,4),"rmse_c":round(rmse,4),"median_error_c":round(median(errors),4)})
 summary={"generated_at_utc":datetime.now(timezone.utc).replace(microsecond=0).isoformat(),"paired_samples":len(samples),"groups":len(rows),"usable_groups":sum(r["status"]=="usable" for r in rows),"policy":"shadow calibration; provisional/closed facts; city+lead requires >=5 samples"};return samples,rows,summary
def main():
 p=argparse.ArgumentParser();p.add_argument("--outputs",type=Path,default=OUT);a=p.parse_args();samples,rows,s=build(a.outputs);base=a.outputs/"exact_bucket_calibration";base.with_suffix(".json").write_text(json.dumps({"summary":s,"calibration":rows,"samples":samples},ensure_ascii=False,indent=2)+"\n");base.with_suffix(".md").write_text("# Exact Bucket Calibration\n\n"+"\n".join(f"- {k}: `{v}`" for k,v in s.items())+"\n\nNo city/lead correction is used before five paired samples.\n");print(json.dumps(s,ensure_ascii=False,sort_keys=True));return 0
if __name__=="__main__":raise SystemExit(main())
