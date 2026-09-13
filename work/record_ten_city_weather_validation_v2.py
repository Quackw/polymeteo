"""Prospective ten-city evidence, isolated from trading. Standard library only."""
import argparse,datetime as dt,fcntl,gzip,hashlib,json,sqlite3
from pathlib import Path
from zoneinfo import ZoneInfo
ZONES={'WSSS':'Asia/Singapore','EFHK':'Europe/Helsinki','EHAM':'Europe/Amsterdam','LTFM':'Europe/Istanbul','HKO':'Asia/Hong_Kong','KAUS':'America/Chicago','KHOU':'America/Chicago','KORD':'America/Chicago','KSEA':'America/Los_Angeles','KATL':'America/New_York'}
def clock(v):
 try:
  t=dt.datetime.fromisoformat(str(v).replace('Z','+00:00'));return t if t.tzinfo else None
 except ValueError:return None
def inspect(e,now):
 station=e['icao'];capture=clock(e.get('captured_at_utc'));w=e.get('weather') or {};fields=(w.get('heating_inputs') or {}).get('fields') or {};issues=[];measurements={}
 if not capture or not 0<=(now-capture).total_seconds()<=180:issues.append('PASSPORT_STALE_OR_INVALID')
 for name,f in fields.items():
  obs=clock(f.get('observed_at_utc'));received=clock(f.get('received_at_utc'))
  valid=bool(obs and received and capture and obs<=received<=capture<=now and f.get('station')==station)
  age=(now-obs).total_seconds() if obs else None
  status='FRESH' if valid and f.get('status')=='FRESH' and 0<=age<=1800 else 'UNUSABLE'
  measurements[name]=dict(status=status,provider=f.get('source'),observation=f.get('observed_at_utc'),received=f.get('received_at_utc'),age_seconds=age,delivery_seconds=(received-obs).total_seconds() if valid else None,receipt_to_passport_seconds=(capture-received).total_seconds() if valid else None)
  if name in ('temperature_c','wind_speed_knots','cloud_cover_category') and status!='FRESH':issues.append(name.upper()+'_UNUSABLE')
 if 'temperature_c' not in measurements:issues.append('TEMPERATURE_MISSING')
 high=((w.get('aviation_context') or {}).get('station_day_high_water_evidence') or {})
 if high.get('status')=='PROVEN' and (high.get('local_date')!=e.get('local_date') or high.get('station')!=station):issues.append('HIGH_WATER_IDENTITY_MISMATCH')
 if e.get('source_missing'):issues.append('UPSTREAM_SOURCE_GATE')
 return dict(station=station,day=e.get('local_date'),capture=e.get('captured_at_utc'),fields=measurements,issues=issues,model_present=bool(e.get('model')),final_distribution_status=(e.get('final_bucket_probabilities') or {}).get('status'),physical_high_water_status=high.get('status'),source_to_model_use='DELIVERED_TO_PASSPORT_NOT_PROOF_OF_FEATURE_INFLUENCE')
def enrich(events, ladder, forecasts, hashes):
 books=ladder.get('rows') or []
 for e in events:
  e.pop('settlement_contract',None)
  cutoff=clock(e.get('captured_at_utc'));contracts=[]
  for c in books:
   if c.get('event_slug')==e.get('event_slug') and c.get('settlement_identity_ready') is True and c.get('settlement_identity_status')=='MATCH' and c.get('icao')==e['icao'] and c.get('local_date')==e['local_date'] and clock(c.get('contract_fetched_at_utc')) and cutoff and clock(c['contract_fetched_at_utc'])<=cutoff:
    if c not in contracts:contracts.append(c)
  e['settlement_contract_evidence']=dict(status='PROVEN' if len(contracts)==1 else 'MISSING_OR_AMBIGUOUS',contracts=contracts,contract_registry_sha256=hashes['ladder'],binding='EXACT_EVENT_CONTRACT_FETCHED_BY_CUTOFF_NOT_PROOF_OF_MODEL_USE')
  if len(contracts)==1:e['settlement_contract']={**contracts[0],'official_source_family':contracts[0].get('polymarket_resolution_family')}
  curves=[]
  for r in forecasts.get('rows',[]):
   if r.get('station')!=e['icao'] or r.get('local_date')!=e['local_date']:continue
   available=clock(r.get('available_at_utc'));points=r.get('curve') or []
   valid=bool(cutoff and available and available<=cutoff and points and all(clock(p.get('received_at_utc')) and clock(p['received_at_utc'])<=cutoff for p in points))
   curves.append(dict(status='AVAILABLE_AT_CUTOFF' if valid else 'UNAVAILABLE_AT_CUTOFF',product=r,source_sha256=hashes['forecast']))
  e['hourly_forecast_evidence']=curves
 return events

def run(root,out):
 out.mkdir(parents=True,exist_ok=True)
 with (out/'run.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);now=dt.datetime.now(dt.timezone.utc)
  def read(path):
   p=root/path
   if p.stat().st_size>32*1024*1024:raise ValueError('INPUT_SIZE_LIMIT')
   raw=p.read_bytes();return json.loads(raw),hashlib.sha256(raw).hexdigest()
  snapshot,sha=read('outputs/atomic_probability_passport/latest.json');scope,_=read('config/paper_city_scope_v1.json')
  labels,lsha=read('outputs/official_weather_closeouts/latest.json')
  if scope.get('live_orders_allowed') is not False:raise ValueError('PAPER_SCOPE_REQUIRED')
  active=[s for s in scope['active_stations'] if s in ZONES];events=snapshot.get('events') or [];events=list(events.values()) if isinstance(events,dict) else events
  ladder,lhash=read('outputs/settlement_source_identity_runtime_v1/latest.json')
  forecasts,fhash=read('outputs/free_forecast_shadow_v1/latest.json')
  selected=enrich([e for e in events if e.get('icao') in active],ladder,forecasts,{'ladder':lhash,'forecast':fhash})
  # Retain ORIGINAL source/forecast/contract objects at collection, not reconstructed future context.
  keep=['icao','local_date','event_slug','captured_at_utc','capture_generation_id','market_unit','weather','model','final_bucket_probabilities','source_missing','settlement_source','settlement_contract','source_contract','market_rules','resolution_source','settlement_contract_evidence','hourly_forecast_evidence']
  rows=[{k:e[k] for k in keep if k in e} for e in selected]
  report=dict(generated_at_utc=now.isoformat(),input_sha256=sha,labels_sha256=lsha,active_stations=active,decision_influence=False,calibration_promoted=False,cities=[inspect(e,now) for e in selected if e['local_date']==now.astimezone(ZoneInfo(ZONES[e['icao']])).date().isoformat()])
  report['missing_current_day_stations']=sorted(set(active)-{c['station'] for c in report['cities']})
  code=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
  with sqlite3.connect(out/'journal.sqlite',timeout=2) as db:
   db.execute('PRAGMA max_page_count=131072');db.executescript('CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT);CREATE TABLE IF NOT EXISTS captures(id TEXT PRIMARY KEY,received TEXT,body BLOB);CREATE TABLE IF NOT EXISTS outcomes(id TEXT PRIMARY KEY,received TEXT,body BLOB);')
   meta=dict(db.execute('select k,v from meta'))
   if meta and meta.get('code')!=code:raise ValueError('NEW_EPOCH_REQUIRED')
   if not meta:db.executemany('insert into meta values(?,?)',[('code',code),('activation',now.isoformat())])
   body=dict(received_at=now.isoformat(),source_sha256=sha,events=rows,health=report)
   db.execute('insert or ignore into captures values(?,?,?)',(hashlib.sha256((sha+lhash+fhash).encode()).hexdigest(),now.isoformat(),gzip.compress(json.dumps(body,allow_nan=False).encode())))
   passports={k:v for k,v in labels.get('passports',{}).items() if k.split('|')[0] in active}
   db.execute('insert or ignore into outcomes values(?,?,?)',(lsha,now.isoformat(),gzip.compress(json.dumps(passports,allow_nan=False).encode())))
   report['captures']=db.execute('select count(*) from captures').fetchone()[0];report['activation']=dict(db.execute('select k,v from meta'))['activation'];db.commit()
  tmp=out/'latest.tmp';tmp.write_text(json.dumps(report,allow_nan=False));tmp.replace(out/'latest.json')
  print(json.dumps({'cities':len(report['cities']),'captures':report['captures'],'at':report['generated_at_utc']}))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.root,a.output)
