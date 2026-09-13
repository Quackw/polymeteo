#!/usr/bin/env python3
"""Read-only bounded reproduction of frozen intraday collection cases."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import time

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.native_intraday_inputs_v1 import make_case,prepare,require
from work.collect_native_intraday_inputs_v1 import decompress,encoded


def replay(database,output,max_cases=200):
    require(not output.exists(),'replay_output_must_be_new');require(1<=max_cases<=1000,'replay_case_limit')
    started=time.monotonic();cache={};cached_bytes=0
    with sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True) as db:
        db.execute('BEGIN');meta=dict(db.execute('SELECT key,value FROM meta'))
        for name,digest in json.loads(meta['code']).items():
            require(hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,'replay_code_changed:'+name)
        count=db.execute('SELECT COUNT(*) FROM cases').fetchone()[0]
        rows=db.execute('SELECT body FROM cases ORDER BY cutoff,id LIMIT ?',(max_cases,)).fetchall()
        case_hashes={}
        for blob, in rows:
            require(time.monotonic()-started<90,'replay_wall_limit')
            body=decompress(blob,160000);case=json.loads(body);raw={}
            for name,digest in case['input_ids'].items():
                if digest not in cache:
                    input_row=db.execute('SELECT body FROM inputs WHERE sha=?',(digest,)).fetchone();require(input_row is not None,'replay_input_missing')
                    value=decompress(input_row[0],16000000);require(hashlib.sha256(value).hexdigest()==digest,'replay_input_hash')
                    if cached_bytes+len(value)>32000000:cache={};cached_bytes=0
                    cache[digest]=value;cached_bytes+=len(value)
                raw[name]=cache[digest]
            p=json.loads(raw['policy']);extraction=json.loads(raw['extraction']);at=case['feature_cutoff_utc']
            prepared=prepare(raw['native'],raw['passport'],raw['pair'],raw['plan'],extraction,p,at)
            events=[e for e in prepared['native']['events'] if (e['station'],e['local_date'],e['event_slug'])==(case['station'],case['local_date'],case['event_slug'])]
            require(len(events)==1,'replay_event_binding')
            rebuilt=make_case(prepared,events[0],dict(body_utf8=raw['rule'].decode(),receipt=case['primary_rule_receipt']),p,meta['identity'],at)
            rebuilt.update(input_ids=case['input_ids'],evaluation_mode=meta['evaluation_mode'])
            require(encoded(rebuilt)==body,'replay_case_difference:'+case['id'])
            require(rebuilt['predictions']=={} and rebuilt['outcome'] is None and not rebuilt['economic_eligible'],'replay_not_input_only')
            case_hashes[case['id']]=hashlib.sha256(body).hexdigest()
    result=dict(schema_version='native_intraday_input_replay_v1',verified_at_utc=datetime.now(timezone.utc).isoformat(),
        identity=meta['identity'],total_cases=count,replayed_cases=len(rows),all_cases_replayed=len(rows)==count,
        case_sha256=case_hashes,wall_seconds=time.monotonic()-started,
        evidence_scope='exact_case_reconstruction_from_recorded_raw_inputs_not_predictive_skill',economic_eligible=False)
    output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(result,indent=2)+'\n');return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--database',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--max-cases',default=200,type=int);args=parser.parse_args();r=replay(args.database,args.output,args.max_cases)
    print(json.dumps({k:v for k,v in r.items() if k!='case_sha256'},indent=2))
