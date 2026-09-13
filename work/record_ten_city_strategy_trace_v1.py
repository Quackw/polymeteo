"""Bounded causal receipts for the new ten-city strategy, not a trade executor."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def clock(value):
    try:
        at = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return at if at.tzinfo else None
    except ValueError:
        return None


def build(snapshot, scope, at):
    stations = scope.get('active_stations', [])
    if (len(stations) != 10 or len(set(stations)) != 10
            or scope.get('schema_version') != 'paper_city_scope_v1'
            or scope.get('live_orders_allowed') is not False):
        raise ValueError('INVALID_TEN_CITY_SCOPE')
    rows = []
    for station in stations:
        events = [e for e in snapshot.get('events', []) if e.get('icao') == station]
        if not events:
            rows.append(dict(station=station, event_slug=None, issues=['EVENT_MISSING'], snapshot=None))
        for event in events:
            issues = []
            captured = clock(event.get('captured_at_utc'))
            if captured is None or not 0 <= (at-captured).total_seconds() <= 180:
                issues.append('EVENT_CLOCK_STALE_OR_INVALID')
            if event.get('source_missing'):
                issues.append('UPSTREAM_SOURCE_GATE')
            distribution = event.get('final_bucket_probabilities') or {}
            if distribution.get('probability_target') != 'FINAL_BUCKET' or not distribution.get('rows'):
                issues.append('FINAL_PROBABILITIES_MISSING')
            if distribution.get('calibration_validated') is not True:
                issues.append('CALIBRATION_NOT_VALIDATED')
            roles = event.get('ladder_roles') or {}
            yes_roles = [r for r in roles.values() if isinstance(r, dict) and r.get('side') == 'YES']
            if not any(r.get('asks_top') and r.get('bids_top') for r in yes_roles):
                issues.append('NO_TWO_SIDED_YES_BOOK')
            # Presence of inputs is not a proof of admission or execution.
            issues.append('DEDICATED_EXECUTOR_NOT_CONNECTED_TO_THIS_TRACE')
            rows.append(dict(station=station, event_slug=event.get('event_slug'),
                local_date=event.get('local_date'), market_unit=event.get('market_unit'),
                capture_generation_id=event.get('capture_generation_id'),
                issues=issues, snapshot=event))
    return dict(schema_version='ten_city_strategy_trace_v1', received_at_utc=at.isoformat(),
        mode='INPUT_AND_GATE_OBSERVER', active_stations=stations,
        source_generated_at_utc=snapshot.get('generated_at_utc'),
        rows=rows, issue_counts=dict(Counter(i for r in rows for i in r['issues'])),
        positions_created=0, orders_sent=False, telegram_sent=False,
        admission_validated=False, profit_proven=False)


def bounded(path, limit):
    with path.open('rb') as stream:
        raw=stream.read(limit+1)
    if len(raw)>limit:
        raise ValueError('INPUT_TOO_LARGE:'+path.name)
    return raw


def run(root, output):
    output.mkdir(parents=True, exist_ok=True)
    with (output/'run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        raw=bounded(root/'outputs/atomic_probability_passport/latest.json',16*1024*1024)
        scope_raw=bounded(root/'config/paper_city_scope_v1.json',16384)
        policy_raw=bounded(root/'config/yes_no_strategy_policy_v1.json',100000)
        policy=json.loads(policy_raw)
        if policy.get('paper_only') is not True or policy.get('live_orders_allowed') is not False:
            raise ValueError('INVALID_PAPER_POLICY')
        at=datetime.now(timezone.utc)
        report=build(json.loads(raw),json.loads(scope_raw),at)
        code_hash=digest(Path(__file__).read_bytes())
        report.update(source_sha256=digest(raw), scope_sha256=digest(scope_raw),
                      policy_sha256=digest(policy_raw), code_sha256=code_hash,
                      source_scope=json.loads(scope_raw),strategy_policy=policy)
        key=digest((digest(raw)+digest(scope_raw)+digest(policy_raw)+code_hash).encode())
        body=gzip.compress(json.dumps(report,sort_keys=True).encode(),mtime=0)
        with sqlite3.connect(output/'receipts.sqlite',timeout=2) as db:
            db.execute('PRAGMA max_page_count=32768')
            db.execute('CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY,received TEXT,body BLOB)')
            exists=db.execute('SELECT received FROM receipts WHERE id=?',(key,)).fetchone()
            if exists:
                report['first_recorded_at_utc']=exists[0]
                report['new_receipt']=False
            else:
                db.execute('INSERT INTO receipts VALUES(?,?,?)',(key,at.isoformat(),body))
                report['first_recorded_at_utc']=at.isoformat()
                report['new_receipt']=True
            report['receipt_count']=db.execute('SELECT COUNT(*) FROM receipts').fetchone()[0]
        report['rows']=[{k:v for k,v in r.items() if k!='snapshot'} for r in report['rows']]
        report['receipt_id']=key
        incoming=output/'latest.incoming'
        incoming.write_text(json.dumps(report,indent=2))
        incoming.replace(output/'latest.json')
        print(json.dumps({k:report[k] for k in ['received_at_utc','receipt_count','new_receipt','issue_counts']}))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    run(args.root,args.output)
