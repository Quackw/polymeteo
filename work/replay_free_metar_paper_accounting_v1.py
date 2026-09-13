#!/usr/bin/env python3
"""Offline full proof of an incremental accounting journal and its cached rows."""
import argparse
from collections import OrderedDict, defaultdict
import json
from pathlib import Path
import sqlite3
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.free_market_model_v2 import fingerprint,utc
from core.free_metar_incremental_verification_v1 import brief,decision_check,attempt_check,closed_check
from core.free_metar_paper_evaluation_v1 import evaluate_row
from core.free_metar_paper_scoreboard_v2 import scoreboard,unpack_dates
from core.native_outcome_score_v1 import resolved_event
from core.free_paper_strategies_v2 import require
from work.collect_free_metar_paper_accounting_v1 import CODE,PAPER_CODE,record,OutcomeView
from work.run_free_metar_paper_v1 import encoded,expand,sha,signature


def replay(database,latest):
    report=json.loads(latest.read_bytes());require(report['status']=='OK','accounting_replay_no_valid_report')
    at=report['evaluated_as_of_utc'];require(utc(at)<=utc(report['generated_at_utc']),'accounting_replay_report_clock')
    with sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True) as db:
        db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
        am=dict(db.execute('SELECT key,value FROM accounting_meta'));meta=dict(db.execute('SELECT key,value FROM meta'))
        code=json.loads(am['code']);p=json.loads(meta['policy']);policy=json.loads(am['policy'])
        require(code==report['code_identity'] and set(code)==set(CODE),'accounting_replay_code_roster')
        require(am['identity']==report['identity']==fingerprint(dict(code=code,policy_sha256=am['policy_sha256'],mode=am['mode'])),'accounting_replay_identity')
        require(am['mode']==report['mode'] and sha(am['policy'].encode())==am['policy_sha256']==report['policy_sha256'],'accounting_replay_policy_identity')
        require(meta==json.loads(am['paper_meta']),'accounting_replay_original_meta_changed')
        cache=OrderedDict();cache_bytes=0

        def raw(digest,table='inputs'):
            nonlocal cache_bytes
            key=(table,digest)
            if key in cache:
                value=cache.pop(key);cache[key]=value;return value
            row=db.execute('SELECT body FROM '+table+' WHERE sha=?',(digest,)).fetchone()
            require(row is not None,'accounting_replay_raw_missing')
            value=expand(row[0],16000000);require(sha(value)==digest,'accounting_replay_raw_changed')
            while cache and cache_bytes+len(value)>policy['max_raw_cache_bytes']:
                _,old=cache.popitem(last=False);cache_bytes-=len(old)
            if len(value)<=policy['max_raw_cache_bytes']:cache[key]=value;cache_bytes+=len(value)
            return value

        for name,digest in code.items():require((ROOT/name).read_bytes()==raw(digest,'outcome_evidence'),'accounting_replay_frozen_code_changed:'+name)
        require(raw(am['policy_sha256'],'outcome_evidence')==am['policy'].encode(),'accounting_replay_raw_policy')
        require(meta['policy_sha256']==policy['paper_policy_sha256'] and raw(meta['policy_sha256'])==(ROOT/'config/free_metar_paper_v1.json').read_bytes(),'accounting_replay_original_policy')
        require(json.loads(meta['code'])=={name:code[name] for name in PAPER_CODE},'accounting_replay_original_code')
        require(meta['identity']==fingerprint(dict(code=json.loads(meta['code']),policy_sha256=meta['policy_sha256'],mode=meta['mode'])),'accounting_replay_paper_identity')
        for digest,blob_sha in db.execute('SELECT sha,blob_sha FROM copied_inputs'):
            value=db.execute('SELECT body FROM inputs WHERE sha=?',(digest,)).fetchone()
            require(value is not None and sha(value[0])==blob_sha,'accounting_replay_copied_blob_changed')
        forecasts={}
        for key,sig,index,blob in db.execute('SELECT * FROM forecasts'):
            value=json.loads(expand(blob,p['max_case_bytes']))
            require(value['id']==key and signature(key,value['local_date'],value['cutoff_utc'],index,blob)==sig,'accounting_replay_forecast_changed')
            forecasts[key]=(sig,value)
        state=json.loads(raw(report['outcomes']['state_sha256'],'outcome_evidence'));outcome_view=OutcomeView(db,state,at)
        source_report=json.loads(raw(report['outcomes']['report_sha256'],'outcome_evidence'))
        require(source_report['identity']==p['source_score_identity'] and source_report['status']=='OK','accounting_replay_outcome_report')
        require(0<=(utc(at)-utc(source_report['generated_at_utc'])).total_seconds()<=policy['max_source_report_age_seconds'],'accounting_replay_outcome_report_clock')
        for slug in state['final_refs']:outcome_view.get(slug)
        prior=defaultdict(list);view_cache={};rows=[];legs=closed_count=0
        for pos,key,event,cohort,phase in db.execute('SELECT rowid,id,event,cohort,phase FROM decisions ORDER BY rowid'):
            d=record(db,'decisions',key);a=record(db,'attempts',key);c=record(db,'closed',key)
            require((d['id'],d['event_slug'],d['cohort'],d['phase'])==(key,event,cohort,phase),'accounting_replay_decision_index')
            fsig,f=forecasts[d['forecast_case_id']]
            decision_check(d,f,meta,p,raw,prior[cohort],view_cache,at)
            if a:legs+=attempt_check(d,a,p,raw,at)
            if c:closed_check(d,a,c,f,raw,at);closed_count+=1
            compact=brief(d,a,c);prior[cohort].append(compact)
            saved=db.execute('SELECT source_order,cohort,sha,body FROM position_views WHERE id=?',(key,)).fetchone()
            require(saved is not None and saved[:2]==(pos,cohort) and saved[2]==sha(encoded(compact)) and saved[3].encode()==encoded(compact),'accounting_replay_position_view_changed')
            digest=fingerprint([sha(encoded(d)),sha(encoded(a)) if a else None,sha(encoded(c)) if c else None,fsig,
                state['final_refs'].get(event),d['forecast_case_id'] in state['changed'],event in state['quarantines']])
            current=db.execute('SELECT digest FROM assessment_current WHERE id=?',(key,)).fetchone()
            require(current is not None and current[0]==digest,'accounting_replay_assessment_version')
            value=evaluate_row(d,a,c,f,outcome_view.get(event),at)
            cached=db.execute('SELECT first_seen,sha,body FROM assessment_history WHERE id=? AND digest=?',(key,digest)).fetchone()
            require(cached is not None and utc(cached[0])<=utc(at),'accounting_replay_assessment_clock')
            body=expand(cached[2],500000)
            require(sha(body)==cached[1] and encoded(value)==body,'accounting_replay_cached_result_changed')
            rows.append(value)
        require(db.execute('SELECT COUNT(*) FROM assessment_current').fetchone()[0]==len(rows),'accounting_replay_orphan_assessment')
        require(not db.execute('SELECT 1 FROM attempts a LEFT JOIN decisions d ON d.id=a.id WHERE d.id IS NULL LIMIT 1').fetchone(),'accounting_replay_orphan_attempt')
        require(not db.execute('SELECT 1 FROM closed c LEFT JOIN attempts a ON a.id=c.id WHERE a.id IS NULL LIMIT 1').fetchone(),'accounting_replay_orphan_closed')
        require(encoded(scoreboard(sorted(rows,key=lambda r:r['id']),at))==encoded(unpack_dates(report['scoreboard'])),'accounting_replay_scoreboard_changed')
    return dict(status='DECISIONS_BOOKS_CASHFLOWS_AND_INCREMENTAL_CACHE_REPRODUCED',identity=report['identity'],
        decisions_checked=len(rows),leg_scenarios_checked=legs,original_closed_records_checked=closed_count,
        independently_evaluated_final_decisions=sum(r['assessment_status']=='EVALUATED_FINAL' for r in rows),
        network_requests=0,original_ledger_changed=False,profit_verified=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--database',type=Path,required=True);parser.add_argument('--latest',type=Path,required=True)
    parser.add_argument('--report',type=Path);args=parser.parse_args();r=replay(args.database,args.latest)
    if args.report:args.report.write_bytes(encoded(r)+b'\n')
    print(json.dumps(r,indent=2))
