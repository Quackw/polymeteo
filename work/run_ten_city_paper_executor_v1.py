"""Transactional, isolated paper executor driven by completed passport generations.

Calibration release ingestion is intentionally disconnected until independently
validated. The wallet runs, but research probabilities cannot create positions.
One public settlement GET at most; no orders or legacy portfolio consumers.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from work.run_ten_city_paper_admission_v1 import build, load
from core.ten_city_paper_wallet_v1 import initial, open_candidate, mark
from work.ten_city_settlement_probe_v1 import probe


def encode(value):
    return json.dumps(value,sort_keys=True,allow_nan=False).encode()


def transition(state,snapshot,report,at):
    # Marks continue outside the current admission scope. Missing books invalidate marks.
    for slug,p in list(state['positions'].items()):
        matches=[]
        for e in snapshot.get('events',[]):
            if e.get('event_slug')!=slug: continue
            for b in (e.get('ladder_roles') or {}).values():
                if isinstance(b,dict) and all(b.get(k)==p.get(k) for k in ('token_id','condition_id','side')):
                    matches.append(b)
        state=mark(state,slug,matches[0] if len(matches)==1 else None,at)
    actions=[]
    # Primary YES precedes secondary NO; a single event owns a single exposure.
    for c in report['rows']:
        if c['status']!='ADMITTED': continue
        state,result=open_candidate(state,c,at)
        actions.append(dict(event_slug=c['event_slug'],side=c['side'],result=result))
    return state,actions


def run(snapshot_path,scope_path,authority_path,output,at=None):
    at=at or datetime.now(timezone.utc);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    with (output/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        snapshot=load(snapshot_path);scope=load(scope_path);authority=load(authority_path)
        if (scope.get('schema_version')!='paper_city_scope_v1' or scope.get('live_orders_allowed') is not False
            or len(scope.get('active_stations',[]))!=10 or len(set(scope['active_stations']))!=10):
            raise ValueError('INVALID_TEN_CITY_SCOPE')
        report=build(snapshot,scope,authority,at)
        # Include code identity; receipts preserve exactly what was evaluated.
        code_files=[Path(__file__),Path(__file__).parents[1]/'core/ten_city_paper_admission_v1.py',
                    Path(__file__).parents[1]/'core/ten_city_paper_wallet_v1.py',
                    Path(__file__).with_name('run_ten_city_paper_admission_v1.py'),
                    Path(__file__).parents[1]/'core/final_bucket_no_shadow_v1.py',
                    Path(__file__).parents[1]/'core/event_source_authority_v1.py',
                    Path(__file__).parents[1]/'core/ten_city_paper_settlement_v1.py',
                    Path(__file__).with_name('ten_city_settlement_probe_v1.py')]
        code_hash=hashlib.sha256(b''.join(p.read_bytes() for p in code_files)).hexdigest()
        evidence=dict(snapshot=snapshot,scope=scope,authority=authority,code_hash=code_hash)
        key=hashlib.sha256(encode(evidence)).hexdigest()
        with sqlite3.connect(output/'paper.sqlite',timeout=2) as db:
            db.execute('PRAGMA max_page_count=32768')
            db.execute('CREATE TABLE IF NOT EXISTS wallet (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS generations (id TEXT PRIMARY KEY, received TEXT, evidence BLOB, report TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS settlement_evidence (id TEXT PRIMARY KEY, received TEXT, body BLOB)')
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT body FROM wallet WHERE id=1').fetchone()
            state=json.loads(row[0]) if row else initial()
            duplicate=db.execute('SELECT id FROM generations WHERE id=?',(key,)).fetchone() is not None
            if not duplicate:
                state,actions=transition(state,snapshot,report,at)
                report['actions']=actions
                db.execute('INSERT OR REPLACE INTO wallet VALUES(1,?)',(encode(state).decode(),))
                db.execute('INSERT INTO generations VALUES(?,?,?,?)',
                    (key,at.isoformat(),gzip.compress(encode(evidence),mtime=0),encode(report).decode()))
            else:
                # Never re-admit an earlier generation. Refresh mark freshness only.
                state,_=transition(state,snapshot,dict(rows=[]),at)
                db.execute('INSERT OR REPLACE INTO wallet VALUES(1,?)',(encode(state).decode(),))
            state,raw,receipt=probe(state,at)
            if raw is not None:
                db.execute('INSERT OR IGNORE INTO settlement_evidence VALUES(?,?,?)',
                    (hashlib.sha256(raw).hexdigest(),at.isoformat(),gzip.compress(raw,mtime=0)))
            db.execute('INSERT OR REPLACE INTO wallet VALUES(1,?)',(encode(state).decode(),))
            report.update(schema_version='ten_city_paper_executor_v1',mode='PAPER_CALIBRATION_BLOCKED',
                executor_connected=True,settlement_consumer_connected=True,calibration_release_connected=False,
                generation_sha256=key,duplicate_generation=duplicate,code_sha256=code_hash,
                wallet=state,positions_created=sum(x.get('result')=='OPENED_SCENARIO_PAPER' for x in report.get('actions',[])))
        tmp=output/'latest.json.tmp';tmp.write_bytes(encode(report));tmp.replace(output/'latest.json')
        return report


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('snapshot','scope','authority','output'):p.add_argument('--'+name,required=True,type=Path)
    a=p.parse_args();r=run(a.snapshot,a.scope,a.authority,a.output)
    print(json.dumps({k:r[k] for k in ('mode','evaluated_at_utc','admitted','positions_created','duplicate_generation','reasons')}))
