#!/usr/bin/env python3
"""First-receipt latency, separating repeat polls, publication cadence and model delay."""
import argparse,gzip,json,sqlite3
from datetime import datetime,timezone,timedelta
from pathlib import Path
from statistics import median

def utc(s):return datetime.fromisoformat(s.replace('Z','+00:00')).astimezone(timezone.utc)
def stats(values):
 v=sorted(values)
 return dict(count=len(v),p50_seconds=median(v) if v else None,p90_seconds=v[min(len(v)-1,int(.9*len(v)))] if v else None,max_seconds=max(v) if v else None)

def summarize(rows,now,hours=6):
 start=now-timedelta(hours=hours);seen=set();by={};last_poll={}
 # Include a preceding run; its observations are left-censored and excluded.
 for cutoff,ready,records in rows:
  for r in records:
   s=r['station'];p=r.get('current') or {};ob=p.get('observed_at_utc');rec=p.get('received_at_utc');value=p.get('temperature_c')
   if not ob or not rec:continue
   key=(s,p.get('source'),ob,value)
   last_poll[s]=dict(observation=ob,received=rec,temperature_c=value)
   if key in seen:continue
   seen.add(key)
   if utc(cutoff)<start:continue
   delay=(utc(rec)-utc(ob)).total_seconds()
   if delay<0:continue
   by.setdefault(s,[]).append(dict(observation=ob,first_received=rec,temperature_c=value,
       observation_to_first_receipt_seconds=delay,receipt_to_v2_seconds=(utc(ready)-utc(rec)).total_seconds() if ready else None))
 result=[]
 for s,rr in sorted(by.items()):
  times=sorted({utc(r['observation']) for r in rr});cadence=[(b-a).total_seconds() for a,b in zip(times,times[1:]) if b>a]
  result.append(dict(station=s,new_records=len(rr),observation_to_first_receipt=stats([r['observation_to_first_receipt_seconds'] for r in rr]),
     receipt_to_model=stats([r['receipt_to_v2_seconds'] for r in rr if r['receipt_to_v2_seconds'] is not None and r['receipt_to_v2_seconds']>=0]),
     observed_record_spacing=stats(cadence),latest_new_record=rr[-1],latest_poll=last_poll[s],
     latest_observation_age_seconds=(now-utc(last_poll[s]['observation'])).total_seconds()))
 return result

def run(root,out):
 now=datetime.now(timezone.utc);start=(now-timedelta(hours=6)).isoformat();o=root/'outputs'
 ro=lambda p:sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True,timeout=2)
 with ro(o/'five_city_observation_pilot_v1/journal.sqlite') as src,ro(o/'five_city_pilot_v2/journal.sqlite') as v2:
  prior=src.execute('SELECT max(at) FROM runs WHERE at<?',(start,)).fetchone()[0]
  ready=dict(v2.execute('SELECT id,ready_at FROM runs WHERE source_at>=?',(prior or start,)))
  rows=((at,ready.get(rid),json.loads(gzip.decompress(blob))['rows']) for rid,at,blob in src.execute('SELECT id,at,report FROM runs WHERE at>=? ORDER BY at',(prior or start,)))
  result=dict(generated_at_utc=now.isoformat(),window_hours=6,preceding_run_available=prior is not None,
    cities=summarize(rows,now),scope='five_city_shadow_only',decision_influence=False,
    limitations='First receipt visible in this collector, not provider publication time. Record spacing is observed sample cadence, not guaranteed station schedule. Corrections may change temperature at the same timestamp. Model delays include historical backlog; inspect latest records separately.')
 out.mkdir(parents=True,exist_ok=True);p=out/'first_receipt_latency.tmp';p.write_text(json.dumps(result,indent=2));p.replace(out/'first_receipt_latency.json');return result
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();r=run(a.root,a.output);print(json.dumps(r))
