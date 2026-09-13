#!/usr/bin/env python3
"""Bounded hourly journal of receipt-bound, free METAR/NWP predictions."""
import argparse
from collections import Counter
from datetime import datetime,timezone
import fcntl
import gzip
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import sys
import time
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.bounded_public_market_reads_v1 import PublicReads
from core.bounded_public_metar_reads_v1 import MetarReads
from core.free_market_model_v2 import fingerprint,utc
from core.free_metar_intraday_v1 import prepare,predict,policy_check
from core.free_metar_observations_v1 import decode,require
from core.native_intraday_inputs_v1 import current_events
from work.build_free_metar_intraday_v1 import CODE as MODEL_CODE

CODE=tuple(MODEL_CODE)+('core/bounded_public_market_reads_v1.py','core/bounded_public_metar_reads_v1.py',
    'work/collect_free_metar_intraday_v1.py')
INPUTS={'native':'outputs/free_market_model_v2_pair_v1/latest.json','passport':'outputs/atomic_probability_passport/latest.json',
    'pair':'outputs/free_forecast_pair_v1/latest.json','plan':'config/free_forecast_plan_v1.json'}


def now():return datetime.now(timezone.utc).isoformat()
def encoded(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(raw):return hashlib.sha256(raw).hexdigest()


def bounded(path,limit):
    require(path.stat().st_size<=limit,'metar_collection_input_limit:'+path.name)
    with path.open('rb') as handle:raw=handle.read(limit+1)
    require(len(raw)<=limit,'metar_collection_input_limit:'+path.name);return raw


def expanded(blob,limit):
    with gzip.GzipFile(fileobj=io.BytesIO(blob)) as handle:raw=handle.read(limit+1)
    require(len(raw)<=limit,'metar_collection_expansion_limit');return raw


def collection_policy(p):
    require(p['schema_version']=='free_metar_collection_policy_v1','metar_collection_schema')
    require(p['shadow_only'] is True and all(p[k] is False for k in ['decision_influence','live_trading_allowed','paid_api_allowed']),'metar_collection_not_shadow')
    require(p['phase_hours']==1,'metar_collection_phase_changed')
    for name,maximum in [('max_cases_per_run',60),('max_stored_cases',60000),('max_database_mib',1024),
        ('max_wall_seconds',70),('max_metar_wall_seconds',40),('max_metar_requests',24),('max_metar_response_bytes',500000),
        ('max_metar_total_bytes',12000024),('max_metar_cache_age_seconds',1200),('max_http_requests',4),
        ('max_http_response_bytes',2000000),('max_http_total_bytes',8000004),('http_timeout_seconds',8),
        ('max_input_bytes',16000000),('max_case_bytes',300000)]:
        require(isinstance(p[name],int) and 0<p[name]<=maximum,'metar_collection_policy_limit:'+name)


def phase_key(identity,event,at):
    local=utc(at).astimezone(ZoneInfo(event['timezone']))
    require(local.date().isoformat()==event['local_date'],'metar_collection_day_changed')
    return fingerprint([identity,event['station'],event['local_date'],event['event_slug'],local.hour]),local.hour


def initialize(db,identity,model_identity,p,code,mode):
    tables={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if tables:
        require('meta' in tables,'metar_collection_foreign_database')
        row=db.execute("SELECT value FROM meta WHERE key='identity'").fetchone()
        require(row is not None and row[0]==identity,'metar_collection_changed_use_new_journal')
    db.executescript('''CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS inputs(sha TEXT PRIMARY KEY,body BLOB NOT NULL,kind TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY,station TEXT NOT NULL,day TEXT NOT NULL,hour INTEGER NOT NULL,cutoff TEXT NOT NULL,body BLOB NOT NULL);
      CREATE TABLE IF NOT EXISTS rules(slug TEXT PRIMARY KEY,sha TEXT NOT NULL,receipt TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS metar(query TEXT PRIMARY KEY,sha TEXT NOT NULL,receipt TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS attempts(id TEXT PRIMARY KEY,station TEXT NOT NULL,first_at TEXT NOT NULL,last_at TEXT NOT NULL,count INTEGER NOT NULL,status TEXT NOT NULL,reason TEXT);
    ''')
    if not tables:
        values=dict(identity=identity,model_identity=model_identity,policy=encoded(p).decode(),code=encoded(code).decode(),evaluation_mode=mode,epoch=now())
        db.executemany('INSERT INTO meta VALUES(?,?)',values.items())
    page_size=db.execute('PRAGMA page_size').fetchone()[0];cap=p['max_database_mib']*1048576//page_size
    require(db.execute('PRAGMA page_count').fetchone()[0]<cap,'metar_collection_database_full')
    db.execute('PRAGMA max_page_count='+str(cap));db.commit()


def save(db,raw,kind):
    digest=sha(raw)
    db.execute('INSERT OR IGNORE INTO inputs VALUES(?,?,?)',(digest,gzip.compress(raw,mtime=0),kind))
    return digest


def read_input(db,digest,limit):
    row=db.execute('SELECT body FROM inputs WHERE sha=?',(digest,)).fetchone();require(row is not None,'metar_collection_input_missing')
    raw=expanded(row[0],limit);require(sha(raw)==digest,'metar_collection_input_changed');return raw


def rule_fresh(slug,entry,at,p,model_policy):
    try:
        raw=entry['body_utf8'].encode();r=entry['receipt']
        return (len(raw)<=p['max_http_response_bytes'] and sha(raw)==r['sha256'] and r['http_status']==200
            and r['url']=='https://gamma-api.polymarket.com/events/slug/'+slug
            and utc(r['request_started_at_utc'])<=utc(r['received_at_utc'])<=utc(at)
            and (utc(at)-utc(r['received_at_utc'])).total_seconds()<=model_policy['max_rule_age_seconds'])
    except (TypeError,KeyError,ValueError):return False


def save_rule(db,slug,entry):
    row=db.execute('SELECT receipt FROM rules WHERE slug=?',(slug,)).fetchone()
    if row and utc(json.loads(row[0])['received_at_utc'])>=utc(entry['receipt']['received_at_utc']):return
    digest=save(db,entry['body_utf8'].encode(),'gamma_rule')
    db.execute('INSERT INTO rules VALUES(?,?,?) ON CONFLICT(slug) DO UPDATE SET sha=excluded.sha,receipt=excluded.receipt',
        (slug,digest,encoded(entry['receipt']).decode()))


def rules_for(db,slugs,p):
    result={};total=0
    for slug in slugs:
        row=db.execute('SELECT sha,receipt FROM rules WHERE slug=?',(slug,)).fetchone()
        if row:
            raw=read_input(db,row[0],p['max_http_response_bytes']);total+=len(raw)
            require(total<=p['max_input_bytes'],'metar_cached_rules_total_limit')
            result[slug]=dict(body_utf8=raw.decode(),receipt=json.loads(row[1]))
    return result


def import_rules(source_path,db,slugs,at,p,model_policy):
    if not source_path.is_file():return dict(status='SOURCE_CACHE_ABSENT',imported=0)
    count=total=0
    with sqlite3.connect(source_path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.25) as source:
        source.execute('BEGIN')
        for slug in slugs:
            row=source.execute('SELECT inputs.body,metadata.receipt,metadata.sha FROM metadata JOIN inputs ON inputs.sha=metadata.sha WHERE slug=?',(slug,)).fetchone()
            if not row:continue
            raw=expanded(row[0],p['max_http_response_bytes']);total+=len(raw)
            require(total<=p['max_input_bytes'],'metar_rule_import_total_limit')
            require(sha(raw)==row[2],'metar_source_rule_hash_changed')
            entry=dict(body_utf8=raw.decode(),receipt=json.loads(row[1]))
            if rule_fresh(slug,entry,at,p,model_policy):save_rule(db,slug,entry);count+=1
    return dict(status='EXISTING_INTRADAY_CACHE_READ_ONLY',imported=count,body_bytes=total)


def attempt(db,key,station,at,status,reason=None):
    db.execute('''INSERT INTO attempts VALUES(?,?,?,?,1,?,?) ON CONFLICT(id) DO UPDATE SET
        last_at=excluded.last_at,count=attempts.count+1,status=excluded.status,reason=excluded.reason''',
        (key,station,at,at,status,reason))


def cached_metar(db,pair,stations,at,p):
    row=db.execute('SELECT sha,receipt FROM metar WHERE query=?',(','.join(pair),)).fetchone()
    if not row:return None
    receipt=json.loads(row[1]);age=(utc(at)-utc(receipt['received_at_utc'])).total_seconds()
    if not 0<=age<=p['max_metar_cache_age_seconds']:return None
    raw=read_input(db,row[0],p['max_metar_response_bytes'])
    return decode(raw,receipt,stations,at,list(pair),26)


def cache_metar(db,raw,receipt,pair,stations,at):
    product=decode(raw,receipt,stations,at,list(pair),26)
    digest=save(db,raw,'public_metar');key=','.join(pair)
    row=db.execute('SELECT receipt FROM metar WHERE query=?',(key,)).fetchone()
    if not row or utc(json.loads(row[0])['received_at_utc'])<utc(receipt['received_at_utc']):
        db.execute('INSERT INTO metar VALUES(?,?,?) ON CONFLICT(query) DO UPDATE SET sha=excluded.sha,receipt=excluded.receipt',
            (key,digest,encoded(receipt).decode()))
    return product


def load_weather(root,input_dir,p,model_policy,as_of):
    raw={k:bounded(input_dir/(k+'.json') if input_dir else root/path,p['max_input_bytes']) for k,path in INPUTS.items()}
    at=as_of or now();prepared=prepare(raw['native'],raw['passport'],raw['pair'],raw['plan'],model_policy,at)
    return raw,prepared,at


def run(root,output,input_dir=None,as_of=None):
    started=time.monotonic();root=root.resolve();output=output.resolve()
    require((input_dir is None)==(as_of is None),'metar_offline_input_and_clock_required_together')
    output.mkdir(parents=True,exist_ok=True);mode='offline_replay' if input_dir else 'prospective_hourly_shadow'
    with (output/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        policy_raw=bounded(root/'config/free_metar_collection_v1.json',100000);p=json.loads(policy_raw);collection_policy(p)
        model_policy_raw=bounded(root/'config/free_metar_intraday_v1.json',100000);mp=json.loads(model_policy_raw);policy_check(mp)
        code={name:sha((ROOT/name).read_bytes()) for name in CODE}
        model_identity=fingerprint(dict(code={name:code[name] for name in MODEL_CODE},policy_sha256=sha(model_policy_raw)))
        identity=fingerprint(dict(code=code,model_identity=model_identity,collection_policy_sha256=sha(policy_raw),mode=mode))
        weather_transport=market_transport=None
        with sqlite3.connect(output/'evidence.sqlite') as db:
            initialize(db,identity,model_identity,p,code,mode)
            report=dict(schema_version='free_metar_collection_report_v1',generated_at_utc=now(),identity=identity,model_identity=model_identity,
                evaluation_mode=mode,epoch_utc=db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0],
                code_identity=code,collection_policy_sha256=sha(policy_raw),model_policy_sha256=sha(model_policy_raw),
                new_cases=0,new_cases_without_full_day=0,shadow_only=True,decision_influence=False,actual_orders_sent=False,
                paid_api_used=False,economic_eligible=False,profit_verified=False)
            try:
                raw,prepared,at=load_weather(root,input_dir,p,mp,as_of)
                existing={r[0] for r in db.execute('SELECT id FROM cases')}
                require(len(existing)<p['max_stored_cases'],'metar_collection_case_limit')
                events=current_events(prepared['native'],at)
                pending=[e for e in events if phase_key(identity,e,at)[0] not in existing and e['station']!='HKO']
                last=dict(db.execute('SELECT id,last_at FROM attempts'))
                pending.sort(key=lambda e:(last.get(phase_key(identity,e,at)[0],''),e['station'],e['event_slug']))
                slugs=[e['event_slug'] for e in pending]
                report.update(current_day_events=len(events),pending_events=len(pending),excluded_observatory_events=sum(e['station']=='HKO' for e in events))
                if input_dir:
                    supplied=json.loads(bounded(input_dir/'rules.json',p['max_input_bytes']))
                    for slug in slugs:
                        if slug in supplied and rule_fresh(slug,supplied[slug],at,p,mp):save_rule(db,slug,supplied[slug])
                    report['rule_import']=dict(status='OFFLINE_RECORDED_RULES')
                elif slugs:
                    report['rule_import']=import_rules(root/'outputs/native_intraday_inputs_v1/evidence.sqlite',db,slugs,at,p,mp)
                rules=rules_for(db,slugs,p)
                needed=[s for s in slugs if not rule_fresh(s,rules.get(s,{}),at,p,mp)]
                if not input_dir and needed:
                    market_transport=PublicReads(p)
                    for (_,slug),response in market_transport.batch([('event',s) for s in needed[:p['max_http_requests']]]).items():
                        if response['status']=='OK':
                            entry=dict(body_utf8=response['raw'].decode(),receipt=response['receipt'])
                            if rule_fresh(slug,entry,now(),p,mp):save_rule(db,slug,entry)
                rules=rules_for(db,slugs,p)
                airport_ids=sorted(k for k in prepared['stations'] if k!='HKO')
                pairs=[tuple(airport_ids[i:i+2]) for i in range(0,len(airport_ids),2)]
                wanted={e['station'] for e in pending if rule_fresh(e['event_slug'],rules.get(e['event_slug'],{}),as_of or now(),p,mp)}
                pairs=[pair for pair in pairs if wanted.intersection(pair)]
                errors=Counter()
                if input_dir:
                    entries=json.loads(bounded(input_dir/'metar_entries.json',1000000));require(len(entries)<=32,'metar_offline_entry_limit')
                    seen=set()
                    for entry in entries:
                        pair=tuple(sorted(entry['station_ids']));require(not seen.intersection(pair),'metar_offline_duplicate_stations');seen.update(pair)
                        require(entry['file'].startswith('metar_') and Path(entry['file']).name==entry['file'],'metar_offline_input_path')
                        require(entry['hours']==26,'metar_offline_query_window')
                        if pair in pairs:
                            body=bounded(input_dir/entry['file'],p['max_metar_response_bytes'])
                            cache_metar(db,body,entry['receipt'],pair,prepared['stations'],at)
                else:
                    missing=[pair for pair in pairs if cached_metar(db,pair,prepared['stations'],now(),p) is None]
                    if missing:
                        weather_transport=MetarReads(p)
                        for pair,response in weather_transport.batch(missing).items():
                            if response['status']=='OK':
                                try:cache_metar(db,response['raw'],response['receipt'],pair,prepared['stations'],now())
                                except (ValueError,KeyError,TypeError) as exc:errors['metar_decode:'+str(exc)]+=1
                            else:errors['metar_fetch:'+response.get('error','unknown')]+=1
                # Keep received public inputs even if a later native generation
                # is temporarily unavailable; never turn their receipt into an
                # earlier forecast. Prediction inputs are read again below.
                db.commit()
                del prepared,raw
                raw,prepared,at=load_weather(root,input_dir,p,mp,as_of)
                events=current_events(prepared['native'],at);rules=rules_for(db,[e['event_slug'] for e in events],p)
                products={}
                for pair in pairs:
                    product=cached_metar(db,pair,prepared['stations'],at,p)
                    if product:
                        for station in pair:products[station]=product
                input_ids=None;source_counts=Counter();variant_counts=Counter()
                for event in events:
                    require(time.monotonic()-started<p['max_wall_seconds'],'metar_collection_wall_limit')
                    key,hour=phase_key(identity,event,at)
                    if key in existing:continue
                    if report['new_cases']>=p['max_cases_per_run'] or len(existing)>=p['max_stored_cases']:break
                    try:
                        require(event['station']!='HKO','hko_requires_own_observatory')
                        entry=rules.get(event['event_slug'])
                        require(entry and rule_fresh(event['event_slug'],entry,at,p,mp),'primary_rule_pending_or_stale')
                        require(event['station'] in products,'metar_product_pending_or_stale')
                        product=products[event['station']]
                        prediction=predict(prepared,event,product,entry,mp,at)
                        prediction.update(model_identity=model_identity,policy_sha256=sha(model_policy_raw))
                        prediction['id']=fingerprint([model_identity,prediction['station'],prediction['local_date'],prediction['event_slug'],at,
                            prediction['capture_generation_id'],prediction['observation']['source_response_sha256'],prediction['primary_rule_receipt']['sha256']])
                        if input_ids is None:
                            input_ids={name:save(db,body,name) for name,body in raw.items()}
                            input_ids['model_policy']=save(db,model_policy_raw,'model_policy')
                            input_ids['collection_policy']=save(db,policy_raw,'collection_policy')
                            code_ids={name:save(db,(ROOT/name).read_bytes(),'frozen_code:'+name) for name in CODE}
                            require(code_ids==code,'metar_collection_code_changed_during_run')
                        row=dict(schema_version='free_metar_hourly_case_v1',id=key,identity=identity,model_identity=model_identity,
                            evaluation_mode=mode,station=event['station'],local_date=event['local_date'],local_hour=hour,cutoff_utc=at,
                            prediction=prediction,input_ids=dict(input_ids,rule=entry['receipt']['sha256'],metar=product['receipt']['sha256']),
                            metar_entry=dict(station_ids=product['query_station_ids'],hours=product['query_hours'],receipt=product['receipt']),code_ids=code_ids)
                        body=encoded(row);require(len(body)<=p['max_case_bytes'],'metar_collection_case_size')
                        db.execute('INSERT INTO cases VALUES(?,?,?,?,?,?)',(key,event['station'],event['local_date'],hour,at,gzip.compress(body,mtime=0)))
                        attempt(db,key,event['station'],at,'CAPTURED');existing.add(key);report['new_cases']+=1
                        report['new_cases_without_full_day']+=int(event['status']!='forecast_probability_available')
                        source_counts[prediction['source_role']['primary_source_family']]+=1;variant_counts.update(prediction['distributions'].keys())
                    except (ValueError,KeyError,TypeError) as exc:
                        attempt(db,key,event['station'],at,'UNAVAILABLE',str(exc));errors[str(exc)]+=1
                db.commit()
                report.update(status='OK',cutoff_utc=at,capture_generation_id=prepared['native']['capture_generation_id'],
                    forecast_cycle_utc=prepared['envelope']['cycle_utc'],rejections=dict(errors),new_case_source_counts=dict(source_counts),
                    new_case_variant_counts=dict(variant_counts))
            except (OSError,ValueError,KeyError,TypeError,sqlite3.DatabaseError) as exc:
                db.rollback();report.update(status='COLLECTION_UNAVAILABLE',error=type(exc).__name__+': '+str(exc),new_cases=0,new_cases_without_full_day=0)
            report.update(stored_cases=db.execute('SELECT COUNT(*) FROM cases').fetchone()[0],
                attempt_status_counts=dict(db.execute('SELECT status,COUNT(*) FROM attempts GROUP BY status')),
                input_objects=db.execute('SELECT COUNT(*) FROM inputs').fetchone()[0],database_bytes=(output/'evidence.sqlite').stat().st_size,
                wall_seconds=time.monotonic()-started,completed_at_utc=now(),
                metar_http_requests=weather_transport.requests if weather_transport else 0,
                metar_http_body_charged_bytes=weather_transport.bytes if weather_transport else 0,
                metar_http_body_observed_bytes=weather_transport.observed_bytes if weather_transport else 0,
                metar_http_body_reserved_bytes=weather_transport.reserved_bytes if weather_transport else 0,
                gamma_http_requests=market_transport.requests if market_transport else 0,
                gamma_http_body_charged_bytes=market_transport.bytes if market_transport else 0,
                limitations=['uncalibrated_hourly_candidate','one_first_prediction_per_event_local_hour',
                    'METAR_not_exact_settlement_maximum','raw_inputs_saved_with_actual_receipts',
                    'database_cap_stops_without_deleting_history','outcome_and_execution_join_not_yet_connected'])
            temporary=output/'latest.json.incoming';temporary.write_bytes(encoded(report)+b'\n');temporary.replace(output/'latest.json')
            return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,default=ROOT);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--input-dir',type=Path);parser.add_argument('--as-of');args=parser.parse_args()
    result=run(args.root,args.output,args.input_dir,args.as_of);print(json.dumps(result,indent=2))
    raise SystemExit(0 if result['status']=='OK' else 1)
