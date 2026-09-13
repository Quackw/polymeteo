"""Isolated read-only weather consumer, writes only bounded own report."""
import argparse,json,sys,hashlib
from pathlib import Path
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core.remaining_source_boundary_v1 import evaluate_source_event
from core.remaining_context_observation_v1 import apply as apply_fast_observation
from core.paper_peak_context_v1 import read_context
from core.research_airport_scope_v1 import ZONES

def read_bytes(path,limit):
 with Path(path).open('rb') as f:raw=f.read(limit+1)
 if len(raw)>limit:raise ValueError('INPUT_TOO_LARGE')
 return raw

def load(path,limit):
 return json.loads(read_bytes(path,limit))

def run(snapshot,scope,source,context,output):
 now=datetime.now(timezone.utc);snapshot_raw=read_bytes(snapshot,32*1024*1024);s=json.loads(snapshot_raw);sc=load(scope,65536);cache=load(source,8*1024*1024);rows=[]
 try:
  context_raw=read_bytes(context/'latest.json',2*1024*1024);context_report=json.loads(context_raw)
 except (OSError,ValueError):
  context_raw=b'';context_report={}
 for st in sc['active_stations']:
  day=now.astimezone(ZoneInfo(ZONES[st])).date().isoformat()
  matches=[e for e in s['events'] if e['icao']==st and e['local_date']==day]
  r={'station':st,'local_date':day,'status':'UNAVAILABLE','reason':'CURRENT_EVENT_NOT_UNIQUE'}
  if len(matches)==1:
   e=matches[0];c=read_context(context,st,day);entry=cache.get(st+'|'+day) or {};receipt=entry.get('receipt')
   e,delivery=apply_fast_observation(e,context_report,c,passport_sha256=hashlib.sha256(snapshot_raw).hexdigest(),context_report_sha256=hashlib.sha256(context_raw).hexdigest(),generation_id=s.get('capture_generation_id'),as_of=now.isoformat())
   r['observation_delivery']=delivery
   v=evaluate_source_event(e,c,receipt,as_of=now.isoformat(),residual_std_c=1.5)
   # Keep rows/provenance compact, not raw source or repeated forecast curves.
   r.update({k:v.get(k) for k in ('status','reason','operational_max_c','source_max_c','future_source_alignment','rows')})
   r['event_slug']=e['event_slug'];r['old_rows']=(e.get('final_bucket_probabilities') or {}).get('rows',[])
   new={q['bucket_label']:q for q in (v.get('rows') or [])}
   r['comparison']=[{'bucket_label':q['bucket_label'],'old_yes':q['yes_probability'],
       'new_yes':new[q['bucket_label']]['yes_probability'],
       'delta_yes':new[q['bucket_label']]['yes_probability']-q['yes_probability']} for q in r['old_rows'] if q['bucket_label'] in new]
   r['context_generated_at']=c.get('source_report_generated_at')
   r['source_received_at']=(v.get('source_proof') or {}).get('received_time')
   r['maximum_evidence_role']=(v.get('source_proof') or {}).get('evidence_role')
   r['source_latest_observation_fresh']=(v.get('source_proof') or {}).get('current_observation_fresh')
   r['input_reasons']=[d.get('reason') for d in v.get('diagnostics',[]) if d.get('reason')]
   r['source_observed_at']=(v.get('source_proof') or {}).get('latest_observation_time')
   r['context_status']=c.get('status');r['source_reason']=(v.get('source_proof') or {}).get('reason')
   r['observation_utc']=(e.get('weather',{}).get('current_observation') or {}).get('observation_utc') or e.get('weather',{}).get('source_observed_at_utc')
   r['current_temp_c']=e.get('weather',{}).get('current_temp_c')
   r['operational_max_c']=e.get('weather',{}).get('running_daily_max_c')
   r['forecast_models']=[f.get('model') for f in c.get('forecasts',[])]
  rows.append(r)
 code_files=sorted((Path(__file__).resolve().parents[1]/'core').glob('*.py'))+[Path(__file__).resolve()]
 code_hash=hashlib.sha256(b''.join(f.read_bytes() for f in code_files)).hexdigest()
 report={'code_sha256':code_hash,'generated_at_utc':now.isoformat(),'snapshot_at':s.get('captured_at_utc'),'scope_revision':sc.get('revision'),'rows':rows,'decision_influence':False,'orders_sent':False,'residual_std_c':1.5,'uncertainty_status':'SCENARIO_NOT_CALIBRATED'}
 out=Path(output);out.mkdir(parents=True,exist_ok=True);tmp=out/'latest.tmp';tmp.write_text(json.dumps(report,ensure_ascii=False));tmp.replace(out/'latest.json')
 print(json.dumps({'stations':len(rows),'available':sum(r['status']=='SHADOW_SENSITIVITY_ONLY' for r in rows),'decision_influence':False}))
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('snapshot','scope','source','context','output'):p.add_argument('--'+n,required=True,type=Path)
 a=p.parse_args();run(**vars(a))
