#!/usr/bin/env python3
"""Offline replay of an outcome-score snapshot; never fetch or modify evidence."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from work.run_native_outcome_score_v1 import CODE,bounded,expand,fingerprint,load_cases,load_finals,require,scores,sha


def replay(folder):
    report=json.loads(bounded(folder/'latest.json',16000000));require(report['status']=='OK','snapshot_not_successful')
    policy_raw=bounded(ROOT/'config/native_outcome_score_v1.json',100000);p=json.loads(policy_raw)
    require(sha(policy_raw)==report['policy_sha256'],'replay_policy_mismatch')
    code={name:sha((ROOT/name).read_bytes()) for name in CODE};require(code==report['code_identity'],'replay_code_mismatch')
    path=(folder/'evidence.sqlite').resolve();before=sha(bounded(path,p['max_database_mib']*1024*1024))
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
        db.execute('PRAGMA query_only=ON');meta=dict(db.execute('SELECT key,value FROM meta'))
        require(json.loads(meta['policy'])==p and json.loads(meta['code'])==code,'replay_meta_mismatch')
        identity=fingerprint(dict(code=code,policy_sha256=sha(policy_raw),mode=meta['evaluation_mode']))
        require(identity==meta['identity']==report['identity'],'replay_identity_mismatch')
        cases,events=load_cases(db,p);finals=load_finals(db,p,report['generated_at_utc'])
        replayed=scores(cases,finals,report['generated_at_utc'],p)
        require(replayed==report['scoreboard'],'replay_scoreboard_mismatch')
        require(db.execute('SELECT COUNT(*) FROM cases').fetchone()[0]==report['stored_cases'],'replay_case_count_mismatch')
        fetches=0
        for key,slug,at,status,reason,digest,receipt_text in db.execute('SELECT * FROM fetches'):
            receipt=json.loads(receipt_text)
            require(key==fingerprint([slug,at,digest,receipt,status,reason]),'fetch_evidence_id_mismatch')
            if digest:
                blob=db.execute('SELECT body FROM inputs WHERE sha=?',(digest,)).fetchone();require(blob is not None,'fetch_raw_missing')
                require(sha(expand(blob[0],p['max_http_response_bytes']))==digest,'fetch_raw_hash_mismatch')
            fetches+=1
    require(sha(bounded(path,p['max_database_mib']*1024*1024))==before,'replay_modified_database')
    return dict(status='REPLAY_MATCH',identity=identity,database_sha256=before,stored_cases=report['stored_cases'],
        eligible_case_records=len(cases),events=len(events),final_events=len(finals),archived_fetches=fetches,
        scoreboard_counters=replayed['counters'],source_database_required=False,network_requests=0,
        profit_verified=False,scope='Frozen forecast scores and archived labels; original forecast computation is a separate replay.')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('snapshot',type=Path);parser.add_argument('--report',type=Path);args=parser.parse_args()
    result=replay(args.snapshot);text=json.dumps(result,indent=2)+'\n'
    if args.report:args.report.write_text(text)
    print(text,end='')
