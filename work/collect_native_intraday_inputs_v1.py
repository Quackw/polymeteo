#!/usr/bin/env python3
"""Bounded first-case journal for native intraday training inputs.

Public metadata GET only; no probabilities, outcomes, orders or account state.
"""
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

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.bounded_public_market_reads_v1 import PublicReads
from core.causal_weather_cases_v1 import fingerprint,stamp
from core.native_intraday_inputs_v1 import case_id,current_events,make_case,policy_check,prepare,require

CODE=('core/native_intraday_inputs_v1.py','core/causal_weather_cases_v1.py','core/free_market_model_v2.py',
    'core/free_forecast_pair_v1.py','core/free_paper_strategies_v2.py','core/active_station_scope_v1.py',
    'core/bounded_public_market_reads_v1.py','work/collect_native_intraday_inputs_v1.py')
INPUTS={'native':'outputs/free_market_model_v2_pair_v1/latest.json','passport':'outputs/atomic_probability_passport/latest.json',
    'pair':'outputs/free_forecast_pair_v1/latest.json','plan':'config/free_forecast_plan_v1.json'}


def now():return datetime.now(timezone.utc).isoformat()
def encoded(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(raw):return hashlib.sha256(raw).hexdigest()


def bounded(path,limit):
    require(path.stat().st_size<=limit,'collection_input_size:'+path.name)
    with path.open('rb') as handle:raw=handle.read(limit+1)
    require(len(raw)<=limit,'collection_input_size:'+path.name);return raw


def decompress(blob,limit):
    with gzip.GzipFile(fileobj=io.BytesIO(blob)) as handle:raw=handle.read(limit+1)
    require(len(raw)<=limit,'collection_expanded_input_size');return raw


def initialize(db,identity,p,code,mode):
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if tables:
        require('meta' in tables,'noncollector_database_refused')
        existing=db.execute("SELECT value FROM meta WHERE key='identity'").fetchone()
        require(existing is not None and existing[0]==identity,'collector_changed_use_new_journal')
    db.executescript('''
      CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS inputs(sha TEXT PRIMARY KEY,body BLOB NOT NULL,receipt TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY,station TEXT NOT NULL,day TEXT NOT NULL,phase INTEGER NOT NULL,cutoff TEXT NOT NULL,body BLOB NOT NULL);
      CREATE TABLE IF NOT EXISTS metadata(slug TEXT PRIMARY KEY,sha TEXT NOT NULL,receipt TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS attempts(id TEXT PRIMARY KEY,slug TEXT NOT NULL,first_at TEXT NOT NULL,last_at TEXT NOT NULL,count INTEGER NOT NULL,status TEXT NOT NULL,reason TEXT);
    ''')
    existing=db.execute("SELECT value FROM meta WHERE key='identity'").fetchone()
    if existing:require(existing[0]==identity,'collector_changed_use_new_journal')
    else:
        values=dict(identity=identity,epoch=now(),policy=encoded(p).decode(),code=encoded(code).decode(),evaluation_mode=mode)
        db.executemany('INSERT INTO meta VALUES(?,?)',values.items())
    size=db.execute('PRAGMA page_size').fetchone()[0]
    cap=p['max_database_mib']*1024*1024//size
    require(db.execute('PRAGMA page_count').fetchone()[0]<cap,'collection_database_limit')
    db.execute('PRAGMA max_page_count='+str(cap));db.commit()


def save_input(db,raw,receipt):
    digest=sha(raw);db.execute('INSERT OR IGNORE INTO inputs VALUES(?,?,?)',(digest,gzip.compress(raw,mtime=0),encoded(receipt).decode()));return digest


def fresh_rule(entry,at,p):
    try:
        receipt=entry['receipt'];raw=entry['body_utf8'].encode()
        return (len(raw)<=p['max_http_response_bytes'] and sha(raw)==receipt['sha256']
            and stamp(receipt['request_started_at_utc'])<=stamp(receipt['received_at_utc'])<=stamp(at)
            and (stamp(at)-stamp(receipt['received_at_utc'])).total_seconds()<=p['max_rule_age_seconds'])
    except (KeyError,TypeError,ValueError):return False


def cache_rule(db,slug,entry):
    receipt=entry['receipt'];existing=db.execute('SELECT receipt FROM metadata WHERE slug=?',(slug,)).fetchone()
    if existing and stamp(json.loads(existing[0])['received_at_utc'])>=stamp(receipt['received_at_utc']):return
    digest=save_input(db,entry['body_utf8'].encode(),receipt)
    db.execute('INSERT INTO metadata VALUES(?,?,?) ON CONFLICT(slug) DO UPDATE SET sha=excluded.sha,receipt=excluded.receipt',
        (slug,digest,encoded(receipt).decode()))


def cached_rules(db,slugs,p):
    result={};total=0
    for slug in slugs:
        row=db.execute('SELECT inputs.body,metadata.receipt FROM metadata JOIN inputs ON inputs.sha=metadata.sha WHERE slug=?',(slug,)).fetchone()
        if not row:continue
        raw=decompress(row[0],p['max_http_response_bytes']);total+=len(raw)
        if total>p['max_http_total_bytes']:break
        result[slug]=dict(body_utf8=raw.decode(),receipt=json.loads(row[1]))
    return result


def import_paper_rules(path,db,slugs,at,p):
    if not path.exists():return dict(status='PAPER_CACHE_ABSENT',imported=0)
    wanted=set(slugs);seen=set();total=count=0
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as source:
        source.execute('BEGIN')
        for blob, in source.execute('SELECT body FROM cases ORDER BY rowid DESC LIMIT 512'):
            case=json.loads(decompress(blob,p['max_input_bytes']));slug=case['event_slug']
            if slug not in wanted or slug in seen:continue
            receipt=case.get('gamma_receipt');digest=case.get('gamma_event_sha256')
            if not receipt or not digest:continue
            row=source.execute('SELECT body FROM inputs WHERE sha=?',(digest,)).fetchone()
            if not row:continue
            raw=decompress(row[0],p['max_http_response_bytes']);total+=len(raw)
            if total>p['max_http_total_bytes']:break
            require(sha(raw)==digest,'paper_cached_rule_hash_changed')
            entry=dict(body_utf8=raw.decode(),receipt=receipt)
            if fresh_rule(entry,at,p):cache_rule(db,slug,entry);seen.add(slug);count+=1
    return dict(status='PAPER_CACHE_READ_ONLY',imported=count,read_body_bytes=total)


def attempt(db,key,slug,at,status,reason=None):
    db.execute('''INSERT INTO attempts VALUES(?,?,?,?,1,?,?) ON CONFLICT(id) DO UPDATE SET
        last_at=excluded.last_at,count=attempts.count+1,status=excluded.status,reason=excluded.reason''',
        (key,slug,at,at,status,reason))


def run(root,output,input_dir=None,as_of=None):
    started=time.monotonic();root=root.resolve();output=output.resolve();output.mkdir(parents=True,exist_ok=True)
    require((input_dir is None)==(as_of is None),'offline_directory_and_asof_required_together')
    mode='offline_replay' if input_dir else 'prospective_collection'
    with (output/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        policy_raw=bounded(root/'config/native_intraday_collection_v1.json',100000);p=json.loads(policy_raw);policy_check(p)
        extraction_raw=bounded(root/'config/causal_weather_dataset_v1.json',100000)
        code={name:sha((ROOT/name).read_bytes()) for name in CODE}
        identity=fingerprint(dict(code=code,policy_sha256=sha(policy_raw),extraction_sha256=sha(extraction_raw),mode=mode))
        transport=None if input_dir else PublicReads(p)
        with sqlite3.connect(output/'evidence.sqlite') as db:
            initialize(db,identity,p,code,mode)
            report=dict(schema_version='native_intraday_collection_report_v1',generated_at_utc=now(),identity=identity,
                evaluation_mode=mode,epoch_utc=db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0],
                code_identity=code,policy_sha256=sha(policy_raw),shadow_only=True,decision_influence=False,
                actual_orders_sent=False,economic_eligible=False,new_cases=0,new_cases_without_native_full_day=0)
            try:
                raw={name:bounded(input_dir/(name+'.json') if input_dir else root/path,p['max_input_bytes']) for name,path in INPUTS.items()}
                cutoff=as_of or now()
                prepared=prepare(raw['native'],raw['passport'],raw['pair'],raw['plan'],json.loads(extraction_raw),p,cutoff)
                report['capture_generation_id']=prepared['native']['capture_generation_id'];report['forecast_cycle_utc']=prepared['envelope']['cycle_utc']
                existing={r[0] for r in db.execute('SELECT id FROM cases')}
                terminal={r[0] for r in db.execute("SELECT id FROM attempts WHERE status='REJECTED_CASE'")}
                last_attempt={r[0]:r[1] for r in db.execute('SELECT id,last_at FROM attempts')}
                all_events=current_events(prepared['native'],cutoff)
                pending=[e for e in all_events if case_id(identity,e,cutoff,p) not in existing|terminal]
                pending.sort(key=lambda e:(last_attempt.get(case_id(identity,e,cutoff,p),''),e['station'],e['event_slug']))
                slugs=[e['event_slug'] for e in pending]
                report.update(current_day_events=len(all_events),pending_events=len(pending),already_captured_or_rejected=len(all_events)-len(pending))
                if input_dir:
                    supplied=json.loads(bounded(input_dir/'rules.json',p['max_input_bytes']))
                    for slug in slugs:
                        if slug in supplied and fresh_rule(supplied[slug],cutoff,p):cache_rule(db,slug,supplied[slug])
                    report['paper_cache']=dict(status='OFFLINE_RECORDED_RULES')
                else:report['paper_cache']=import_paper_rules(root/'outputs/free_paper_strategies_v2/evidence.sqlite',db,slugs,cutoff,p)
                rules=cached_rules(db,slugs,p)
                needed=[e for e in pending if not fresh_rule(rules.get(e['event_slug'],{}),cutoff,p)]
                fetched={}
                if transport:
                    fetched=transport.batch([('event',e['event_slug']) for e in needed[:p['max_new_metadata_events_per_run']]])
                    for (_,slug),response in fetched.items():
                        if response['status']=='OK':
                            entry=dict(body_utf8=response['raw'].decode(),receipt=response['receipt']);cache_rule(db,slug,entry)
                cutoff=as_of or now()
                # Revalidate age after metadata reads; later rules cannot be
                # attached to an earlier decision timestamp.
                prepared=prepare(raw['native'],raw['passport'],raw['pair'],raw['plan'],json.loads(extraction_raw),p,cutoff)
                rules=cached_rules(db,slugs,p);errors=Counter();input_ids=None
                for event in pending:
                    require(time.monotonic()-started<p['max_wall_seconds'],'collection_wall_limit')
                    key=case_id(identity,event,cutoff,p);slug=event['event_slug']
                    if key in existing|terminal:continue
                    entry=rules.get(slug)
                    if not entry or not fresh_rule(entry,cutoff,p):
                        failure=fetched.get(('event',slug),{}).get('error','primary_rule_pending')
                        attempt(db,key,slug,cutoff,'RETRY_METADATA',failure);errors['primary_rule_pending']+=1;continue
                    if report['new_cases']>=p['max_cases_per_run']:break
                    try:
                        case=make_case(prepared,event,entry,p,identity,cutoff)
                        if input_ids is None:
                            input_ids={name:save_input(db,body,dict(kind=name,read_before_utc=cutoff,evaluation_mode=mode)) for name,body in raw.items()}
                            input_ids['policy']=save_input(db,policy_raw,dict(kind='frozen_policy'))
                            input_ids['extraction']=save_input(db,extraction_raw,dict(kind='frozen_extraction'))
                        case.update(input_ids=dict(input_ids,rule=entry['receipt']['sha256']),evaluation_mode=mode)
                        body=encoded(case);require(len(body)<=p['max_case_bytes'],'collection_case_size_limit')
                        db.execute('INSERT INTO cases VALUES(?,?,?,?,?,?)',(key,event['station'],event['local_date'],case['phase'],cutoff,gzip.compress(body,mtime=0)))
                        attempt(db,key,slug,cutoff,'CAPTURED');existing.add(key);report['new_cases']+=1
                        report['new_cases_without_native_full_day']+=int(event['status']!='forecast_probability_available')
                    except (ValueError,KeyError,TypeError) as exc:
                        attempt(db,key,slug,cutoff,'REJECTED_CASE',str(exc));errors[str(exc)]+=1
                report.update(status='OK',feature_cutoff_utc=cutoff,rejections=dict(errors))
                db.commit()
            except (OSError,ValueError,KeyError,TypeError,sqlite3.DatabaseError) as exc:
                db.rollback();report.update(status='COLLECTION_UNAVAILABLE',error=type(exc).__name__+': '+str(exc),new_cases=0,new_cases_without_native_full_day=0)
            report.update(stored_cases=db.execute('SELECT COUNT(*) FROM cases').fetchone()[0],
                attempt_status_counts=dict(db.execute('SELECT status,COUNT(*) FROM attempts GROUP BY status')),
                input_objects=db.execute('SELECT COUNT(*) FROM inputs').fetchone()[0],
                database_bytes=(output/'evidence.sqlite').stat().st_size,
                wall_seconds=time.monotonic()-started,http_requests=transport.requests if transport else 0,
                http_body_budget_charged_bytes=transport.bytes if transport else 0,
                http_body_observed_bytes=transport.observed_bytes if transport else 0,
                http_body_reserved_bytes=transport.reserved_bytes if transport else 0,
                outcome_join_status='NOT_IMPLEMENTED_CASES_REMAIN_UNLABELLED',
                limitations=['input_collection_only_no_new_model_predictions','remaining_sampling_grid_not_continuous_maximum',
                    'metadata_and_observation_failures_remain_explicit','no_native_baseline_imputed_when_full_day_unavailable',
                    'bounded_database_stops_at_limit_no_automatic_history_deletion','no_outcome_or_profit_claim'])
            temporary=output/'latest.json.incoming';temporary.write_bytes(encoded(report)+b'\n');temporary.replace(output/'latest.json')
            return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,default=ROOT);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--input-dir',type=Path);parser.add_argument('--as-of');args=parser.parse_args()
    print(json.dumps(run(args.root,args.output,args.input_dir,args.as_of),indent=2))
