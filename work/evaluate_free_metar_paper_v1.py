#!/usr/bin/env python3
"""Offline, read-only paired evaluation of a consistent paper journal snapshot.

No weather request, order, source-ledger write or entry-balance update. The
existing frozen replayer verifies original decisions before cashflow analysis.
"""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import sqlite3
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.free_market_model_v2 import fingerprint, utc
from core.free_metar_paper_evaluation_v1 import evaluate_row, scoreboard
from core.free_paper_strategies_v2 import require
from work.replay_free_metar_paper_v1 import replay
from work.run_free_metar_paper_v1 import (CODE as PAPER_CODE, bounded, encoded, expand,
    merged, portfolios, read_source, sha, stored)

CODE = tuple(sorted(set(PAPER_CODE) | {'work/replay_free_metar_paper_v1.py',
    'core/free_metar_paper_evaluation_v1.py', 'work/evaluate_free_metar_paper_v1.py'}))
MAX_DATABASE_BYTES = 64*1024*1024
MAX_DECISIONS = 3000


def standalone_database(path):
    require(not any(Path(str(path)+suffix).exists() for suffix in ('-wal', '-shm', '-journal')),
        'evaluation_requires_standalone_database_snapshot')


def readonly(stack, path):
    db = stack.enter_context(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=.5))
    db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
    return db


def evaluate(paper_database, paper_report, source_database, source_report, output, at):
    utc(at)
    started = time.monotonic()
    output.mkdir(parents=True, exist_ok=False)
    paths = dict(paper_database=paper_database, paper_report=paper_report,
        source_database=source_database, source_report=source_report)
    for path in [paper_database, source_database]:standalone_database(path)
    inputs = {k:dict(path=str(v.resolve()), bytes=v.stat().st_size,
        sha256=sha(bounded(v, MAX_DATABASE_BYTES))) for k,v in paths.items()}
    code = {name:sha((ROOT/name).read_bytes()) for name in CODE}
    identity = fingerprint(dict(code=code, max_decisions=MAX_DECISIONS,
        max_database_bytes=MAX_DATABASE_BYTES, recipe='paired_paper_evaluation_v1'))
    with ExitStack() as stack:
        db = readonly(stack, paper_database)
        require(db.execute('SELECT COUNT(*) FROM decisions').fetchone()[0] <= MAX_DECISIONS, 'evaluation_offline_work_limit')
        meta = dict(db.execute('SELECT key,value FROM meta'));p = json.loads(meta['policy'])
        mode = meta['mode'];require(mode in {'prospective_hourly_paper', 'offline_recorded_inputs'}, 'evaluation_paper_mode')
        original_policy = (ROOT/'config/free_metar_paper_v1.json').read_bytes()
        require(meta['policy_sha256'] == sha(original_policy) and json.loads(original_policy) == p, 'evaluation_paper_policy_changed')
        require(json.loads(meta['code']) == {name:code[name] for name in PAPER_CODE}, 'evaluation_paper_code_changed')
        require(meta['identity'] == fingerprint(dict(code=json.loads(meta['code']),
            policy_sha256=meta['policy_sha256'], mode=mode)), 'evaluation_paper_identity')
        if mode == 'prospective_hourly_paper':require(utc(meta['epoch']) <= utc(at), 'evaluation_before_paper_epoch')
        saved_report = json.loads(paper_report.read_bytes())
        require(saved_report['identity'] == meta['identity'] and utc(saved_report['generated_at_utc']) <= utc(at), 'evaluation_paper_report_binding')
        decisions = stored(db, 'decisions');attempts = stored(db, 'attempts');closed = stored(db, 'closed')
        require(set(attempts) <= set(decisions) and set(closed) <= set(attempts), 'evaluation_orphan_record')
        forecasts = {};known = {}
        for key,sig,index,blob in db.execute('SELECT * FROM forecasts'):
            forecasts[key] = json.loads(expand(blob, p['max_case_bytes']))
            known[key] = (sig,index,sha(blob))
        # The old producer may have failed after saving decisions. Rebuild a
        # verification view from a state it actually archived, without adding
        # today's outcomes to the original database or its entry balances.
        state_sha = saved_report.get('source_state_sha256')
        if state_sha is None and decisions:
            last = max(decisions.values(), key=lambda d:utc(d['decision_at_utc']))
            state_sha = last['eligibility_context']['source_state_sha256']
        require(state_sha is not None, 'evaluation_no_saved_source_state')
        state_blob = db.execute('SELECT body FROM inputs WHERE sha=?', (state_sha,)).fetchone()
        require(state_blob is not None, 'evaluation_saved_state_missing')
        state_raw = expand(state_blob[0], 16000000);require(sha(state_raw)==state_sha, 'evaluation_saved_state_changed')
        state = json.loads(state_raw);state['finals'] = {s:dict(outcome_signature=v) for s,v in state['finals'].items()}
        verification = dict(identity=meta['identity'], evaluation_mode=mode, code_identity=json.loads(meta['code']),
            policy_sha256=meta['policy_sha256'], generated_at_utc=at, source_state_sha256=state_sha,
            portfolios=portfolios(merged(db,state,at),p), reconstructed_integrity_view=True)
        verification_path = output/'integrity_view.json';verification_path.write_bytes(encoded(verification)+b'\n')
        replay_result = replay(paper_database, verification_path)
        (output/'replay.json').write_bytes(encoded(replay_result)+b'\n')
        source = read_source(source_database, source_report, p, at, known)
        source['gamma'] = {s:json.loads(raw) for s,raw in source['raw_finals'].items()}
        rows = [evaluate_row(d, attempts.get(key), closed.get(key), forecasts[d['forecast_case_id']], source, at)
            for key,d in sorted(decisions.items())]
        result = scoreboard(rows, at)
    # CLI is for immutable copies. Reject a file changing during any of the
    # independent read-only snapshots, including a concurrently running writer.
    for path in [paper_database, source_database]:standalone_database(path)
    for key,path in paths.items():require(sha(bounded(path, MAX_DATABASE_BYTES))==inputs[key]['sha256'], 'evaluation_input_changed_during_read:'+key)
    for name,digest in code.items():require(sha((ROOT/name).read_bytes())==digest, 'evaluation_code_changed_during_run')
    result.update(evaluation_identity=identity, code_identity=code, inputs=inputs,
        source_paper_identity=meta['identity'], source_paper_mode=mode,
        evaluation_mode='offline_frozen_paper_journal_evaluation',
        source_outcome_report_at_utc=source['source_generated_at_utc'],
        original_paper_report_at_utc=saved_report['generated_at_utc'],
        original_paper_report_status=saved_report['status'],
        integrity_replay=replay_result, source_quarantines=len(source['quarantines']),
        changed_forecasts=len(source['changed']), network_requests=0, source_files_changed=False,
        original_execution_cash_changed=False, actual_orders_sent=False,
        wall_seconds=time.monotonic()-started, status='OK')
    (output/'rows.json').write_bytes(encoded(rows)+b'\n')
    result['rows_sha256']=sha((output/'rows.json').read_bytes())
    (output/'report.json').write_bytes(encoded(result)+b'\n')
    return result


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['paper-database', 'paper-report', 'source-database', 'source-report', 'output']:
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--as-of', required=True)
    args=parser.parse_args()
    result=evaluate(args.paper_database,args.paper_report,args.source_database,args.source_report,args.output,args.as_of)
    print(json.dumps({k:result[k] for k in ['status','evaluation_identity','decisions','distinct_contexts',
        'assessment_counts','evaluated_positions_missing_from_original_ledger','integrity_replay','wall_seconds']}, indent=2))
