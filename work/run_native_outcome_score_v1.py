#!/usr/bin/env python3
"""Independent, append-only outcome evidence for frozen native predictions.

The native database is opened read-only. Case bodies are copied exactly; only
the small archived plan/policy are copied from model inputs. Replaying scores
needs these frozen probabilities, not a second copy of every forecast grid.
"""
import argparse
from collections import Counter
from datetime import datetime, timedelta, time as daytime, timezone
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
from core.active_station_scope_v1 import PAUSED_STATIONS
from core.bounded_public_market_reads_v1 import PublicReads
from core.native_outcome_score_v1 import cache_hints,fingerprint,policy_check,require,resolved_event,scores,utc

CODE=('core/native_outcome_score_v1.py','core/free_market_model_v2.py','core/active_station_scope_v1.py',
      'core/bounded_public_market_reads_v1.py','work/run_native_outcome_score_v1.py')
SOURCE='outputs/free_market_model_v2_pair_v1/evidence.sqlite'
CACHE='outputs/pair_market_settlement_cache.json'


def now():return datetime.now(timezone.utc).isoformat()
def encoded(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(raw):return hashlib.sha256(raw).hexdigest()


def bounded(path,limit):
    require(path.stat().st_size<=limit,'input_size_limit:'+path.name)
    with path.open('rb') as handle:raw=handle.read(limit+1)
    require(len(raw)<=limit,'input_size_limit:'+path.name);return raw


def expand(blob,limit):
    require(len(blob)<=limit,'compressed_input_size_limit')
    with gzip.GzipFile(fileobj=io.BytesIO(blob)) as handle:raw=handle.read(limit+1)
    require(len(raw)<=limit,'expanded_input_size_limit');return raw


def initialize(db,identity,p,mode,code):
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if tables:
        require('meta' in tables,'non_score_database_refused')
        old=db.execute("SELECT value FROM meta WHERE key='identity'").fetchone()
        require(old is not None and old[0]==identity,'score_changed_use_new_journal')
    db.executescript('''
      CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY,slug TEXT NOT NULL,day TEXT NOT NULL,
        decision TEXT NOT NULL,token TEXT NOT NULL,input_ids TEXT NOT NULL,body BLOB NOT NULL,
        source_signature TEXT NOT NULL,copied_at TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS inputs(sha TEXT PRIMARY KEY,body BLOB NOT NULL);
      CREATE TABLE IF NOT EXISTS case_conflicts(id TEXT NOT NULL,signature TEXT NOT NULL,seen TEXT NOT NULL,
        PRIMARY KEY(id,signature));
      CREATE TABLE IF NOT EXISTS fetches(id TEXT PRIMARY KEY,slug TEXT NOT NULL,at TEXT NOT NULL,
        status TEXT NOT NULL,reason TEXT,sha TEXT,receipt TEXT NOT NULL);
      CREATE INDEX IF NOT EXISTS fetches_by_slug ON fetches(slug,at);
      CREATE TABLE IF NOT EXISTS finals(slug TEXT PRIMARY KEY,signature TEXT NOT NULL,body TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS quarantines(slug TEXT NOT NULL,evidence_id TEXT NOT NULL,reason TEXT NOT NULL,
        PRIMARY KEY(slug,evidence_id));
    ''')
    if not tables:
        db.executemany('INSERT INTO meta VALUES(?,?)',dict(identity=identity,epoch=now(),policy=encoded(p).decode(),
            evaluation_mode=mode,code=encoded(code).decode()).items())
    cap=p['max_database_mib']*1024*1024//db.execute('PRAGMA page_size').fetchone()[0]
    require(db.execute('PRAGMA page_count').fetchone()[0]<cap,'score_database_limit')
    db.execute('PRAGMA max_page_count='+str(cap));db.commit()


def save_input(db,raw):
    digest=sha(raw);db.execute('INSERT OR IGNORE INTO inputs VALUES(?,?)',(digest,gzip.compress(raw,mtime=0)));return digest


def import_cases(path,db,p,at,deadline):
    require(path.stat().st_size<=p['max_source_database_bytes'],'source_database_size_limit')
    copied=conflicts=0;plans={};policies={}
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=5) as source:
        source.execute('PRAGMA query_only=ON');source.execute('BEGIN')
        meta=dict(source.execute('SELECT key,value FROM meta'))
        require(meta.get('identity')==p['source_model_identity'],'source_model_identity_changed')
        require(utc(meta['epoch'])<=utc(at),'source_epoch_future')
        count=source.execute('SELECT COUNT(*) FROM cases').fetchone()[0]
        require(count<=p['max_source_cases'],'source_case_count_limit')
        known=dict(db.execute('SELECT id,source_signature FROM cases'))
        for key,day,decision,token,ids_text,blob in source.execute('SELECT id,day,decision_at,token,input_ids,body FROM cases ORDER BY id'):
            require(time.monotonic()<deadline,'score_wall_limit')
            require(len(blob)<=p['max_case_bytes'] and len(ids_text)<=4000,'source_case_size_limit')
            signature=fingerprint([key,day,decision,token,ids_text,sha(blob)])
            if key in known:
                if known[key]!=signature:
                    cur=db.execute('INSERT OR IGNORE INTO case_conflicts VALUES(?,?,?)',(key,signature,at));conflicts+=cur.rowcount
                continue
            row=json.loads(expand(blob,p['max_case_bytes']));ids=json.loads(ids_text)
            require(day==row['local_date'] and decision==row['decision_at_utc'] and token==row['token_id'],'source_case_columns_mismatch')
            require(utc(meta['epoch'])<=utc(decision)<=utc(at),'source_case_time_invalid')
            require(set(ids)=={'aligned','direct','forecast_pair','passport','plan','policy'},'source_input_roles_changed')
            require(all(isinstance(v,str) and len(v)==64 and all(c in '0123456789abcdef' for c in v) for v in ids.values()),'source_input_digest_invalid')
            require(row['station'] not in PAUSED_STATIONS and row.get('decision_influence') is False,'source_case_outside_shadow_scope')
            for role,cache in [('plan',plans),('policy',policies)]:
                digest=ids[role]
                if digest not in cache:
                    found=source.execute('SELECT body FROM inputs WHERE sha=?',(digest,)).fetchone();require(found is not None,'source_archived_'+role+'_missing')
                    raw=expand(found[0],1000000);require(sha(raw)==digest,'source_archived_'+role+'_hash_changed')
                    cache[digest]=json.loads(raw);save_input(db,raw)
            plan=plans[ids['plan']];policy=policies[ids['policy']]
            require(policy.get('shadow_only') is True and policy.get('decision_influence') is False,'source_policy_not_shadow')
            require(key==fingerprint([fingerprint(policy),row['station'],day,token,row['phase']]),'source_case_id_mismatch')
            stations={s['icao']:s for s in plan['stations']};zone=ZoneInfo(stations[row['station']]['tz'])
            local=utc(decision).astimezone(zone);lead=(datetime.fromisoformat(day).date()-local.date()).days
            phase='day_ahead_'+str(lead) if lead else f'same_day_{local.hour//6*6:02d}'
            require(0<=lead<=2 and row['phase']==phase,'source_case_phase_mismatch')
            require(len(known)<p['max_stored_cases'],'stored_case_count_limit')
            db.execute('INSERT INTO cases VALUES(?,?,?,?,?,?,?,?,?)',(key,row['event_slug'],day,decision,token,ids_text,blob,signature,at))
            known[key]=signature;copied+=1
    return dict(source_model_identity=meta['identity'],source_epoch_utc=meta['epoch'],source_cases=count,
        new_copied_cases=copied,new_case_conflicts=conflicts,source_read_only=True)


def load_cases(db,p):
    require(db.execute('SELECT COUNT(*) FROM cases').fetchone()[0]<=p['max_stored_cases'],'stored_case_count_limit')
    cases=[];events={};plans={}
    for key,day,decision,token,ids_text,blob,signature in db.execute('SELECT id,day,decision,token,input_ids,body,source_signature FROM cases WHERE id NOT IN (SELECT id FROM case_conflicts) ORDER BY id'):
        require(signature==fingerprint([key,day,decision,token,ids_text,sha(blob)]),'stored_case_signature_mismatch')
        row=json.loads(expand(blob,p['max_case_bytes']));ids=json.loads(ids_text);digest=ids['plan']
        if digest not in plans:
            raw=expand(db.execute('SELECT body FROM inputs WHERE sha=?',(digest,)).fetchone()[0],1000000)
            require(sha(raw)==digest,'stored_plan_hash_changed');plans[digest]={s['icao']:s for s in json.loads(raw)['stations']}
        zone=plans[digest][row['station']]['tz'];end=datetime.combine(datetime.fromisoformat(row['local_date']).date()+timedelta(days=1),daytime.min,ZoneInfo(zone)).astimezone(timezone.utc)
        event=dict(station=row['station'],day=row['local_date'],zone=zone,end_utc=end.isoformat())
        require(row['event_slug'] not in events or events[row['event_slug']]==event,'source_event_identity_conflict')
        events[row['event_slug']]=event
        if row['side']=='NO':
            cases.append(dict(id=key,case=dict(side='NO',event_slug=row['event_slug'])));continue
        # Preserve exact original bytes in SQLite, but do not keep large depth
        # ladders and execution scenarios in scoring memory.
        slim={k:row[k] for k in ['station','local_date','event_slug','phase','decision_at_utc','capture_generation_id',
            'contract_context_sha256','token_id','condition_id','side','interval_c','probabilities',
            'baseline_probability','market_mid','decision_influence']}
        slim['quote']={'market_slug':row['quote']['market_slug']};cases.append(dict(id=key,case=slim))
    return cases,events


def due_events(db,events,hints,p,at):
    last=dict(db.execute('SELECT slug,MAX(at) FROM fetches GROUP BY slug'))
    finals={slug:json.loads(body)['label_known_by_utc'] for slug,body in db.execute('SELECT slug,body FROM finals')}
    quarantined={r[0] for r in db.execute('SELECT DISTINCT slug FROM quarantines')}
    mature=[s for s,e in events.items() if utc(e['end_utc'])<=utc(at) and s not in quarantined]
    archived={s for s in finals if (utc(at)-utc(finals[s])).total_seconds()>p['final_recheck_window_seconds']}
    due=[s for s in mature if s not in archived and (s not in last or (utc(at)-utc(last[s])).total_seconds()>=
        (p['final_recheck_seconds'] if s in finals else p['pending_recheck_seconds']))]
    # Oldest attempt first prevents a permanently pending event starving peers.
    due.sort(key=lambda s:(last.get(s,''),s in finals,s not in hints,events[s]['day'],s))
    return due[:p['max_http_requests']],dict(mature_events=len(mature),due_events=len(due),archived_final_events_not_repolled=len(archived),
        queued_due_events=max(0,len(due)-p['max_http_requests']),not_yet_local_day_end=len(events)-len(mature)-len(set(events)&quarantined))


def record_response(db,slug,response,event,at,p):
    receipt=response.get('receipt',{});digest=None;reason=None;final=None
    old=db.execute('SELECT signature FROM finals WHERE slug=?',(slug,)).fetchone()
    if response['status']=='OK':
        raw=response['raw'];require(len(raw)<=p['max_http_response_bytes'],'score_response_size_limit')
        digest=save_input(db,raw)
        try:final=resolved_event(raw,receipt,slug,at,event['day']);status='FINAL_REPORTED'
        except (ValueError,KeyError,TypeError) as exc:status='NOT_ACCEPTED';reason=str(exc)
    else:status='FETCH_ERROR';reason=response.get('error','public_fetch_failed')
    fetch_id=fingerprint([slug,at,digest,receipt,status,reason])
    db.execute('INSERT OR IGNORE INTO fetches VALUES(?,?,?,?,?,?,?)',
        (fetch_id,slug,at,status,reason,digest,encoded(receipt).decode()))
    if final:
        if old and old[0]!=final['outcome_signature']:
            db.execute('INSERT OR IGNORE INTO quarantines VALUES(?,?,?)',(slug,fetch_id,'conflicting_final_outcome_signature'))
        elif not old:db.execute('INSERT INTO finals VALUES(?,?,?)',(slug,final['outcome_signature'],encoded(final).decode()))
    elif old and response['status']=='OK':
        # A transport failure cannot revise an outcome. A correctly identified
        # market response that no longer validates does revoke score eligibility.
        try:
            body=json.loads(response['raw'])
            bound=isinstance(body,dict) and body.get('slug')==slug and body.get('eventDate')==event['day']
            bound=bound and digest==receipt.get('sha256') and receipt.get('http_status')==200
            bound=bound and receipt.get('url')=='https://gamma-api.polymarket.com/events/slug/'+slug
            bound=bound and utc(receipt['request_started_at_utc'])<=utc(receipt['received_at_utc'])<=utc(at)
        except (ValueError,KeyError,TypeError):bound=False
        if bound:db.execute('INSERT OR IGNORE INTO quarantines VALUES(?,?,?)',(slug,fetch_id,'previous_final_failed_revalidation:'+str(reason)))
    return status


def load_finals(db,p,at):
    result={}
    for slug,signature,body in db.execute('SELECT slug,signature,body FROM finals WHERE slug NOT IN (SELECT slug FROM quarantines)'):
        stored=json.loads(body);raw=expand(db.execute('SELECT body FROM inputs WHERE sha=?',(stored['raw_gamma_sha256'],)).fetchone()[0],p['max_http_response_bytes'])
        replay=resolved_event(raw,stored['receipt'],slug,at,stored['local_date'])
        require(signature==replay['outcome_signature'] and stored==replay,'stored_final_replay_mismatch');result[slug]=replay
    return result


def run(root,output,input_dir=None,as_of=None):
    require((input_dir is None)==(as_of is None),'offline_directory_and_asof_required_together')
    root=root.resolve();output=output.resolve();output.mkdir(parents=True,exist_ok=True)
    started=time.monotonic();mode='offline_replay' if input_dir else 'prospective_score_collection'
    with (output/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        policy_raw=bounded(root/'config/native_outcome_score_v1.json',100000);p=json.loads(policy_raw);policy_check(p)
        code={name:sha((ROOT/name).read_bytes()) for name in CODE};identity=fingerprint(dict(code=code,policy_sha256=sha(policy_raw),mode=mode))
        transport=None if input_dir else PublicReads(p);cutoff=as_of or now();deadline=started+p['max_wall_seconds']
        with sqlite3.connect(output/'evidence.sqlite') as db:
            initialize(db,identity,p,mode,code)
            report=dict(schema_version='native_outcome_score_report_v1',identity=identity,evaluation_mode=mode,
                code_identity=code,policy_sha256=sha(policy_raw),epoch_utc=db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0],
                shadow_only=True,decision_influence=False,actual_orders_sent=False,promotion_allowed=False,economic_eligible=False)
            try:
                source=input_dir/'native_evidence.sqlite' if input_dir else root/SOURCE
                report['source']=import_cases(source,db,p,cutoff,deadline)
                cases,events=load_cases(db,p);report['event_count']=len(events)
                try:
                    cache_raw=bounded(input_dir/'settlements.json' if input_dir else root/CACHE,p['max_cache_bytes'])
                    hints,counts=cache_hints(json.loads(cache_raw),cutoff)
                    report['cache']=dict(sha256=sha(cache_raw),bytes=len(cache_raw),counts=counts,final_label_authority=False)
                except (OSError,ValueError,TypeError) as exc:hints={};report['cache']=dict(error=str(exc),final_label_authority=False)
                due,report['fetch_queue']=due_events(db,events,hints,p,cutoff);responses={}
                if input_dir:
                    supplied_path=input_dir/'responses.json'
                    supplied=json.loads(bounded(supplied_path,p['max_http_total_bytes'])) if supplied_path.exists() else {}
                    for slug in due:
                        if slug in supplied:
                            entry=supplied[slug];responses[('event',slug)]=dict(status='OK',raw=entry['body_utf8'].encode(),receipt=entry['receipt'])
                else:responses=transport.batch([('event',slug) for slug in due])
                cutoff=as_of or now();statuses=Counter()
                for (_,slug),response in responses.items():
                    require(time.monotonic()<deadline,'score_wall_limit')
                    statuses[record_response(db,slug,response,events[slug],cutoff,p)]+=1
                finals=load_finals(db,p,cutoff)
                require(time.monotonic()<deadline,'score_wall_limit')
                report['scoreboard']=scores(cases,finals,cutoff,p)
                report.update(status='OK',fetch_status_counts=dict(statuses),accepted_final_events=len(finals))
                db.commit()
            except (OSError,ValueError,KeyError,TypeError,sqlite3.DatabaseError) as exc:
                db.rollback();report.pop('scoreboard',None);report.pop('source',None)
                report.update(status='SCORE_UNAVAILABLE',error=type(exc).__name__+': '+str(exc))
            report.update(generated_at_utc=cutoff,stored_cases=db.execute('SELECT COUNT(*) FROM cases').fetchone()[0],
                quarantined_cases=db.execute('SELECT COUNT(DISTINCT id) FROM case_conflicts').fetchone()[0],
                quarantined_events=db.execute('SELECT COUNT(DISTINCT slug) FROM quarantines').fetchone()[0],
                database_bytes=(output/'evidence.sqlite').stat().st_size,wall_seconds=time.monotonic()-started,
                http_requests=transport.requests if transport else 0,http_body_budget_charged_bytes=transport.bytes if transport else 0,
                http_body_observed_bytes=transport.observed_bytes if transport else 0,
                limitations=['original_predictions_and_source_database_unchanged','raw_model_inputs_remain_in_source_journal',
                    'Gamma_reported_payouts_not_onchain_verified','no_outcomes_from_normalized_cache_alone',
                    'no_retrospective_predictions_created_for_historical_outcomes','no_profit_or_source_retirement_claim',
                    'finals_rechecked_daily_for_72h_then_archived_no_indefinite_revision_monitor',
                    'bounded_journal_stops_at_limit_without_history_deletion'])
            temp=output/'latest.json.incoming';temp.write_bytes(encoded(report)+b'\n');temp.replace(output/'latest.json')
            return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,default=ROOT);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--input-dir',type=Path);parser.add_argument('--as-of');args=parser.parse_args()
    result=run(args.root,args.output,args.input_dir,args.as_of);print(json.dumps(result,indent=2));sys.exit(0 if result['status']=='OK' else 1)
