"""Offline full-grid experiment; accepts frozen inputs, writes only analysis."""
import json,sys,argparse,collections,hashlib
from pathlib import Path
from datetime import datetime
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core.full_grid_research_v1 import evaluate
from core.remaining_source_boundary_v1 import evaluate_source_event
from core.paper_cooling_assessment_v1 import assess
from core.remaining_final_distribution_v1 import build

def run(data, metadata, decisions):
 meta={g['at']:{e['event_slug']:e for e in g['events']} for g in metadata}
 recorded={g['at']:g['rows'] for g in decisions['generations']}
 output=[]
 for g in data['generations']:
  for x in g['events']:
   e=x['event']|meta.get(g['at'],{}).get(x['event']['event_slug'],{})
   v=evaluate_source_event(e,x['context'],x['source_receipt'],as_of=g['at'],residual_std_c=1.5)
   if v['status']!='SHADOW_SENSITIVITY_ONLY':
    output.append(dict(at=g['at'],station=e['icao'],status='UNAVAILABLE',reason=v.get('reason')));continue
   cooling=assess(e,x['context'],as_of=g['at']).get('paper_post_peak_condition_met') is True
   old_by={r['bucket_label']:r['yes_probability'] for r in e['final_bucket_probabilities']['rows']}
   old=v|{'rows':[q|{'yes_probability':old_by[q['bucket_label']]} for q in v['rows']]}
   comparisons={name:evaluate(e,d,at=datetime.fromisoformat(g['at']),cooling_confirmed=cooling) for name,d in [('old_full_grid',old),('new_full_grid',v)]}
   actual=[r for r in recorded.get(g['at'],[]) if r.get('event_slug')==e['event_slug']]
   actual_tokens={r.get('token_id') for r in actual}
   for rs in comparisons.values():
    for r in rs:r['in_recorded_selection']=r['token_id'] in actual_tokens
   stress={str(s):build(buckets=v['rows'],achieved_max_c=v['source_max_c'],future_peaks_c=v['future_peaks_c'],residual_std_c=s)['rows'] for s in (.5,1.,1.5,2.,3.)}
   output.append(dict(at=g['at'],station=e['icao'],event_slug=e['event_slug'],day=e['local_date'],status='REPLAYED',comparisons=comparisons,actual_selection=[{k:r.get(k) for k in ['token_id','role','side','status','blocking_reasons']} for r in actual],sigma_sensitivity=stress,source_max_c=v['source_max_c'],current_c=e['weather'].get('current_temp_c'),peaks=v['future_peaks_c']))
 return dict(decision_influence=False,orders_sent=False,promotion_ready=False,rows=output)

if __name__=='__main__':
 p=argparse.ArgumentParser()
 for k in ('input','metadata','decisions','output'):p.add_argument('--'+k,type=Path,required=True)
 a=p.parse_args();r=run(json.loads(a.input.read_text()),json.loads(a.metadata.read_text()),json.loads(a.decisions.read_text()));a.output.write_text(json.dumps(r,indent=2))
 print(collections.Counter(x['status'] for x in r['rows']))
 for name in ['old_full_grid','new_full_grid']:
  rows=[q|{'station':x['station']} for x in r['rows'] for q in x.get('comparisons',{}).get(name,[]) if q['status']=='RESEARCH_PRICE_CANDIDATE']
  print(name,'snapshots',len(rows),'unique tokens',len({q['token_id'] for q in rows}),'outside existing selection',len({q['token_id'] for q in rows if not q['in_recorded_selection']}),collections.Counter(q['station'] for q in rows))
