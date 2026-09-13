#!/usr/bin/env python3
"""Recompute cached hourly losses from frozen predictions and raw outcomes."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.free_metar_outcome_score_v1 import case_losses,scoreboard
from work.run_free_metar_outcome_score_v1 import CODE,signature,metric_rows
from work.run_native_outcome_score_v1 import encoded,expand,load_finals,sha,require


def replay(database,latest):
    report=json.loads(latest.read_bytes());require(report['status']=='OK','hourly_score_original_not_available')
    at=report['generated_at_utc'];checked=0
    with sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True) as db:
        db.execute('BEGIN');meta=dict(db.execute('SELECT key,value FROM meta'));code=json.loads(meta['code']);p=json.loads(meta['policy'])
        require(meta['identity']==report['identity'] and code==report['code_identity'] and set(code)==set(CODE),'hourly_score_replay_identity')
        for name,digest in code.items():
            local=(ROOT/name).read_bytes();require(sha(local)==digest,'hourly_score_replay_code_changed:'+name)
            frozen=expand(db.execute('SELECT body FROM inputs WHERE sha=?',(digest,)).fetchone()[0],1000000)
            require(local==frozen,'hourly_score_frozen_code_changed:'+name)
        frozen=expand(db.execute('SELECT body FROM inputs WHERE sha=?',(meta['policy_sha256'],)).fetchone()[0],1000000)
        require(sha(frozen)==report['policy_sha256']==meta['policy_sha256'] and json.loads(frozen)==p,'hourly_score_replay_policy')
        finals=load_finals(db,p,at)
        for slug,key,day,cutoff,index,blob,sig in db.execute('SELECT slug,id,day,decision,input_ids,body,source_signature FROM cases WHERE id NOT IN (SELECT id FROM case_conflicts)'):
            require(signature(key,day,cutoff,index,blob)==sig,'hourly_score_replay_case_changed')
            if slug not in finals:continue
            saved=db.execute('SELECT source_signature,outcome_signature,status,reason,body,body_sha FROM hourly_scores WHERE id=?',(key,)).fetchone()
            require(saved is not None,'hourly_score_replay_cached_loss_missing')
            require(saved[0]==sig and saved[1]==finals[slug]['outcome_signature'] and sha(saved[4].encode())==saved[5],'hourly_score_replay_cached_loss_identity')
            try:
                metric=case_losses(json.loads(expand(blob,p['max_case_bytes'])),finals[slug],at,p);status='SCORED';reason=None
            except (ValueError,KeyError,TypeError) as exc:metric={};status='UNSCORABLE';reason=str(exc)
            require((status,reason,encoded(metric).decode())==(saved[2],saved[3],saved[4]),'hourly_score_replay_loss_changed')
            checked+=1
        actual=scoreboard(metric_rows(db,finals),at)
        require(encoded(actual)==encoded(report['scoreboard']),'hourly_score_replay_aggregate_changed')
    return dict(status='FROZEN_HOURLY_LOSSES_AND_AGGREGATES_REPRODUCED',identity=meta['identity'],generated_at_utc=at,
        evaluated_cases_checked=checked,eligible_scored_cases=actual['scored_event_decisions'],accepted_final_events=len(finals),
        network_requests=0,source_database_mode='read_only',profit_verified=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--database',type=Path,required=True);parser.add_argument('--latest',type=Path,required=True)
    parser.add_argument('--report',type=Path);args=parser.parse_args();result=replay(args.database,args.latest)
    if args.report:args.report.write_bytes(encoded(result)+b'\n')
    print(json.dumps(result,indent=2))
