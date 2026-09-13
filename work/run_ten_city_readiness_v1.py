"""Bounded read-only forecast consumer, with a separate prospective journal."""
import argparse,datetime as dt,gzip,hashlib,json,sqlite3,sys,fcntl
from pathlib import Path
from zoneinfo import ZoneInfo
sys.path.insert(0,str(Path(__file__).resolve().parent))
try:from remaining_day_coverage_v1 import evaluate
except ImportError:
 sys.path.insert(0,str(Path(__file__).resolve().parents[1]));from core.remaining_day_coverage_v1 import evaluate
def utc(s):
 if not isinstance(s,str):raise ValueError('missing_timestamp')
 value=dt.datetime.fromisoformat(s.replace('Z','+00:00'))
 if value.tzinfo is None:raise ValueError('naive_timestamp')
 return value
def active_scope(root):
 raw=(root/'config/paper_city_scope_v1.json').read_bytes()
 if len(raw)>16384:raise ValueError('scope_size')
 p=json.loads(raw);stations=p.get('active_stations')
 if (p.get('schema_version')!='paper_city_scope_v1' or not isinstance(stations,list)
     or len(stations)!=10 or len(set(stations))!=10
     or any(not isinstance(s,str) or not s.isalnum() or s!=s.upper() for s in stations)
     or p.get('live_orders_allowed') is not False):raise ValueError('invalid_active_ten_city_scope')
 return stations,hashlib.sha256(raw).hexdigest()
def run(root,out):
 stations,scope_sha=active_scope(root)
 out.mkdir(parents=True,exist_ok=True)
 with (out/'run.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  now=dt.datetime.now(dt.timezone.utc);hashes={};errors={}
  def read(name):
   try:
    p=root/'outputs'/name
    if p.stat().st_size>16*1048576:raise ValueError('input_size')
    raw=p.read_bytes();hashes[name]=hashlib.sha256(raw).hexdigest();return json.loads(raw)
   except (OSError,ValueError) as e:errors[name]=type(e).__name__;return {}
  health=read('weather_delivery_health_v1/latest.json');omo=read('omo_source_experiment_v1/latest.json');pilot=read('five_city_observation_pilot_v1/latest.json')
  docs=[(n,read(n),step) for n,step in [('free_forecast_shadow_v1/latest.json',1),('free_forecast_aligned_v1/latest.json',6)]]
  cities=[]
  for station in stations:
   sources=[];models=[]
   c=next((c for c in omo.get('cities',[]) if c['station']==station),{})
   for source,p in c.get('sources',{}).items():
    sources.append(dict(source=source,observation=p.get('observation_time'),received=p.get('available_at'),qc=p.get('qc'),identity=p.get('identity')))
   h=next((c for c in health.get('cities',[]) if c['station']==station),{})
   if h:sources.append(dict(source=h['source'],observation=h['clocks']['observation'],received=h['clocks']['received']))
   for s in sources:
    try:s['age_seconds']=(now-utc(s['observation'])).total_seconds();s['receipt_delay_seconds']=(utc(s['received'])-utc(s['observation'])).total_seconds()
    except (ValueError,TypeError):s['age_seconds']=None
   for name,d,step in docs:
    for r in d.get('rows',[]):
     if r['station']!=station or r['local_date']!=now.astimezone(ZoneInfo(r['timezone'])).date().isoformat():continue
     try:q=evaluate(r['curve'],r['local_date'],r['timezone'],now.isoformat(),r['available_at_utc'],r['cycle_utc'],step)
     except (ValueError,KeyError,TypeError) as e:q=dict(usable_for_remaining_day=False,issues=[type(e).__name__])
     models.append(dict(model=r['model'],product=name,**q))
   pr=next((c for c in pilot.get('rows',[]) if c['station']==station),{})
   actual=sorted({p['model'] for v in pr.get('model_response',{}).get('components',{}).values() for p in v})
   cities.append(dict(station=station,sources=sources,coverage=models,actual_pilot_models=actual,consumer_clocks=h.get('clocks'),consumer_issues=h.get('issues'),actual_pilot_run_id=pilot.get('run_id') if pr else None,consumer_status='PILOT_RECEIPT_PRESENT' if h else 'RESEARCH_ONLY_NO_PILOT',settlement_identity_not_promoted=True))
  report=dict(schema_version='ten_city_readiness_scope_v2',active_scope_sha256=scope_sha,generated_at_utc=now.isoformat(),input_hashes=hashes,input_errors=errors,upstream_generated_at=dict(omo=omo.get('generated_at_utc'),health=health.get('generated_at_utc'),pilot=pilot.get('generated_at_utc')),cities=cities,decision_influence=False,orders_sent=False,telegram_sent=False)
  raw=json.dumps(report,sort_keys=True).encode();identity=hashlib.sha256(Path(__file__).read_bytes()+sys.modules[evaluate.__module__].__file__.encode()+Path(sys.modules[evaluate.__module__].__file__).read_bytes()).hexdigest()
  # A new observation epoch preserves the original journal and its identity.
  with sqlite3.connect(out/'journal_scope_v2.sqlite',timeout=2) as db:
   db.execute('CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT)');db.execute('CREATE TABLE IF NOT EXISTS runs(at TEXT PRIMARY KEY,body BLOB)')
   old=dict(db.execute('SELECT k,v FROM meta'))
   if old and old['identity']!=identity:raise ValueError('identity_changed_new_epoch_required')
   if not old:db.executemany('INSERT INTO meta VALUES(?,?)',[('identity',identity),('activation',now.isoformat())])
   size=db.execute('PRAGMA page_size').fetchone()[0]
   if size*db.execute('PRAGMA page_count').fetchone()[0]>120*1048576:raise ValueError('journal_budget_no_deletion')
   db.execute('PRAGMA max_page_count='+str(128*1048576//size));db.execute('INSERT INTO runs VALUES(?,?)',(now.isoformat(),gzip.compress(raw,mtime=0)));report['runs']=db.execute('SELECT count(*) FROM runs').fetchone()[0];report['activation_utc']=dict(db.execute('SELECT k,v FROM meta'))['activation'];db.commit()
  report['monitor_identity']=identity
  p=out/'latest.tmp';p.write_text(json.dumps(report,indent=2));p.replace(out/'latest.json')
  print(json.dumps(dict(at=now.isoformat(),cities=len(cities),runs=report['runs'],input_errors=errors)))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.root,a.output)
