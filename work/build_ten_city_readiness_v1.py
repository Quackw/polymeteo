"""Offline readiness evidence. No active-city or trading mutations."""
import sys,json,datetime as dt,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.remaining_day_coverage_v1 import evaluate

def run(path):
 x=json.loads(path.read_bytes());cutoff=x['omo_source_experiment_v1/latest.json']['generated_at_utc'];rows=[]
 for product in ['free_forecast_shadow_v1/latest.json','free_forecast_aligned_v1/latest.json']:
  for r in x[product]['rows']:
   local=dt.datetime.fromisoformat(cutoff.replace('Z','+00:00')).astimezone(__import__('zoneinfo').ZoneInfo(r['timezone']))
   if r['local_date']!=local.date().isoformat():continue
   q=evaluate(r['curve'],r['local_date'],r['timezone'],cutoff,r['available_at_utc'],r['cycle_utc'],6 if 'aligned' in product else 1)
   rows.append(dict(station=r['station'],model=r['model'],product=product,**q))
 cities=[]
 for c in x['omo_source_experiment_v1/latest.json']['cities']:
  streams={s:dict(age_minutes=round(v['age_seconds']/60,1),qc=v.get('qc'),identity=v.get('identity')) for s,v in c['sources'].items()}
  cities.append(dict(station=c['station'],observations=streams,consumer_status='OMO_RESEARCH_ONLY',models=[r for r in rows if r['station']==c['station']]))
 for c in x['weather_delivery_health_v1/latest.json']['cities']:
  cities.append(dict(station=c['station'],observations={c['source']:dict(age_minutes=round(c['latency']['observation_age_seconds']/60,1))},consumer_status=c['status'],consumer_issues=c['issues'],models=[r for r in rows if r['station']==c['station']]))
 report=dict(cutoff_utc=cutoff,input_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),status='CANDIDATE_REVIEW_NOT_PRODUCTION_SELECTION',cities=cities,decision_influence=False,global_ranking_proven=False)
 (path.parent/'readiness.json').write_text(json.dumps(report,indent=2))
 for c in cities:
  print(c['station'],c['observations'],'usable',[(r['model'],r['sample_step_hours']) for r in c['models'] if r['usable_for_remaining_day']],'consumer',c['consumer_status'])
if __name__=='__main__':run(Path(sys.argv[1]))
