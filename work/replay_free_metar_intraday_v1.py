#!/usr/bin/env python3
"""Read-only replay of frozen hourly cases; no HTTP or outcome retrieval."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.free_market_model_v2 import fingerprint
from core.free_metar_intraday_v1 import prepare,predict
from core.free_metar_observations_v1 import decode,require
from core.native_intraday_inputs_v1 import current_events
from work.collect_free_metar_intraday_v1 import CODE,MODEL_CODE,encoded,expanded,read_input,phase_key


def replay(path):
    count=contracts=probabilities=0;case_hashes={};previous=None;prepared=None
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as db:
        db.execute('BEGIN');meta=dict(db.execute('SELECT key,value FROM meta'))
        code=json.loads(meta['code'])
        require(set(code)==set(CODE),'hourly_replay_code_roster')
        for name,digest in code.items():
            require(hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,'hourly_replay_code_changed:'+name)
            require(read_input(db,digest,16000000)==(ROOT/name).read_bytes(),'hourly_replay_frozen_code_changed:'+name)
        for key,station,day,hour,cutoff,blob in db.execute('SELECT id,station,day,hour,cutoff,body FROM cases ORDER BY rowid'):
            row=json.loads(expanded(blob,300000));ids=row['input_ids'];at=row['cutoff_utc']
            require(row['id']==key and row['identity']==meta['identity'] and row['evaluation_mode']==meta['evaluation_mode'],'hourly_replay_case_identity')
            require((row['station'],row['local_date'],row['local_hour'],at)==(station,day,hour,cutoff),'hourly_replay_case_index')
            require(row['code_ids']==code,'hourly_replay_case_code')
            model_policy_raw=read_input(db,ids['model_policy'],100000);p=json.loads(model_policy_raw)
            collection_raw=read_input(db,ids['collection_policy'],100000)
            model_identity=fingerprint(dict(code={name:code[name] for name in MODEL_CODE},policy_sha256=hashlib.sha256(model_policy_raw).hexdigest()))
            identity=fingerprint(dict(code=code,model_identity=model_identity,collection_policy_sha256=hashlib.sha256(collection_raw).hexdigest(),mode=meta['evaluation_mode']))
            require(model_identity==row['model_identity']==meta['model_identity'] and identity==meta['identity'],'hourly_replay_policy_identity')
            generation=tuple(ids[name] for name in ['native','passport','pair','plan'])+(at,)
            if generation!=previous:
                prepared=prepare(*(read_input(db,ids[name],16000000) for name in ['native','passport','pair','plan']),p,at);previous=generation
            event=next(e for e in current_events(prepared['native'],at) if e['station']==station and e['local_date']==day and e['event_slug']==row['prediction']['event_slug'])
            require(phase_key(identity,event,at)==(key,hour),'hourly_replay_phase_key')
            entry=row['metar_entry'];product=decode(read_input(db,ids['metar'],500000),entry['receipt'],prepared['stations'],at,entry['station_ids'],entry['hours'])
            rule=dict(body_utf8=read_input(db,ids['rule'],2000000).decode(),receipt=row['prediction']['primary_rule_receipt'])
            actual=predict(prepared,event,product,rule,p,at)
            actual.update(model_identity=model_identity,policy_sha256=hashlib.sha256(model_policy_raw).hexdigest())
            actual['id']=fingerprint([model_identity,actual['station'],actual['local_date'],actual['event_slug'],at,
                actual['capture_generation_id'],actual['observation']['source_response_sha256'],actual['primary_rule_receipt']['sha256']])
            require(encoded(actual)==encoded(row['prediction']),'hourly_replay_prediction_changed:'+key)
            count+=1;contracts+=len(actual['contracts']);probabilities+=sum(len(c['probabilities']) for c in actual['contracts'])
            case_hashes[key]=hashlib.sha256(blob).hexdigest()
    return dict(status='ALL_STORED_PREDICTIONS_REPRODUCED',verified_at_utc=datetime.now(timezone.utc).isoformat(),
        identity=meta['identity'],model_identity=meta['model_identity'],evaluation_mode=meta['evaluation_mode'],
        cases=count,contracts=contracts,contract_probabilities=probabilities,case_blob_sha256=case_hashes,
        source_database_mode='read_only_transaction',network_requests=0,profit_verified=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--database',type=Path,required=True);parser.add_argument('--report',type=Path)
    args=parser.parse_args();result=replay(args.database)
    if args.report:args.report.write_bytes(encoded(result)+b'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='case_blob_sha256'},indent=2))
