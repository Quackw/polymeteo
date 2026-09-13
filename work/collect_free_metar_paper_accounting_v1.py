#!/usr/bin/env python3
"""Incremental independent paper accounting; writes only its own mirror/journal."""
import argparse
from collections import Counter, OrderedDict
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import gzip
import json
from pathlib import Path
import sqlite3
import sys
import time

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.free_market_model_v2 import fingerprint,utc
from core.free_metar_incremental_verification_v1 import brief,decision_check,attempt_check,closed_check
from core.free_metar_outcome_score_v1 import validate_prediction
from core.free_metar_paper_evaluation_v1 import evaluate_row
from core.free_metar_paper_scoreboard_v2 import scoreboard,pack_dates
from core.free_paper_strategies_v2 import require
from core.native_outcome_score_v1 import resolved_event
from work.run_free_metar_paper_v1 import CODE as PAPER_CODE,bounded,decode_record,encoded,expand,initialize,sha,signature

CODE=tuple(sorted(set(PAPER_CODE)|{'core/free_metar_incremental_verification_v1.py',
    'core/free_metar_paper_evaluation_v1.py','core/free_metar_paper_scoreboard_v2.py','work/collect_free_metar_paper_accounting_v1.py'}))
PAPER='outputs/free_metar_paper_v1/evidence.sqlite'
OUTCOMES='outputs/free_metar_outcome_score_v1'
COLUMNS=dict(decisions='id,event,cohort,phase,sha,body',attempts='id,sha,body',
    closed='id,outcome_signature,sha,body',forecasts='id,signature,index_json,body')


def now():return datetime.now(timezone.utc).isoformat()


def guard(deadline):require(time.monotonic()<deadline,'accounting_wall_budget')


def policy_check(p):
    require(p['schema_version']=='free_metar_paper_accounting_policy_v1','accounting_policy_schema')
    require(p['shadow_only'] is True and all(p[k] is False for k in ('actual_orders_allowed','decision_influence','paid_api_allowed')),'accounting_not_shadow')
    require(p['max_new_decisions_per_run']==192 and p['max_new_lifecycle_records_per_run']==384,'accounting_work_recipe')
    require(p['max_new_final_verifications_per_run']==64 and 0<p['max_new_raw_bytes_per_run']<=32000000,'accounting_evidence_budget')
    require(p['max_stored_decisions']==60000 and 0<p['max_wall_seconds']<=60 and 0<p['max_database_mib']<=512,'accounting_bounds')


def connect_readonly(stack,path,limit):
    require(path.stat().st_size<=limit,'accounting_source_database_size')
    db=stack.enter_context(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.5))
    db.execute('PRAGMA query_only=ON');db.execute('BEGIN');return db


def row_signature(row):return fingerprint([*row[:-1],sha(row[-1])])


def scan(source,mirror,table,deadline):
    columns=COLUMNS[table]
    known={row[0]:(pos,row_signature(row)) for pos,*rest in mirror.execute('SELECT rowid,'+columns+' FROM '+table)
        for row in [tuple(rest)]}
    seen=set();new=[];count=0
    for pos,*rest in source.execute('SELECT rowid,'+columns+' FROM '+table+' ORDER BY rowid'):
        guard(deadline);row=tuple(rest);key=row[0];count+=1
        if key in known:
            require(known[key]==(pos,row_signature(row)),'accounting_source_row_changed:'+table+':'+key);seen.add(key)
        else:new.append((pos,key))
    require(seen==set(known),'accounting_source_row_missing:'+table)
    return new,count


def copy_row(source,mirror,table,key):
    columns=COLUMNS[table];row=source.execute('SELECT rowid,'+columns+' FROM '+table+' WHERE id=?',(key,)).fetchone()
    require(row is not None,'accounting_source_record_missing')
    mirror.execute('INSERT INTO '+table+'(rowid,'+columns+') VALUES('+','.join('?' for _ in row)+')',row)
    return row


class Inputs:
    def __init__(self,source,mirror,p,deadline):
        self.source=source;self.mirror=mirror;self.p=p;self.deadline=deadline
        self.cache=OrderedDict();self.cache_bytes=0;self.new_bytes=0

    def fits(self,digests):
        additional=0
        for digest in set(digests):
            if self.mirror.execute('SELECT 1 FROM inputs WHERE sha=?',(digest,)).fetchone():continue
            row=self.source.execute('SELECT body FROM inputs WHERE sha=?',(digest,)).fetchone()
            require(row is not None and len(row[0])>=18,'accounting_input_preflight_missing')
            size=int.from_bytes(row[0][-4:],'little')
            require(size<=16000000,'accounting_input_preflight_size')
            additional+=size
        return self.new_bytes+additional<=self.p['max_new_raw_bytes_per_run']

    def raw(self,digest):
        guard(self.deadline)
        if digest in self.cache:
            value=self.cache.pop(digest);self.cache[digest]=value;return value
        source=self.source.execute('SELECT body FROM inputs WHERE sha=?',(digest,)).fetchone()
        require(source is not None,'accounting_source_input_missing')
        saved=self.mirror.execute('SELECT body FROM inputs WHERE sha=?',(digest,)).fetchone()
        if saved is not None:require(saved[0]==source[0],'accounting_input_bytes_changed')
        raw=expand(source[0],16000000);require(sha(raw)==digest,'accounting_input_sha_changed')
        if saved is None:
            self.new_bytes+=len(raw);require(self.new_bytes<=self.p['max_new_raw_bytes_per_run'],'accounting_new_input_budget')
            self.mirror.execute('INSERT INTO inputs VALUES(?,?)',(digest,source[0]))
        self.mirror.execute('INSERT OR IGNORE INTO copied_inputs VALUES(?,?)',(digest,sha(source[0])))
        while self.cache and self.cache_bytes+len(raw)>self.p['max_raw_cache_bytes']:
            _,old=self.cache.popitem(last=False);self.cache_bytes-=len(old)
        if len(raw)<=self.p['max_raw_cache_bytes']:
            self.cache[digest]=raw;self.cache_bytes+=len(raw)
        return raw


def record(db,table,key):
    row=db.execute('SELECT sha,body FROM '+table+' WHERE id=?',(key,)).fetchone()
    return decode_record(*row) if row else None


def needed_inputs(decision=None,attempt=None,closed=None):
    digests=[]
    if decision:
        digests.extend(decision['snapshot_ids'].values())
        digests.extend((decision['gamma_event_sha256'],decision['eligibility_context']['source_state_sha256']))
    if attempt:
        digests.extend(r['sha256'] for f in attempt['fills'] for r in f.get('receipts',[]))
    if closed:digests.append(closed['raw_gamma_sha256'])
    return digests


def forecast(source,mirror,key,p):
    row=source.execute('SELECT * FROM forecasts WHERE id=?',(key,)).fetchone()
    require(row is not None,'accounting_forecast_missing');ident,sig,index,blob=row
    value=json.loads(expand(blob,p['max_case_bytes']));r=validate_prediction(value['prediction'])
    require(value['id']==ident and signature(ident,value['local_date'],value['cutoff_utc'],index,blob)==sig,'accounting_forecast_signature')
    require(value['identity']==p['source_collection_identity'] and value['model_identity']==r['model_identity']==p['source_model_identity'],'accounting_forecast_identity')
    saved=mirror.execute('SELECT * FROM forecasts WHERE id=?',(key,)).fetchone()
    if saved:require(saved==row,'accounting_forecast_changed')
    else:copy_row(source,mirror,'forecasts',key)
    return value


def refresh_brief(db,key):
    d=record(db,'decisions',key);a=record(db,'attempts',key);c=record(db,'closed',key)
    pos=db.execute('SELECT rowid FROM decisions WHERE id=?',(key,)).fetchone()[0]
    raw=encoded(brief(d,a,c))
    db.execute('INSERT INTO position_views VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET sha=excluded.sha,body=excluded.body',
        (key,pos,d['cohort'],sha(raw),raw.decode()))


def prior_views(db,cohort):
    result=[]
    for digest,raw in db.execute('SELECT sha,body FROM position_views WHERE cohort=? ORDER BY source_order',(cohort,)):
        require(sha(raw.encode())==digest,'accounting_prior_view_changed');result.append(json.loads(raw))
    return result


def initialize_accounting(db,meta,raw_policy,code,mode,at,paper_policy):
    p=json.loads(raw_policy);identity=fingerprint(dict(code=code,policy_sha256=sha(raw_policy),mode=mode))
    initialize(db,meta['identity'],paper_policy,meta['epoch'],json.loads(meta['code']),
        (ROOT/'config/free_metar_paper_v1.json').read_bytes(),meta['mode'])
    db.executescript('''CREATE TABLE IF NOT EXISTS accounting_meta(key TEXT PRIMARY KEY,value TEXT);
      CREATE TABLE IF NOT EXISTS copied_inputs(sha TEXT PRIMARY KEY,blob_sha TEXT);
      CREATE TABLE IF NOT EXISTS position_views(id TEXT PRIMARY KEY,source_order INTEGER,cohort TEXT,sha TEXT,body TEXT);
      CREATE INDEX IF NOT EXISTS positions_by_cohort ON position_views(cohort,source_order);
      CREATE TABLE IF NOT EXISTS assessment_history(id TEXT,digest TEXT,first_seen TEXT,sha TEXT,body BLOB,PRIMARY KEY(id,digest));
      CREATE TABLE IF NOT EXISTS assessment_current(id TEXT PRIMARY KEY,digest TEXT);
      CREATE TABLE IF NOT EXISTS outcome_evidence(sha TEXT PRIMARY KEY,body BLOB);
      CREATE TABLE IF NOT EXISTS verified_outcomes(source_fingerprint TEXT PRIMARY KEY,reference TEXT);
    ''')
    expected=dict(identity=identity,policy_sha256=sha(raw_policy),policy=raw_policy.decode(),
        code=encoded(code).decode(),mode=mode,paper_meta=encoded(meta).decode())
    for key,value in expected.items():
        db.execute('INSERT OR IGNORE INTO accounting_meta VALUES(?,?)',(key,value))
        require(db.execute('SELECT value FROM accounting_meta WHERE key=?',(key,)).fetchone()[0]==value,'accounting_identity_changed_new_journal_required')
    db.execute("INSERT OR IGNORE INTO accounting_meta VALUES('epoch',?)",(at,))
    page=db.execute('PRAGMA page_size').fetchone()[0]
    db.execute('PRAGMA max_page_count='+str(p['max_database_mib']*1024*1024//page))
    for raw in [raw_policy]+[(ROOT/name).read_bytes() for name in code]:
        db.execute('INSERT OR IGNORE INTO outcome_evidence VALUES(?,?)',(sha(raw),gzip.compress(raw,mtime=0)))
    db.commit();return identity


class OutcomeView:
    """Only the currently needed event is expanded; old finals remain compressed."""
    def __init__(self,db,state,at):self.db=db;self.state=state;self.at=at;self.cache=OrderedDict()

    def get(self,slug):
        if slug in self.cache:
            value=self.cache.pop(slug);self.cache[slug]=value;return value
        value=dict(finals={},gamma={},quarantines=self.state['quarantines'],changed=self.state['changed'])
        ref=self.state['final_refs'].get(slug)
        if ref:
            def raw(digest):
                row=self.db.execute('SELECT body FROM outcome_evidence WHERE sha=?',(digest,)).fetchone()
                require(row is not None,'accounting_final_evidence_missing')
                result=expand(row[0],2000000);require(sha(result)==digest,'accounting_final_evidence_changed');return result
            final=json.loads(raw(ref['final_sha256']));gamma_raw=raw(final['raw_gamma_sha256'])
            require(final['outcome_signature']==ref['outcome_signature'] and resolved_event(gamma_raw,final['receipt'],slug,self.at,final['local_date'])==final,'accounting_cached_final_replay')
            value['finals'][slug]=final;value['gamma'][slug]=json.loads(gamma_raw)
        if len(self.cache)>=2:self.cache.popitem(last=False)
        self.cache[slug]=value;return value


def source_outcomes(path,report_path,db,p,at,policy,deadline):
    raw_report=bounded(report_path,16000000);report=json.loads(raw_report)
    require(report['status']=='OK' and report['identity']==p['source_score_identity'],'accounting_outcome_report_unavailable')
    require(0<=(utc(at)-utc(report['generated_at_utc'])).total_seconds()<=policy['max_source_report_age_seconds'],'accounting_outcome_report_stale')
    result=dict(final_refs={},quarantines=set(),changed=set());verified=queued=cached=0
    with ExitStack() as stack:
        source=connect_readonly(stack,path,p['max_source_database_bytes']);meta=dict(source.execute('SELECT key,value FROM meta'))
        require(meta['identity']==p['source_score_identity'] and meta['policy_sha256']==p['source_score_policy_sha256'],'accounting_outcome_identity')
        require(meta['evaluation_mode']=='prospective_hourly_score_collection' and utc(meta['epoch'])<=utc(at),'accounting_outcome_mode')
        require(fingerprint(dict(code=json.loads(meta['code']),policy_sha256=meta['policy_sha256'],mode=meta['evaluation_mode']))==meta['identity'],'accounting_outcome_code_identity')
        blob=source.execute('SELECT body FROM inputs WHERE sha=?',(meta['policy_sha256'],)).fetchone()
        require(blob is not None,'accounting_outcome_policy_missing');raw=expand(blob[0],100000)
        require(sha(raw)==meta['policy_sha256'] and json.loads(raw)==json.loads(meta['policy']),'accounting_outcome_policy_changed')
        result['quarantines']={key for key, in source.execute('SELECT DISTINCT slug FROM quarantines')}
        conflicts={key for key, in source.execute('SELECT DISTINCT id FROM case_conflicts')}
        for key,sig,index,blob in db.execute('SELECT * FROM forecasts'):
            guard(deadline);current=source.execute('SELECT source_signature,input_ids,body FROM cases WHERE id=?',(key,)).fetchone()
            if key in conflicts or current!=(sig,index,blob):result['changed'].add(key)
        for slug, in db.execute('SELECT DISTINCT event FROM decisions'):
            guard(deadline)
            if slug in result['quarantines']:continue
            saved=source.execute('SELECT signature,body FROM finals WHERE slug=?',(slug,)).fetchone()
            if not saved:continue
            value=json.loads(saved[1]);body=source.execute('SELECT body FROM inputs WHERE sha=?',(value['raw_gamma_sha256'],)).fetchone()
            require(body is not None,'accounting_outcome_raw_missing')
            source_sig=fingerprint([meta['identity'],slug,saved[0],sha(saved[1].encode()),sha(body[0])])
            prior=db.execute('SELECT reference FROM verified_outcomes WHERE source_fingerprint=?',(source_sig,)).fetchone()
            if prior:
                ref=json.loads(prior[0]);final_bytes=encoded(value)
                require(ref['outcome_signature']==saved[0] and ref['final_sha256']==sha(final_bytes),'accounting_final_reference_changed')
                own=db.execute('SELECT body FROM outcome_evidence WHERE sha=?',(value['raw_gamma_sha256'],)).fetchone()
                require(own is not None and own[0]==body[0],'accounting_verified_gamma_changed')
                require(utc(value['label_known_by_utc'])<=utc(at),'accounting_verified_final_future');cached+=1
            else:
                if verified>=policy['max_new_final_verifications_per_run']:queued+=1;continue
                raw=expand(body[0],2000000);final=resolved_event(raw,value['receipt'],slug,at,value['local_date'])
                require(final==value and final['outcome_signature']==saved[0],'accounting_outcome_replay_changed')
                final_bytes=encoded(final);ref=dict(outcome_signature=final['outcome_signature'],final_sha256=sha(final_bytes))
                db.execute('INSERT OR IGNORE INTO outcome_evidence VALUES(?,?)',(sha(raw),body[0]))
                db.execute('INSERT OR IGNORE INTO outcome_evidence VALUES(?,?)',(sha(final_bytes),gzip.compress(final_bytes,mtime=0)))
                db.execute('INSERT INTO verified_outcomes VALUES(?,?)',(source_sig,encoded(ref).decode()));verified+=1
            result['final_refs'][slug]=ref
    state=dict(final_refs=result['final_refs'],quarantines=sorted(result['quarantines']),changed=sorted(result['changed']))
    state_raw=encoded(state);state_sha=sha(state_raw)
    db.execute('INSERT OR IGNORE INTO outcome_evidence VALUES(?,?)',(state_sha,gzip.compress(state_raw,mtime=0)))
    db.execute('INSERT OR IGNORE INTO outcome_evidence VALUES(?,?)',(sha(raw_report),gzip.compress(raw_report,mtime=0)))
    return state,dict(source_generated_at_utc=report['generated_at_utc'],report_sha256=sha(raw_report),state_sha256=state_sha,
        new_finals_verified=verified,cached_finals_rechecked=cached,queued_final_verifications=queued)


def compact_score_row(value,pool):
    keys=('common_context','cohort','station','local_date','event_slug','phase','primary_family','assessment_status',
        'eligibility','execution_status','filled_legs','partial_basket','monetary_result','original_ledger_closed','outcome_signature')
    return {k:pool.setdefault(value[k],value[k]) if isinstance(value[k],str) else value[k] for k in keys}


def run(root,output,*,input_dir=None,as_of=None):
    require((input_dir is None)==(as_of is None),'accounting_offline_inputs_and_clock_required')
    root=root.resolve();output=output.resolve();output.mkdir(parents=True,exist_ok=True)
    start=time.monotonic();policy_raw=bounded(root/'config/free_metar_paper_accounting_v1.json',100000);policy=json.loads(policy_raw);policy_check(policy)
    deadline=start+policy['max_wall_seconds'];at=as_of or now()
    mode='offline_recorded_accounting' if input_dir else 'prospective_independent_paper_accounting'
    code={name:sha((ROOT/name).read_bytes()) for name in CODE};identity=fingerprint(dict(code=code,policy_sha256=sha(policy_raw),mode=mode))
    result=dict(schema_version='free_metar_paper_accounting_report_v1',identity=identity,mode=mode,code_identity=code,
        policy_sha256=sha(policy_raw),shadow_only=True,actual_orders_sent=False,decision_influence=False,paid_api_used=False,
        original_paper_ledger_changed=False,original_execution_cash_changed=False,profit_verified=False,promotion_allowed=False,
        network_requests=0,source_records_rechecked=0,new_decisions_checked=0,new_attempts_checked=0,new_closed_checked=0,new_legs_checked=0)
    with (output/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with sqlite3.connect(output/'evidence.sqlite') as db:
            try:
                with ExitStack() as stack:
                    source=connect_readonly(stack,input_dir/'paper.sqlite' if input_dir else root/PAPER,policy['max_source_database_bytes'])
                    meta=dict(source.execute('SELECT key,value FROM meta'));paper_raw=(ROOT/'config/free_metar_paper_v1.json').read_bytes();p=json.loads(paper_raw)
                    require(meta['policy_sha256']==policy['paper_policy_sha256']==sha(paper_raw) and json.loads(meta['policy'])==p,'accounting_paper_policy')
                    require(json.loads(meta['code'])=={name:code[name] for name in PAPER_CODE},'accounting_paper_code')
                    require(meta['identity']==fingerprint(dict(code=json.loads(meta['code']),policy_sha256=meta['policy_sha256'],mode=meta['mode'])),'accounting_paper_identity')
                    require(meta['mode']=='prospective_hourly_paper' or (input_dir and meta['mode']=='offline_recorded_inputs'),'accounting_paper_mode')
                    if meta['mode']=='prospective_hourly_paper':require(meta['identity']==policy['paper_identity'] and utc(meta['epoch'])<=utc(at),'accounting_paper_experiment')
                    initialize_accounting(db,meta,policy_raw,code,mode,at,p)
                    result['source_paper_identity']=meta['identity'];result['source_paper_mode']=meta['mode']
                    news={}
                    for table in COLUMNS:
                        news[table],count=scan(source,db,table,deadline);result['source_records_rechecked']+=count-len(news[table])
                        if table=='decisions':
                            require(count<=policy['max_stored_decisions'],'accounting_decision_capacity');result['source_decisions']=count
                    for digest,blob_sha in db.execute('SELECT sha,blob_sha FROM copied_inputs'):
                        guard(deadline);original=source.execute('SELECT body FROM inputs WHERE sha=?',(digest,)).fetchone()
                        saved=db.execute('SELECT body FROM inputs WHERE sha=?',(digest,)).fetchone()
                        require(original is not None and saved is not None and original==saved and sha(original[0])==blob_sha,'accounting_copied_input_changed')
                    reader=Inputs(source,db,policy,deadline)
                    require(reader.raw(meta['policy_sha256'])==paper_raw,'accounting_paper_raw_policy')
                    for name,digest in json.loads(meta['code']).items():require(reader.raw(digest)==(ROOT/name).read_bytes(),'accounting_paper_raw_code')
                    at=as_of or now();lifecycle=0
                    pending=[(table,key) for table in ('attempts','closed') for _,key in news[table]
                        if db.execute('SELECT 1 FROM decisions WHERE id=?',(key,)).fetchone()]
                    for table,key in pending[:policy['max_new_lifecycle_records_per_run']]:
                        guard(deadline);d=record(db,'decisions',key);value=record(source,table,key)
                        if not reader.fits(needed_inputs(attempt=value if table=='attempts' else None,closed=value if table=='closed' else None)):
                            result['raw_input_budget_deferred']=True;break
                        if table=='attempts':result['new_legs_checked']+=attempt_check(d,value,p,reader.raw,at)
                        else:closed_check(d,record(db,'attempts',key),value,forecast(source,db,d['forecast_case_id'],p),reader.raw,at)
                        copy_row(source,db,table,key);refresh_brief(db,key);lifecycle+=1;result['new_'+table+'_checked']+=1
                    result['queued_existing_lifecycle']=len(pending)-lifecycle
                    view_cache={};prior_cache={}
                    for _,key in news['decisions'][:policy['max_new_decisions_per_run']]:
                        if result['queued_existing_lifecycle']:break
                        a=record(source,'attempts',key);c=record(source,'closed',key)
                        if lifecycle+int(a is not None)+int(c is not None)>policy['max_new_lifecycle_records_per_run']:break
                        guard(deadline);d=record(source,'decisions',key)
                        if not reader.fits(needed_inputs(d,a,c)):
                            result['raw_input_budget_deferred']=True;break
                        f=forecast(source,db,d['forecast_case_id'],p)
                        if d['cohort'] not in prior_cache:prior_cache[d['cohort']]=prior_views(db,d['cohort'])
                        prior=prior_cache[d['cohort']]
                        decision_check(d,f,meta,p,reader.raw,prior,view_cache,at)
                        row=copy_row(source,db,'decisions',key)
                        require((d['id'],d['event_slug'],d['cohort'],d['phase'])==row[1:5],'accounting_decision_index')
                        if a:
                            result['new_legs_checked']+=attempt_check(d,a,p,reader.raw,at);copy_row(source,db,'attempts',key);result['new_attempts_checked']+=1
                            lifecycle+=1
                        if c:
                            closed_check(d,a,c,f,reader.raw,at);copy_row(source,db,'closed',key);result['new_closed_checked']+=1
                            lifecycle+=1
                        refresh_brief(db,key);prior.append(brief(d,a,c));result['new_decisions_checked']+=1
                    result['new_raw_input_bytes']=reader.new_bytes
                    reader.cache.clear();view_cache.clear();prior_cache.clear();prior=[]
                    db.commit()
                at=as_of or now()
                outcomes,context=source_outcomes(input_dir/'source.sqlite' if input_dir else root/OUTCOMES/'evidence.sqlite',
                    input_dir/'source_latest.json' if input_dir else root/OUTCOMES/'latest.json',db,p,at,policy,deadline)
                result['outcomes']=context;changed=0;outcome_view=OutcomeView(db,outcomes,at)
                count=db.execute('SELECT COUNT(*) FROM decisions').fetchone()[0]
                require(db.execute('SELECT COUNT(*) FROM position_views').fetchone()[0]==count,'accounting_position_view_count')
                query='''SELECT d.id,d.sha,a.sha,c.sha,v.sha,v.body FROM decisions d LEFT JOIN attempts a ON a.id=d.id
                    LEFT JOIN closed c ON c.id=d.id JOIN position_views v ON v.id=d.id ORDER BY d.rowid'''
                for key,ds,asig,cs,bs,br in db.execute(query):
                    guard(deadline);require(sha(br.encode())==bs,'accounting_position_view_changed');b=json.loads(br)
                    slug=b['event_slug'];fk=b['forecast_case_id']
                    fsig=db.execute('SELECT signature FROM forecasts WHERE id=?',(fk,)).fetchone()[0]
                    digest=fingerprint([ds,asig,cs,fsig,outcomes['final_refs'].get(slug),fk in outcomes['changed'],slug in outcomes['quarantines']])
                    old=db.execute('SELECT digest FROM assessment_current WHERE id=?',(key,)).fetchone()
                    if old and old[0]==digest:continue
                    d=record(db,'decisions',key);fblob=db.execute('SELECT body FROM forecasts WHERE id=?',(fk,)).fetchone()[0]
                    value=evaluate_row(d,record(db,'attempts',key),record(db,'closed',key),json.loads(expand(fblob,p['max_case_bytes'])),outcome_view.get(slug),at)
                    raw=encoded(value);db.execute('INSERT OR IGNORE INTO assessment_history VALUES(?,?,?,?,?)',(key,digest,at,sha(raw),gzip.compress(raw,mtime=0)))
                    db.execute('INSERT INTO assessment_current VALUES(?,?) ON CONFLICT(id) DO UPDATE SET digest=excluded.digest',(key,digest));changed+=1
                rows=[];pool={}
                for digest,blob in db.execute('SELECT h.sha,h.body FROM assessment_current c JOIN assessment_history h ON h.id=c.id AND h.digest=c.digest ORDER BY c.id'):
                    guard(deadline);raw=expand(blob,500000);require(sha(raw)==digest,'accounting_assessment_changed');rows.append(compact_score_row(json.loads(raw),pool))
                require(len(rows)==count,'accounting_missing_or_orphan_assessment')
                result['scoreboard']=pack_dates(scoreboard(rows,at));result['assessments_recomputed']=changed
                result['stored_decisions']=len(rows);result['queued_source_decisions']=result['source_decisions']-len(rows)
                result['source_quarantines']=len(outcomes['quarantines']);result['changed_forecasts']=len(outcomes['changed'])
                guard(deadline);db.commit();result['status']='OK'
            except (OSError,ValueError,KeyError,TypeError,sqlite3.DatabaseError) as exc:
                db.rollback();result.pop('scoreboard',None);result.update(status='ACCOUNTING_UNAVAILABLE',error=type(exc).__name__+': '+str(exc),monetary_results_unavailable=True)
            result.update(generated_at_utc=as_of or now(),evaluated_as_of_utc=at,wall_seconds=time.monotonic()-start,database_bytes=(output/'evidence.sqlite').stat().st_size)
            temp=output/'latest.json.incoming';temp.write_bytes(encoded(result)+b'\n');temp.replace(output/'latest.json');return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,default=ROOT);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--input-dir',type=Path);parser.add_argument('--as-of');args=parser.parse_args()
    result=run(args.root,args.output,input_dir=args.input_dir,as_of=args.as_of)
    print(json.dumps({k:v for k,v in result.items() if k not in {'scoreboard','code_identity'}},indent=2))
    raise SystemExit(0 if result['status']=='OK' else 1)
