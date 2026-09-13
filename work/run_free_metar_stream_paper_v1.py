#!/usr/bin/env python3
"""Twelve isolated public-depth scenarios from immutable hourly forecasts."""
from collections import Counter
from datetime import datetime,timezone
import argparse,fcntl,gzip,hashlib,json,sqlite3,sys,time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.free_market_model_v2 import fingerprint,utc
from core.free_metar_paper_v1 import MODELS,policy_check,quote_views,select,settlement
from core.free_metar_outcome_score_v1 import validate_prediction
from core.free_paper_strategies_v2 import phase,require
from core.stream_confirmed_paper_v1 import policy_check as stream_policy_check, pack_capture, replay_fill, unpacked_responses
from core.bounded_public_book_stream_v1 import confirmed_reads, WHEEL
from core.bounded_public_market_reads_v1 import PublicReads
from work.run_free_metar_outcome_score_v1 import CODE as SCORE_CODE,signature
from work.run_native_outcome_score_v1 import expand,load_finals

CODE=tuple(sorted(set(SCORE_CODE)|{'core/free_metar_paper_v1.py','core/free_paper_strategies_v2.py',
 'core/weather_primary_rule_v3.py','work/run_free_metar_stream_paper_v1.py',
 'work/replay_free_metar_stream_paper_v1.py','core/book_stream_agreement_v1.py',
 'core/stream_book_confirmation_v1.py','core/bounded_public_book_stream_v1.py',
 'core/stream_confirmed_paper_v1.py',WHEEL}))
SOURCE='outputs/free_metar_outcome_score_v1'


def now():return datetime.now(timezone.utc).isoformat()
def encoded(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(raw):return hashlib.sha256(raw).hexdigest()
def bounded(path,limit):
    require(path.stat().st_size<=limit,'paper_input_limit')
    with path.open('rb') as f:raw=f.read(limit+1)
    require(len(raw)<=limit,'paper_input_limit');return raw


def initialize(db,identity,p,at,code,policy_raw,mode):
    db.execute('PRAGMA busy_timeout=500');page=db.execute('PRAGMA page_size').fetchone()[0]
    db.execute('PRAGMA max_page_count='+str(p['max_database_mib']*1024*1024//page))
    db.executescript('''CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
      CREATE TABLE IF NOT EXISTS inputs(sha TEXT PRIMARY KEY,body BLOB);
      CREATE TABLE IF NOT EXISTS forecasts(id TEXT PRIMARY KEY,signature TEXT,index_json TEXT,body BLOB);
      CREATE TABLE IF NOT EXISTS decisions(id TEXT PRIMARY KEY,event TEXT,cohort TEXT,phase TEXT,sha TEXT,body BLOB);
      CREATE TABLE IF NOT EXISTS attempts(id TEXT PRIMARY KEY,sha TEXT,body BLOB);
      CREATE TABLE IF NOT EXISTS closed(id TEXT PRIMARY KEY,outcome_signature TEXT,sha TEXT,body BLOB);
    ''')
    expected=dict(identity=identity,policy_sha256=sha(policy_raw),policy=encoded(json.loads(policy_raw)).decode(),code=encoded(code).decode(),mode=mode)
    for k,v in expected.items():
        db.execute('INSERT OR IGNORE INTO meta VALUES(?,?)',(k,v))
        require(db.execute('SELECT value FROM meta WHERE key=?',(k,)).fetchone()[0]==v,'paper_identity_changed_use_new_journal')
    db.execute('INSERT OR IGNORE INTO meta VALUES(?,?)',('epoch',at));db.commit()


def save_input(db,raw):
    digest=sha(raw);db.execute('INSERT OR IGNORE INTO inputs VALUES(?,?)',(digest,gzip.compress(raw,mtime=0)));return digest


def verify_response(kind,key,response):
    if response['status']!='OK':return
    url={'event':'https://gamma-api.polymarket.com/events/slug/','info':'https://clob.polymarket.com/clob-markets/',
        'book':'https://clob.polymarket.com/book?token_id='}[kind]+key
    receipt=response['receipt'];require(receipt['url']==url and receipt['http_status']==200,'paper_response_endpoint')
    require(sha(response['raw'])==receipt['sha256'] and json.loads(response['raw'])==response['body'],'paper_response_body_binding')
    require(utc(receipt['request_started_at_utc'])<=utc(receipt['received_at_utc']),'paper_response_clock')


def stored(db,table):
    require(table in {'decisions','attempts','closed'},'paper_table')
    result={}
    for key,digest,blob in db.execute('SELECT id,sha,body FROM '+table):
        raw=expand(blob,500000);require(sha(raw)==digest,'paper_saved_record_changed');result[key]=json.loads(raw)
        if table=='decisions':require(result[key]['id']==key,'paper_saved_decision_id_changed')
    return result


def decode_record(digest,blob):
    raw=expand(blob,500000);require(sha(raw)==digest,'paper_saved_record_changed');return json.loads(raw)


def save_record(db,table,key,value):
    raw=encoded(value);require(len(raw)<=500000,'paper_record_limit');blob=gzip.compress(raw,mtime=0)
    if table=='decisions':db.execute('INSERT INTO decisions VALUES(?,?,?,?,?,?)',(key,value['event_slug'],value['cohort'],value['phase'],sha(raw),blob))
    elif table=='attempts':db.execute('INSERT INTO attempts VALUES(?,?,?)',(key,sha(raw),blob))
    elif table=='closed':db.execute('INSERT INTO closed VALUES(?,?,?,?)',(key,value['outcome_signature'],sha(raw),blob))
    else:raise ValueError('paper_table')


def read_source(path,latest_path,p,at,known):
    require(path.stat().st_size<=p['max_source_database_bytes'],'paper_source_size')
    raw_latest=bounded(latest_path,p['max_input_bytes']);latest=json.loads(raw_latest)
    require(latest['status']=='OK' and latest['identity']==p['source_score_identity'],'paper_source_report_unavailable')
    require(0<=(utc(at)-utc(latest['generated_at_utc'])).total_seconds()<=p['max_source_report_age_seconds'],'paper_source_report_stale')
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.5) as source:
        source.execute('PRAGMA query_only=ON');source.execute('BEGIN');meta=dict(source.execute('SELECT key,value FROM meta'))
        require(meta['identity']==p['source_score_identity'] and meta['policy_sha256']==p['source_score_policy_sha256'],'paper_source_identity')
        policy_raw=expand(source.execute('SELECT body FROM inputs WHERE sha=?',(meta['policy_sha256'],)).fetchone()[0],100000)
        require(sha(policy_raw)==meta['policy_sha256'] and json.loads(policy_raw)==json.loads(meta['policy']),'paper_source_policy_changed')
        require(fingerprint(dict(code=json.loads(meta['code']),policy_sha256=meta['policy_sha256'],mode=meta['evaluation_mode']))==meta['identity'],'paper_source_metadata_identity')
        require(meta['evaluation_mode']=='prospective_hourly_score_collection','paper_source_not_prospective')
        require(utc(meta['epoch'])<=utc(at),'paper_source_future_epoch')
        conflicts={key for key, in source.execute('SELECT DISTINCT id FROM case_conflicts')}
        quarantine={slug for slug, in source.execute('SELECT DISTINCT slug FROM quarantines')}
        changed=set()
        for key,(sig,index,blob_sha) in known.items():
            current=source.execute('SELECT source_signature,input_ids,body FROM cases WHERE id=?',(key,)).fetchone()
            if current is None or (current[0],current[1],sha(current[2]))!=(sig,index,blob_sha) or key in conflicts:changed.add(key)
        records={}
        query='''SELECT c.id,c.day,c.decision,c.input_ids,c.body,c.source_signature FROM cases c
          JOIN (SELECT slug,MAX(decision) AS d FROM cases GROUP BY slug) x ON c.slug=x.slug AND c.decision=x.d'''
        count=0
        for key,day,cutoff,index,blob,sig in source.execute(query):
            count+=1;require(count<=10000,'paper_source_event_limit')
            if key in conflicts or key in changed or not 0<=(utc(at)-utc(cutoff)).total_seconds()<=p['max_forecast_age_seconds']:continue
            require(signature(key,day,cutoff,index,blob)==sig,'paper_source_forecast_signature')
            row=json.loads(expand(blob,p['max_case_bytes']));r=validate_prediction(row['prediction']);idx=json.loads(index)
            require(row['id']==key and row['local_date']==day and row['cutoff_utc']==cutoff,'paper_source_forecast_index')
            require((row['station'],day,cutoff)==(r['station'],r['local_date'],r['decision_at_utc']),'paper_source_prediction_index')
            require((row['station'],row['local_hour'])==(idx['station'],idx['hour']),'paper_source_forecast_station_hour')
            require(row['identity']==p['source_collection_identity'] and row['model_identity']==r['model_identity']==p['source_model_identity'],'paper_source_forecast_model')
            require(row['evaluation_mode']=='prospective_hourly_shadow' and utc(cutoff)<=utc(at),'paper_source_forecast_mode_clock')
            event_key=(r['station'],r['local_date'],r['event_slug']);require(event_key not in records,'paper_duplicate_latest_forecast')
            if r['event_slug'] not in quarantine:records[event_key]=dict(row=row,signature=sig,index=index,blob=blob)
        finals=load_finals(source,json.loads(meta['policy']),at);raw_finals={}
        for slug,final in finals.items():
            raw=expand(source.execute('SELECT body FROM inputs WHERE sha=?',(final['raw_gamma_sha256'],)).fetchone()[0],2000000)
            require(sha(raw)==final['raw_gamma_sha256'],'paper_source_outcome_raw_changed');raw_finals[slug]=raw
        return dict(records=records,finals=finals,raw_finals=raw_finals,quarantines=quarantine,changed=changed,
            raw_latest=raw_latest,source_generated_at_utc=latest['generated_at_utc'])


def merged(db,source,at):
    rows=[]
    query='''SELECT d.id,d.sha,d.body,a.sha,a.body,c.sha,c.body FROM decisions d
      LEFT JOIN attempts a ON a.id=d.id LEFT JOIN closed c ON c.id=d.id ORDER BY d.rowid'''
    fields=('id','event_slug','cohort','phase','station','local_date','timezone','status','decision_at_utc',
        'forecast_case_id','forecast_prediction_id','reservation_usd')
    for key,ds,dbody,asig,abody,cs,cbody in db.execute(query):
        decision=decode_record(ds,dbody);require(decision['id']==key,'paper_saved_decision_id_changed');row={k:decision[k] for k in fields if k in decision}
        if abody:
            attempt=decode_record(asig,abody)
            row.update(status=attempt['status'],attempt_completed_at_utc=attempt['attempt_completed_at_utc'],
                fills=[{k:f[k] for k in ['token_id','condition_id','shares','cost_usd','fee_upper_usd','fee_share_deduction']} for f in attempt['fills']])
        record=decode_record(cs,cbody) if cbody else None
        conflict=(row['forecast_case_id'] in source['changed'] or row['event_slug'] in source['quarantines'])
        if record:
            final=source['finals'].get(row['event_slug'])
            conflict=conflict or final is None or final['outcome_signature']!=record['outcome_signature']
            if not conflict:row.update(status='CLOSED_PAPER',closeout=record)
        if conflict:row.update(status='QUARANTINED',quarantine_reason='forecast_or_final_source_changed')
        rows.append(row)
    return rows


def portfolios(rows,p):
    result={};e=p['execution']
    for model in p['models']:
        for strategy in p['strategies']:
            cohort=model+'/'+strategy;selected=[r for r in rows if r['cohort']==cohort]
            closed=[r for r in selected if r['status']=='CLOSED_PAPER']
            pending=[r for r in selected if r['status'] in {'OPEN_PAPER','PARTIAL_BASKET','INTENT_FROZEN','QUARANTINED'}]
            reserved=sum(sum(f['cost_usd']+f['fee_upper_usd'] for f in r.get('fills',[]))
                if 'fills' in r else r.get('reservation_usd',0.) for r in pending)
            pnl=sum(r['closeout']['lower_fee_scenario_pnl_usd'] for r in closed)
            result[cohort]=dict(status_counts=dict(Counter(r['status'] for r in selected)),decisions=len(selected),
                open_positions=sum(r['status'] in {'OPEN_PAPER','PARTIAL_BASKET'} for r in selected),
                partial_baskets=sum(r['status']=='PARTIAL_BASKET' for r in selected),closed_positions=len(closed),
                closed_station_days=len({(r['station'],r['local_date']) for r in closed}),closed_dates=len({r['local_date'] for r in closed}),
                reserved_usd=reserved,lower_fee_scenario_closed_pnl_usd=pnl,
                cash_fee_closed_pnl_usd=sum(r['closeout']['cash_fee_pnl_usd'] for r in closed),
                share_fee_closed_pnl_usd=sum(r['closeout']['share_fee_pnl_usd'] for r in closed),
                paper_cash_available_usd=e['paper_initial_cash_usd_per_cohort']+pnl-reserved,
                entry_frozen=any(r['status']=='QUARANTINED' for r in selected),actual_profit=False,economic_eligible=False)
    return result


def run(root,output,*,input_dir=None,as_of=None):
    require((input_dir is None)==(as_of is None),'paper_offline_inputs_and_clock_required')
    root=root.resolve();output=output.resolve();output.mkdir(parents=True,exist_ok=True)
    clock=(lambda:as_of) if input_dir else now;mode='offline_recorded_inputs' if input_dir else 'prospective_hourly_stream_paper'
    started=time.monotonic();policy_raw=bounded(root/'config/stream_confirmed_paper_v1.json',100000);stream_policy=json.loads(policy_raw);stream_policy_check(stream_policy);p=stream_policy['paper_policy']
    code={name:sha((ROOT/name).read_bytes()) for name in CODE};identity=fingerprint(dict(code=code,policy_sha256=sha(policy_raw),mode=mode))
    e=p['execution'];transport=None if input_dir else PublicReads(e)
    with (output/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with sqlite3.connect(output/'evidence.sqlite') as db:
            initialize(db,identity,p,clock(),code,policy_raw,mode)
            initial_count=db.execute('SELECT COUNT(*) FROM decisions').fetchone()[0]
            save_input(db,policy_raw)
            for name,digest in code.items():
                raw=(ROOT/name).read_bytes();require(sha(raw)==digest,'paper_code_changed_during_start');save_input(db,raw)
            db.commit();report=dict(schema_version='free_metar_stream_paper_report_v1',identity=identity,code_identity=code,policy_sha256=sha(policy_raw),
                evaluation_mode=mode,epoch_utc=dict(db.execute('SELECT key,value FROM meta'))['epoch'],shadow_only=True,
                actual_orders_sent=False,decision_influence=False,paid_api_used=False,economic_eligible=False,profit_verified=False,
                portfolios_non_additive=True,new_decisions=0,attempted_legs=0,simulated_filled_legs=0)
            try:
                known={key:(sig,index,sha(blob)) for key,sig,index,blob in db.execute('SELECT * FROM forecasts')}
                source=read_source(input_dir/'source.sqlite' if input_dir else root/SOURCE/'evidence.sqlite',
                    input_dir/'source_latest.json' if input_dir else root/SOURCE/'latest.json',p,clock(),known)
                report.update(source_generated_at_utc=source['source_generated_at_utc'],source_latest_sha256=sha(source['raw_latest']),source_forecasts=len(source['records']))
                state=dict(finals={s:f['outcome_signature'] for s,f in source['finals'].items()},quarantines=sorted(source['quarantines']),changed=sorted(source['changed']))
                report['source_state_sha256']=save_input(db,encoded(state))
                # The lock proves any existing unattempted intent was left by an
                # interrupted process. Never retry it using later public depth.
                query='SELECT d.id,d.sha,d.body FROM decisions d LEFT JOIN attempts a ON a.id=d.id WHERE a.id IS NULL'
                for key,digest,blob in db.execute(query):
                    row=decode_record(digest,blob)
                    if row['status']=='INTENT_FROZEN':
                        save_record(db,'attempts',key,dict(status='UNFILLED',fills=[],reason='previous_run_interrupted',attempt_completed_at_utc=clock()))
                rows=merged(db,source,clock())
                for row in rows:
                    if row['status'] not in {'OPEN_PAPER','PARTIAL_BASKET'} or row['event_slug'] not in source['finals']:continue
                    slug=row['event_slug'];raw=source['raw_finals'][slug];final=source['finals'][slug]
                    blob=db.execute('SELECT body FROM forecasts WHERE id=?',(row['forecast_case_id'],)).fetchone()[0]
                    forecast=json.loads(expand(blob,p['max_case_bytes']))
                    try:
                        value=settlement(row,forecast,final,json.loads(raw),final['label_known_by_utc'])
                        value['accounting_recorded_at_utc']=clock()
                        save_input(db,raw);save_record(db,'closed',row['id'],value)
                    except (ValueError,KeyError,TypeError) as exc:report.setdefault('closeout_pending_reasons',[]).append(dict(id=row['id'],reason=str(exc)))
                db.commit();rows=merged(db,source,clock());balances=portfolios(rows,p)
                try:
                    native_raw=bounded(input_dir/'native.json' if input_dir else root/'outputs/free_market_model_v2_pair_v1/latest.json',p['max_input_bytes'])
                    passport_raw=bounded(input_dir/'passport.json' if input_dir else root/'outputs/atomic_probability_passport/latest.json',p['max_input_bytes'])
                    native=json.loads(native_raw);passport=json.loads(passport_raw)
                    require(sha(passport_raw)==native['input_sha256']['passport'],'paper_exact_quote_packet_required')
                    views=quote_views(native,passport,p,clock());existing={key for key, in db.execute('SELECT id FROM decisions')}
                    require(len(existing)<p['max_stored_decisions'],'paper_decision_limit')
                    def identifier(r,model,strategy,period):return fingerprint([identity,r['event_slug'],r['station'],r['local_date'],model,strategy,period])
                    eligible=[];excluded=Counter()
                    for event_key,record in sorted(source['records'].items()):
                        r=record['row']['prediction']
                        try:
                            require(event_key in views,'paper_quote_event_absent')
                            require(utc(clock()).astimezone(ZoneInfo(r['timezone'])).date().isoformat()==r['local_date'],'paper_local_day_ended')
                            period=phase(r,utc(clock()),e)
                            if any(identifier(r,m,s,period) not in existing for m in MODELS for s in p['strategies']):eligible.append((event_key,record))
                        except (ValueError,KeyError,TypeError) as exc:excluded[str(exc)]+=1
                    report['excluded_events']=dict(excluded);events=eligible[:p['max_new_events_per_run']]
                    report['deferred_events']=len(eligible)-len(events)
                    if input_dir:
                        supplied=json.loads(bounded(input_dir/'responses.json',e['max_http_total_bytes'])) if (input_dir/'responses.json').exists() else {}
                        def batch(queries):
                            result={}
                            for kind,key in dict.fromkeys(queries):
                                item=supplied.get(kind+':'+key)
                                if item is None:result[kind,key]=dict(status='ERROR',error='offline_response_absent');continue
                                raw=item['body_utf8'].encode();receipt=item['receipt'];require(sha(raw)==receipt['sha256'],'paper_offline_response_sha')
                                result[kind,key]=dict(status='OK',raw=raw,body=json.loads(raw),receipt=receipt)
                            return result
                    else:batch=transport.batch
                    metadata=batch([('event',key[2]) for key,_ in events]);decision=clock()
                    quote_views(native,passport,p,decision)
                    snapshots=dict(native=sha(native_raw),passport=sha(passport_raw),source_report=sha(source['raw_latest']))
                    proposed=[];all_queries=[]
                    for event_key,record in events:
                        response=metadata['event',event_key[2]]
                        if response['status']!='OK':report.setdefault('metadata_failures',[]).append(dict(event=event_key[2],error=response.get('error')));continue
                        receipt=response['receipt'];require(receipt['url']=='https://gamma-api.polymarket.com/events/slug/'+event_key[2]
                            and receipt['http_status']==200 and sha(response['raw'])==receipt['sha256'],'paper_gamma_receipt')
                        require(utc(receipt['request_started_at_utc'])<=utc(receipt['received_at_utc'])<=utc(decision),'paper_gamma_clock')
                        require((utc(decision)-utc(receipt['received_at_utc'])).total_seconds()<=180,'paper_gamma_stale')
                        row=record['row'];r=row['prediction'];period=phase(r,utc(decision),e);candidates=[];local_balances={k:dict(v) for k,v in balances.items()}
                        for model in MODELS:
                            for strategy in p['strategies']:
                                key=identifier(r,model,strategy,period)
                                if key in existing:continue
                                base=dict(id=key,event_slug=r['event_slug'],station=r['station'],local_date=r['local_date'],timezone=r['timezone'],
                                    model=model,strategy=strategy,cohort=model+'/'+strategy,phase=period,forecast_case_id=row['id'],forecast_prediction_id=r['id'],
                                    decision_at_utc=decision,snapshot_ids=snapshots,gamma_event_sha256=receipt['sha256'],gamma_receipt=receipt,
                                    actual_orders_sent=False,economic_eligible=False)
                                base['eligibility_context']=dict(balance=dict(local_balances[base['cohort']]),
                                    open_event_position_ids=[old['id'] for old in rows if old['cohort']==base['cohort'] and old['event_slug']==r['event_slug'] and old['status'] in
                                        {'OPEN_PAPER','PARTIAL_BASKET','INTENT_FROZEN','QUARANTINED'}],source_state_sha256=report['source_state_sha256'])
                                try:
                                    require(not any(old['cohort']==base['cohort'] and old['event_slug']==r['event_slug'] and old['status'] in
                                        {'OPEN_PAPER','PARTIAL_BASKET','INTENT_FROZEN','QUARANTINED'} for old in rows),'position_already_open_for_event')
                                    choice=select(row,views[event_key],response['body'],model,strategy,decision,p)
                                    if choice['status']=='INTENT_FROZEN':
                                        b=local_balances[base['cohort']];require(not b['entry_frozen'],'portfolio_quarantined')
                                        reserve=choice['reservation_usd'];require(reserve<=b['paper_cash_available_usd'],'paper_cash_exhausted')
                                        require(reserve+b['reserved_usd']<=e['paper_max_reserved_usd_per_cohort'],'paper_exposure_cap')
                                        b['reserved_usd']+=reserve;b['paper_cash_available_usd']-=reserve
                                    base.update(choice)
                                except (ValueError,KeyError,TypeError) as exc:base.update(status='NO_ENTRY',reasons=[str(exc)],legs=[])
                                candidates.append(base)
                        queries=[(kind,leg['condition_id'] if kind=='info' else leg['token_id']) for c in candidates if c['status']=='INTENT_FROZEN'
                            for leg in c['legs'] for kind in ['info','book']]
                        if len({key for kind,key in all_queries+queries if kind=='book'})>stream_policy['confirmation_policy']['max_scope_tokens']:
                            report['stream_scope_budget_deferred_from_event']=event_key[2];break
                        if len(set(all_queries+queries))+len({key for kind,key in all_queries+queries if kind=='book'})+(transport.requests if transport else len(metadata))>e['max_http_requests']:
                            report['post_read_budget_deferred_from_event']=event_key[2];break
                        require(len(existing)+len(proposed)+len(candidates)<=p['max_stored_decisions'],'paper_decision_limit')
                        for raw in [native_raw,passport_raw,source['raw_latest']]:save_input(db,raw)
                        save_input(db,response['raw']);db.execute('INSERT OR IGNORE INTO forecasts VALUES(?,?,?,?)',(row['id'],record['signature'],record['index'],record['blob']))
                        for c in candidates:save_record(db,'decisions',c['id'],c)
                        proposed.extend(candidates);all_queries+=queries;balances=local_balances
                    db.commit()  # Immutable decisions exist before later GETs.
                    active=[r for r in proposed if r['status']=='INTENT_FROZEN']
                    capture = None
                    if active:
                        if input_dir:
                            capture=json.loads(bounded(input_dir/'stream_capture.json',p['max_input_bytes']))
                        else:
                            scope={leg['token_id']:leg['condition_id'] for row in active for leg in row['legs']}
                            capture=pack_capture(confirmed_reads(transport,all_queries,scope,decision,stream_policy['confirmation_policy']))
                        capture_raw=encoded(capture);require(len(capture_raw)<=p['max_input_bytes'],'stream_capture_storage_budget')
                        capture_sha=save_input(db,capture_raw)
                        responses=unpacked_responses(capture['responses'])
                        for (kind,key),response in responses.items():
                            if response['status']=='OK':verify_response(kind,key,response);save_input(db,response['raw'])
                        db.commit()  # Preserve resync failures and raw evidence before fill simulation.
                        report['stream_capture_sha256']=capture_sha
                        report['stream_connections']=len(capture['sessions'])
                        report['stream_unconfirmed_tokens']=capture.get('unconfirmed_tokens',[])
                        report['stream_fatal_error']=capture.get('fatal_error')
                    for row in active:
                        fills=[]
                        for leg in row['legs']:
                            fill=replay_fill(row,leg,capture,stream_policy)
                            fills.append(fill)
                        count=sum(f['shares']>0 for f in fills);completed=max([clock()]+[r['received_at_utc'] for f in fills for r in f.get('receipts',[])],key=utc)
                        save_record(db,'attempts',row['id'],dict(status='UNFILLED' if not count else 'OPEN_PAPER' if count==len(fills) else 'PARTIAL_BASKET',fills=fills,attempt_completed_at_utc=completed,stream_capture_sha256=capture_sha))
                        report['attempted_legs']+=len(fills);report['simulated_filled_legs']+=count
                    db.commit();report['new_decisions']=len(proposed)
                except (OSError,ValueError,KeyError,TypeError,sqlite3.DatabaseError) as exc:
                    db.rollback();report['entry_error']=type(exc).__name__+': '+str(exc)
                report['portfolios']=portfolios(merged(db,source,clock()),p)
                report.update(status='ENTRY_UNAVAILABLE' if report.get('entry_error') else 'OK',source_quarantined_events=len(source['quarantines']),changed_forecasts=len(source['changed']))
            except (OSError,ValueError,KeyError,TypeError,sqlite3.DatabaseError) as exc:
                db.rollback();report.update(status='SOURCE_UNAVAILABLE',error=type(exc).__name__+': '+str(exc),portfolios_unavailable=True)
            completed=clock()
            if input_dir:
                completed=max([completed]+[decode_record(s,b)['attempt_completed_at_utc'] for s,b in db.execute('SELECT sha,body FROM attempts')],key=utc)
            report.update(new_decisions=db.execute('SELECT COUNT(*) FROM decisions').fetchone()[0]-initial_count,
                generated_at_utc=completed,wall_seconds=time.monotonic()-started,database_bytes=(output/'evidence.sqlite').stat().st_size,
                http_requests=transport.requests if transport else 0,http_body_charged_bytes=transport.bytes if transport else 0,
                limitations=['stream_confirmation_is_not_exchange_fill_guarantee','public_depth_scenarios_not_actual_fills','alternative_portfolios_never_sum','fee_convention_dual_scenarios',
                    'one_decision_per_event_6h_phase','hourly_weather_not_updated_between_predictions','no_forecast_skill_or_profit_claim'])
            temporary=output/'latest.json.incoming';temporary.write_bytes(encoded(report)+b'\n');temporary.replace(output/'latest.json');return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,default=ROOT);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--input-dir',type=Path);parser.add_argument('--as-of');args=parser.parse_args()
    report=run(args.root,args.output,input_dir=args.input_dir,as_of=args.as_of);print(json.dumps(report,indent=2))
    raise SystemExit(0 if report['status']=='OK' else 1)
