#!/usr/bin/env python3
"""Immutable hourly forecast copies, shared public outcomes, cached scores."""
import argparse
from collections import Counter
from datetime import datetime,timedelta,time as daytime,timezone
import fcntl
import json
from pathlib import Path
import sqlite3
import sys
import time
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.active_station_scope_v1 import PAUSED_STATIONS
from core.bounded_public_market_reads_v1 import PublicReads
from core.free_metar_outcome_score_v1 import case_losses,policy_check,scoreboard,validate_prediction
from core.native_outcome_score_v1 import cache_hints,fingerprint,require,utc
from work.run_native_outcome_score_v1 import (bounded,due_events,encoded,expand,initialize,load_finals,
    record_response,save_input,sha)

CODE=('core/free_metar_outcome_score_v1.py','core/native_outcome_score_v1.py','core/free_market_model_v2.py',
    'core/active_station_scope_v1.py','core/bounded_public_market_reads_v1.py',
    'work/run_native_outcome_score_v1.py','work/run_free_metar_outcome_score_v1.py')
SOURCE='outputs/free_metar_intraday_v1/evidence.sqlite'
SHARED='outputs/native_outcome_score_v1/evidence.sqlite'


def now():return datetime.now(timezone.utc).isoformat()


def initialize_hourly(db,identity,p,mode,code):
    initialize(db,identity,p,mode,code)
    db.executescript('''CREATE TABLE IF NOT EXISTS hourly_events(slug TEXT PRIMARY KEY,body TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS hourly_scores(id TEXT PRIMARY KEY,source_signature TEXT NOT NULL,
        outcome_signature TEXT NOT NULL,status TEXT NOT NULL,reason TEXT,body TEXT NOT NULL,body_sha TEXT NOT NULL);
      CREATE INDEX IF NOT EXISTS hourly_cases_by_slug ON cases(slug);
    ''');db.commit()


def signature(key,day,cutoff,ids_text,blob):return fingerprint([key,day,cutoff,ids_text,sha(blob)])


def small_source_input(source,db,digest,cache):
    if digest not in cache:
        value=source.execute('SELECT body FROM inputs WHERE sha=?',(digest,)).fetchone()
        require(value is not None,'hourly_source_small_input_missing')
        raw=expand(value[0],1000000);require(sha(raw)==digest,'hourly_source_small_input_changed')
        save_input(db,raw);cache[digest]=json.loads(raw)
    return cache[digest]


def import_cases(path,db,p,at,deadline):
    require(path.stat().st_size<=p['max_source_database_bytes'],'hourly_source_database_limit')
    known=dict(db.execute('SELECT id,source_signature FROM cases'));seen=set();small={};copied=conflicts=0
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.5) as source:
        source.execute('PRAGMA query_only=ON');source.execute('BEGIN');meta=dict(source.execute('SELECT key,value FROM meta'))
        require(meta['identity']==p['source_collection_identity'] and meta['model_identity']==p['source_model_identity'],'hourly_source_identity_changed')
        require(meta['evaluation_mode']=='prospective_hourly_shadow' and utc(meta['epoch'])<=utc(at),'hourly_source_not_prospective')
        count=source.execute('SELECT COUNT(*) FROM cases').fetchone()[0];require(count<=p['max_source_cases'],'hourly_source_case_limit')
        source_code=json.loads(meta['code'])
        for key,station,day,hour,cutoff,blob in source.execute('SELECT id,station,day,hour,cutoff,body FROM cases ORDER BY rowid'):
            require(time.monotonic()<deadline,'hourly_score_wall_limit');seen.add(key)
            require(len(blob)<=p['max_case_bytes'],'hourly_source_compressed_case_limit')
            # The compact source index is also part of the copied signature.
            index=encoded(dict(station=station,day=day,hour=hour,cutoff=cutoff)).decode()
            sig=signature(key,day,cutoff,index,blob)
            if key in known:
                if known[key]!=sig:
                    conflicts+=db.execute('INSERT OR IGNORE INTO case_conflicts VALUES(?,?,?)',(key,sig,at)).rowcount
                continue
            row=json.loads(expand(blob,p['max_case_bytes']));r=validate_prediction(row['prediction']);ids=row['input_ids']
            require(row['schema_version']=='free_metar_hourly_case_v1','hourly_source_case_schema')
            require((row['id'],row['station'],row['local_date'],row['local_hour'],row['cutoff_utc'])==(key,station,day,hour,cutoff),'hourly_source_index_mismatch')
            require(row['identity']==meta['identity'] and row['model_identity']==r['model_identity']==meta['model_identity']
                and row['evaluation_mode']==meta['evaluation_mode'],'hourly_case_identity_mismatch')
            require(row['code_ids']==source_code,'hourly_source_case_code_changed')
            require(station not in PAUSED_STATIONS and station!='HKO','hourly_source_outside_scope')
            require(utc(meta['epoch'])<=utc(cutoff)<=utc(at),'hourly_source_case_clock')
            require((r['station'],r['local_date'],r['decision_at_utc'])==(station,day,cutoff),'hourly_prediction_index_mismatch')
            require(set(ids)=={'native','passport','pair','plan','model_policy','collection_policy','rule','metar'},'hourly_source_input_roles_changed')
            require(all(isinstance(v,str) and len(v)==64 and all(c in '0123456789abcdef' for c in v) for v in ids.values()),'hourly_source_input_digest_invalid')
            plan=small_source_input(source,db,ids['plan'],small)
            mp=small_source_input(source,db,ids['model_policy'],small)
            cp=small_source_input(source,db,ids['collection_policy'],small)
            require(fingerprint(dict(code=source_code,model_identity=meta['model_identity'],collection_policy_sha256=ids['collection_policy'],mode=meta['evaluation_mode']))==meta['identity'],'hourly_source_metadata_identity')
            require(r['policy_sha256']==ids['model_policy'] and mp['shadow_only'] is True and cp['shadow_only'] is True
                and mp['decision_influence'] is False and cp['decision_influence'] is False,'hourly_source_policy_mismatch')
            zone={s['icao']:s['tz'] for s in plan['stations']}[station];local=utc(cutoff).astimezone(ZoneInfo(zone))
            require(zone==r['timezone'] and local.date().isoformat()==day and local.hour==hour,'hourly_source_phase_mismatch')
            require(key==fingerprint([meta['identity'],station,day,r['event_slug'],hour]),'hourly_source_case_key_mismatch')
            require(ids['rule']==r['primary_rule_receipt']['sha256'] and ids['metar']==r['observation']['source_response_sha256'],'hourly_source_receipt_reference_mismatch')
            require(r['id']==fingerprint([meta['model_identity'],station,day,r['event_slug'],cutoff,r['capture_generation_id'],ids['metar'],ids['rule']]),'hourly_source_prediction_key_mismatch')
            end=datetime.combine(local.date()+timedelta(days=1),daytime.min,ZoneInfo(zone)).astimezone(timezone.utc)
            event=dict(station=station,day=day,zone=zone,end_utc=end.isoformat())
            old=db.execute('SELECT body FROM hourly_events WHERE slug=?',(r['event_slug'],)).fetchone()
            require(old is None or json.loads(old[0])==event,'hourly_source_event_identity_conflict')
            require(len(known)<p['max_stored_cases'],'hourly_stored_case_limit')
            db.execute('INSERT OR IGNORE INTO hourly_events VALUES(?,?)',(r['event_slug'],encoded(event).decode()))
            db.execute('INSERT INTO cases VALUES(?,?,?,?,?,?,?,?,?)',(key,r['event_slug'],day,cutoff,'EVENT_LADDER',index,blob,sig,at))
            known[key]=sig;copied+=1
        for key in set(known)-seen:
            conflicts+=db.execute('INSERT OR IGNORE INTO case_conflicts VALUES(?,?,?)',(key,'source_case_disappeared',at)).rowcount
    return dict(source_identity=meta['identity'],source_epoch=meta['epoch'],source_cases=count,new_copied_cases=copied,
        new_conflicts=conflicts,source_read_only=True)


def import_shared(path,db,events,p,at,deadline):
    if not path.is_file():return dict(status='SHARED_OUTCOME_JOURNAL_ABSENT',imported=0)
    require(path.stat().st_size<=268435456,'shared_outcome_database_limit')
    imported=total=0;last=dict(db.execute('SELECT slug,MAX(at) FROM fetches GROUP BY slug'))
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.5) as source:
        source.execute('PRAGMA query_only=ON');source.execute('BEGIN')
        require(source.execute("SELECT value FROM meta WHERE key='identity'").fetchone()[0]==p['shared_outcome_identity'],'shared_outcome_identity_changed')
        for slug,event in sorted(events.items()):
            require(time.monotonic()<deadline,'hourly_score_wall_limit')
            if utc(event['end_utc'])>utc(at):continue
            row=source.execute('SELECT f.sha,f.receipt,i.body FROM fetches f JOIN inputs i ON i.sha=f.sha WHERE f.slug=? ORDER BY f.at DESC LIMIT 1',(slug,)).fetchone()
            if not row:continue
            digest,receipt,blob=row;receipt=json.loads(receipt);received=receipt['received_at_utc']
            require(utc(received)<=utc(at),'shared_outcome_future_receipt')
            if slug in last and utc(received)<=utc(last[slug]):continue
            raw=expand(blob,p['max_http_response_bytes']);total+=len(raw)
            if total>p['max_http_total_bytes'] or imported>=16:break
            require(sha(raw)==digest==receipt['sha256'],'shared_outcome_raw_hash_changed')
            # A replayed receipt keeps its actual historical receive time;
            # importing it now is not a fresh public lookup.
            record_response(db,slug,dict(status='OK',raw=raw,receipt=receipt),event,received,p);imported+=1
    return dict(status='SHARED_RAW_RESPONSES_READ_ONLY',imported=imported,body_bytes=total)


def score_new_cases(db,finals,p,at,deadline):
    evaluated=Counter()
    for slug,event in finals.items():
        query='''SELECT c.id,c.day,c.decision,c.input_ids,c.body,c.source_signature FROM cases c
          LEFT JOIN hourly_scores s ON s.id=c.id WHERE c.slug=? AND s.id IS NULL
          AND c.id NOT IN (SELECT id FROM case_conflicts) ORDER BY c.id'''
        for key,day,cutoff,index,blob,sig in db.execute(query,(slug,)):
            require(time.monotonic()<deadline,'hourly_score_wall_limit')
            require(signature(key,day,cutoff,index,blob)==sig,'hourly_stored_case_signature_changed')
            try:
                metric=case_losses(json.loads(expand(blob,p['max_case_bytes'])),event,at,p)
                status='SCORED';reason=None
            except (ValueError,KeyError,TypeError) as exc:metric={};status='UNSCORABLE';reason=str(exc)
            raw=encoded(metric)
            db.execute('INSERT INTO hourly_scores VALUES(?,?,?,?,?,?,?)',(key,sig,event['outcome_signature'],status,reason,raw.decode(),sha(raw)))
            evaluated[status]+=1
    return dict(evaluated)


def metric_rows(db,finals,deadline=None):
    query='''SELECT c.slug,c.id,c.day,c.decision,c.input_ids,c.body,c.source_signature,
        s.source_signature,s.outcome_signature,s.body,s.body_sha FROM hourly_scores s JOIN cases c ON c.id=s.id
        WHERE s.status='SCORED' AND c.id NOT IN (SELECT id FROM case_conflicts) ORDER BY c.id'''
    for slug,key,day,cutoff,index,blob,sig,saved_sig,outcome_sig,body,digest in db.execute(query):
        if deadline is not None:require(time.monotonic()<deadline,'hourly_score_wall_limit')
        if slug not in finals:continue
        require(sig==saved_sig==signature(key,day,cutoff,index,blob),'hourly_cached_score_source_changed')
        require(finals[slug]['outcome_signature']==outcome_sig,'hourly_cached_score_outcome_changed')
        require(sha(body.encode())==digest,'hourly_cached_score_body_changed')
        metric=json.loads(body);require(metric['case_id']==key,'hourly_cached_score_case_changed');yield metric


def run(root,output,input_dir=None,as_of=None):
    require((input_dir is None)==(as_of is None),'hourly_score_offline_input_and_clock_required')
    root=root.resolve();output=output.resolve();output.mkdir(parents=True,exist_ok=True)
    started=time.monotonic();mode='offline_replay' if input_dir else 'prospective_hourly_score_collection'
    with (output/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        policy_raw=bounded(root/'config/free_metar_outcome_score_v1.json',100000);p=json.loads(policy_raw);policy_check(p)
        code={name:sha((ROOT/name).read_bytes()) for name in CODE};identity=fingerprint(dict(code=code,policy_sha256=sha(policy_raw),mode=mode))
        at=as_of or now();deadline=started+p['max_wall_seconds'];transport=None if input_dir else PublicReads(p)
        with sqlite3.connect(output/'evidence.sqlite') as db:
            initialize_hourly(db,identity,p,mode,code)
            db.execute("INSERT OR IGNORE INTO meta VALUES('policy_sha256',?)",(sha(policy_raw),))
            require(db.execute("SELECT value FROM meta WHERE key='policy_sha256'").fetchone()[0]==sha(policy_raw),'hourly_score_policy_bytes_changed')
            save_input(db,policy_raw)
            for name,digest in code.items():
                frozen=(ROOT/name).read_bytes();require(sha(frozen)==digest,'hourly_score_code_changed_during_start')
                save_input(db,frozen)
            db.commit()
            report=dict(schema_version='free_metar_outcome_report_v1',identity=identity,evaluation_mode=mode,
                code_identity=code,policy_sha256=sha(policy_raw),epoch_utc=db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0],
                shadow_only=True,decision_influence=False,actual_orders_sent=False,paid_api_used=False,promotion_allowed=False,profit_verified=False)
            try:
                report['source']=import_cases(input_dir/'hourly_evidence.sqlite' if input_dir else root/SOURCE,db,p,at,deadline)
                events={slug:json.loads(body) for slug,body in db.execute('SELECT slug,body FROM hourly_events')};report['event_count']=len(events)
                shared=input_dir/'shared_outcomes.sqlite' if input_dir else root/SHARED
                report['shared_outcomes']=import_shared(shared,db,events,p,at,deadline)
                try:
                    raw=bounded(input_dir/'settlements.json' if input_dir else root/'outputs/pair_market_settlement_cache.json',p['max_cache_bytes'])
                    hints,counts=cache_hints(json.loads(raw),at);report['cache']=dict(sha256=sha(raw),counts=counts,final_label_authority=False)
                except (OSError,ValueError,TypeError) as exc:hints={};report['cache']=dict(error=str(exc),final_label_authority=False)
                due,report['fetch_queue']=due_events(db,events,hints,p,at);responses={}
                if input_dir:
                    path=input_dir/'responses.json';supplied=json.loads(bounded(path,p['max_http_total_bytes'])) if path.exists() else {}
                    for slug in due:
                        if slug in supplied:responses['event',slug]=dict(status='OK',raw=supplied[slug]['body_utf8'].encode(),receipt=supplied[slug]['receipt'])
                else:responses=transport.batch([('event',slug) for slug in due])
                at=as_of or now();statuses=Counter()
                for (_,slug),response in responses.items():
                    require(time.monotonic()<deadline,'hourly_score_wall_limit')
                    statuses[record_response(db,slug,response,events[slug],at,p)]+=1
                finals=load_finals(db,p,at)
                report['new_score_status_counts']=score_new_cases(db,finals,p,at,deadline)
                report['scoreboard']=scoreboard(metric_rows(db,finals,deadline),at)
                report.update(status='OK',accepted_final_events=len(finals),fetch_status_counts=dict(statuses))
                db.commit()
            except (OSError,ValueError,KeyError,TypeError,sqlite3.DatabaseError) as exc:
                db.rollback();report.pop('source',None);report.pop('scoreboard',None)
                report.update(status='SCORE_UNAVAILABLE',error=type(exc).__name__+': '+str(exc))
            report.update(generated_at_utc=at,stored_cases=db.execute('SELECT COUNT(*) FROM cases').fetchone()[0],
                quarantined_cases=db.execute('SELECT COUNT(DISTINCT id) FROM case_conflicts').fetchone()[0],
                quarantined_events=db.execute('SELECT COUNT(DISTINCT slug) FROM quarantines').fetchone()[0],
                stored_score_status_counts=dict(db.execute('SELECT status,COUNT(*) FROM hourly_scores GROUP BY status')),
                pending_case_count=db.execute('SELECT COUNT(*) FROM cases WHERE id NOT IN (SELECT id FROM hourly_scores) AND id NOT IN (SELECT id FROM case_conflicts)').fetchone()[0],
                unscorable_reasons=dict(db.execute("SELECT reason,COUNT(*) FROM hourly_scores WHERE status='UNSCORABLE' GROUP BY reason")),
                database_bytes=(output/'evidence.sqlite').stat().st_size,wall_seconds=time.monotonic()-started,
                http_requests=transport.requests if transport else 0,http_body_charged_bytes=transport.bytes if transport else 0,
                limitations=['original_forecasts_unchanged','complete_ladders_only','Gamma_reported_final_not_onchain_verified',
                    'raw_weather_inputs_remain_in_source_journal','no_retrospective_predictions','no_PnL_or_source_retirement_claim',
                    'finals_rechecked_daily_for_72h_then_archived','bounded_database_stops_without_history_deletion'])
            temporary=output/'latest.json.incoming';temporary.write_bytes(encoded(report)+b'\n');temporary.replace(output/'latest.json')
            return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,default=ROOT);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--input-dir',type=Path);parser.add_argument('--as-of');args=parser.parse_args()
    result=run(args.root,args.output,args.input_dir,args.as_of);print(json.dumps(result,indent=2))
    raise SystemExit(0 if result['status']=='OK' else 1)
