#!/usr/bin/env python3
"""Bounded append-only shadow journal; no broker/network or portfolio writes."""
import argparse,fcntl,hashlib,json,sqlite3,sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.final_bucket_no_shadow_v1 import evaluate


def run(snapshot,scope,output):
    output.mkdir(parents=True,exist_ok=True)
    with (output/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        raw=snapshot.read_bytes();sc=scope.read_bytes()
        result=evaluate(json.loads(raw),json.loads(sc),datetime.now(timezone.utc))
        result['input_sha256']=hashlib.sha256(raw).hexdigest();result['scope_sha256']=hashlib.sha256(sc).hexdigest()
        result['code_sha256']=hashlib.sha256((ROOT/'core/final_bucket_no_shadow_v1.py').read_bytes()+Path(__file__).read_bytes()).hexdigest()
        with sqlite3.connect(output/'journal.sqlite',timeout=2) as db:
            db.execute('PRAGMA max_page_count=65536')
            db.execute('CREATE TABLE IF NOT EXISTS observations(id TEXT PRIMARY KEY, at TEXT, body TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT)')
            old=dict(db.execute('SELECT k,v FROM meta'))
            if old and old.get('code')!=result['code_sha256']:raise ValueError('NEW_EXPERIMENT_EPOCH_REQUIRED')
            db.execute('INSERT OR IGNORE INTO meta VALUES(?,?)',('code',result['code_sha256']))
            inserted=0
            for r in result['rows']:
                # Immutable source snapshot identity. A repeat is not another opportunity.
                key=hashlib.sha256((result['input_sha256']+'|'+str(r['event_slug'])).encode()).hexdigest()
                before=db.total_changes
                db.execute('INSERT OR IGNORE INTO observations VALUES(?,?,?)',(key,result['generated_at_utc'],json.dumps(r,allow_nan=False)))
                inserted+=db.total_changes-before
            result['new_observations']=inserted
            result['total_observations']=db.execute('SELECT count(*) FROM observations').fetchone()[0]
        tmp=output/'latest.tmp';tmp.write_text(json.dumps(result,ensure_ascii=False,allow_nan=False));tmp.replace(output/'latest.json')
        print(json.dumps({'new_observations':inserted,'total_observations':result['total_observations'],'statuses':{s:sum(r['status']==s for r in result['rows']) for s in sorted({r['status'] for r in result['rows']})}}))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--snapshot',type=Path,required=True);p.add_argument('--scope',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();run(a.snapshot,a.scope,a.output)
