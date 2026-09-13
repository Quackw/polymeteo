"""Bounded offline source join and remaining-heating consumer; no network/trades."""
import argparse,gzip,hashlib,json,sqlite3,sys,time,fcntl
from pathlib import Path
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.heating_observation_overlay_v1 import apply as overlay_observations
from core.free_forecast_pair_v1 import unpack
from core.remaining_heating_state_v1 import evaluate,clock,ZONES
from core.research_airport_scope_v1 import ACTIVE_ZONES, CANDIDATE_ZONES

def encode(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(x):return hashlib.sha256(x).hexdigest()

def history_for_version(previous, calculation_id, stored_calculation_id=None):
    # Trend cache cannot mix old rounded observations with a new normalization.
    # Immutable runs remain intact; only matching-version working state is reused.
    body=json.loads(previous[0]) if previous else {}
    return body if stored_calculation_id==calculation_id else {}
def read(path,cap):
    with open(path,'rb') as f:b=f.read(cap+1)
    if len(b)>cap:raise ValueError('INPUT_TOO_LARGE')
    return b

def join(event,product,envelope,model):
    station=event['icao'];day=event['local_date'];zone=ZONES[station]
    following=(datetime.fromisoformat(day)+timedelta(days=1)).date().isoformat()
    rows=[r for r in product['rows'] if r['station']==station and r['model']==model and r['local_date'] in {day,following}]
    if len(rows)!=2 or len({r['local_date'] for r in rows})!=2:raise ValueError('TWO_LOCAL_DAY_ROWS_REQUIRED')
    points=[]
    for r in rows:
        if r.get('timezone')!=zone or r.get('cycle_utc')!=product['cycle_utc']:raise ValueError('FORECAST_ROW_IDENTITY')
        points+=r['curve']
    return dict(station=station,local_date=day,model=model,cycle_utc=product['cycle_utc'],
                received_at_utc=envelope['paired_at_utc'],curve=points,
                source_component_sha256=envelope['inputs']['direct']['sha256'],pair_id=envelope['pair_id'])

def _run(snapshot,pair,scope,output,as_of=None,observation_snapshot=None,research_candidates_only=False):
    started=time.monotonic();now=clock(as_of) if as_of else datetime.now(timezone.utc);output.mkdir(parents=True,exist_ok=True)
    calculation_id=sha(Path(__file__).read_bytes()+b''.join((ROOT/('core/'+n+'.py')).read_bytes() for n in ('remaining_heating_state_v1','heating_observation_overlay_v1','current_airport_observation_v1','heating_weather_inputs_v1','raw_metar_binding_v1','research_airport_scope_v1')))
    report=dict(calculation_id=calculation_id,schema_version='ten_city_hourly_context_v1',generated_at_utc=now.isoformat(),status='ERROR',decision_influence=False,orders_sent=False,events=[])
    try:
        raw=read(snapshot,20_000_000);p=json.loads(raw);rawpair=read(pair,10_000_000);inputs,env=unpack(rawpair,now.isoformat());product=json.loads(inputs['direct'])
        active=json.loads(read(scope,100_000))['active_stations']
        if set(active)!=set(ACTIVE_ZONES):raise ValueError('ACTIVE_SCOPE_CHANGED')
        if research_candidates_only:active=list(CANDIDATE_ZONES)
        report.update(cohort='research_candidates' if research_candidates_only else 'active_ten',expected_stations=sorted(active))
        captured=clock(p.get('captured_at_utc'))
        if not captured or not 0<=(now-captured).total_seconds()<=1200:raise ValueError('PASSPORT_STALE_OR_FUTURE')
        overlay=[]
        if observation_snapshot:
            observation_raw=read(observation_snapshot,10_000_000)
            p,overlay=overlay_observations(p,json.loads(observation_raw),now.isoformat())
            report.update(observation_snapshot_sha256=sha(observation_raw),observation_overlay=overlay,
                          input_mode='DIAGNOSTIC_OBSERVATION_JOIN',passport_reference_generation_id=p['capture_generation_id'])
        # Repeated polls of the same report do not trigger another calculation.
        semantic=[(r['station'],r['local_date'],r['observation']['source_observation_id']) for r in overlay]
        ident=sha(raw+rawpair+calculation_id.encode()+encode(semantic)+encode(sorted(active)));report.update(capture_generation_id=p['capture_generation_id'],snapshot_sha256=sha(raw),pair_sha256=sha(rawpair),pair_id=env['pair_id'],cycle_utc=env['cycle_utc'])
        with sqlite3.connect(output/'evidence.sqlite',timeout=2) as db:
            db.execute('PRAGMA max_page_count=16384') # 64 MiB at verified 4 KiB pages.
            if db.execute('PRAGMA page_size').fetchone()[0]!=4096:raise ValueError('UNEXPECTED_PAGE_SIZE')
            db.executescript('CREATE TABLE IF NOT EXISTS curves(sha TEXT PRIMARY KEY,body BLOB);CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,received TEXT,body BLOB);CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY,body TEXT);CREATE TABLE IF NOT EXISTS state_version(id INTEGER PRIMARY KEY,calculation_id TEXT);')
            if db.execute('SELECT 1 FROM runs WHERE id=?',(ident,)).fetchone():
                return dict(status='UNCHANGED_INPUTS',decision_influence=False,orders_sent=False,wall_seconds=time.monotonic()-started)
            previous=db.execute('SELECT body FROM state WHERE id=1').fetchone();stored_version=db.execute('SELECT calculation_id FROM state_version WHERE id=1').fetchone();history=history_for_version(previous,calculation_id,stored_version[0] if stored_version else None)
            for event in p['events']:
                st=event['icao'];day=event['local_date']
                if st not in active or day!=now.astimezone(ZoneInfo(ZONES[st])).date().isoformat():continue
                key=st+'|'+day;prior=history.get(key,[]);base=evaluate(event,prior,now.isoformat());obs=base.get('observation')
                w=event.get('weather') or {}
                input_weather=dict(current_observation=w.get('current_observation'),running_daily_max_c=w.get('running_daily_max_c'),heating_inputs={'fields':{'temperature_c':((w.get('heating_inputs') or {}).get('fields') or {}).get('temperature_c')}})
                for name in ('operational_running_daily_max_c','official_history_running_daily_max_c','maximum_local_day_check','settlement_source_authority'):
                    if name in w:input_weather[name]=w[name]
                row=dict(station=st,local_date=day,event_slug=event['event_slug'],input_weather=input_weather,observation_state=base,models=[])
                for model in ('gfs','icon'):
                    try:
                        f=join(event,product,env,model);body=encode(f);digest=sha(body);value=evaluate(event,prior,now.isoformat(),f)
                        db.execute('INSERT OR IGNORE INTO curves VALUES(?,?)',(digest,gzip.compress(body,mtime=0)))
                        row['models'].append(dict(model=model,curve_sha256=digest,diagnostic=value))
                    except (ValueError,KeyError,TypeError) as ex:row['models'].append(dict(model=model,status='UNAVAILABLE',reason=str(ex)))
                if obs:
                    points=prior+[obs];points=[x for x in points if 0<=(now-clock(x['observed_at_utc'])).total_seconds()<=7200]
                    history[key]=list({(x['source'],x['observed_at_utc'],x['temperature_c']):x for x in points}.values())
                report['events'].append(row)
            history={k:v for k,v in history.items() if k.split('|')[1]==now.astimezone(ZoneInfo(ZONES[k.split('|')[0]])).date().isoformat()}
            report['available_models']=sum(m.get('diagnostic',{}).get('status')=='AVAILABLE_RESEARCH' for e in report['events'] for m in e['models'])
            report['status']='OK' if len(report['events'])==len(active) and report['available_models']==2*len(active) else 'PARTIAL'
            db.execute('INSERT OR IGNORE INTO runs VALUES(?,?,?)',(ident,now.isoformat(),gzip.compress(encode(report),mtime=0)))
            db.execute('INSERT OR REPLACE INTO state VALUES(1,?)',(encode(history).decode(),));db.execute('INSERT OR REPLACE INTO state_version VALUES(1,?)',(calculation_id,));db.commit()
            report['stored_runs']=db.execute('SELECT count(*) FROM runs').fetchone()[0];report['stored_curves']=db.execute('SELECT count(*) FROM curves').fetchone()[0]
    except Exception as ex:report.update(status='ERROR',error=str(ex))
    report['ready_at_utc']=datetime.now(timezone.utc).isoformat()
    report['wall_seconds']=time.monotonic()-started
    temp=output/'latest.json.tmp';temp.write_bytes(encode(report));temp.replace(output/'latest.json');return report
def run(snapshot,pair,scope,output,as_of=None,observation_snapshot=None,research_candidates_only=False):
    output.mkdir(parents=True,exist_ok=True)
    with (output/'writer.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return dict(status='WRITER_BUSY',decision_influence=False,orders_sent=False)
        return _run(snapshot,pair,scope,output,as_of,observation_snapshot,research_candidates_only)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for n in ('snapshot','pair','scope','output'):p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--research-candidates-only',action='store_true');p.add_argument('--as-of');p.add_argument('--observation-snapshot',type=Path);a=p.parse_args();r=run(a.snapshot,a.pair,a.scope,a.output,a.as_of,a.observation_snapshot,a.research_candidates_only)
    print(json.dumps({k:v for k,v in r.items() if k!='events'}));sys.exit(1 if r['status']=='ERROR' else 0)
