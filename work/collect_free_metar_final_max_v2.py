#!/usr/bin/env python3
"""Bounded prospective comparator. No network, order intents, fitting or backfill."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import gzip
import json
from pathlib import Path
import sqlite3
import sys
import time

ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from core.free_market_model_v2 import fingerprint, utc
from core.free_metar_final_max_v2 import predict, policy_check
from core.free_metar_calibration_v1 import score
from core.free_metar_outcome_score_v1 import case_losses, scoreboard
from core.native_outcome_score_v1 import require, resolved_event
from work.fit_free_metar_calibration_v1 import CODE as BASE_CODE
from work.run_free_metar_outcome_score_v1 import signature
from work.run_native_outcome_score_v1 import bounded, encoded, expand, sha

CODE = tuple(sorted(set(BASE_CODE) | {'core/free_metar_final_max_v2.py', 'work/collect_free_metar_final_max_v2.py'}))


def now(): return datetime.now(timezone.utc).isoformat()


def source_row(db, record, source_policy):
    key, slug, day, cutoff, index, blob, sig = record
    require(signature(key, day, cutoff, index, blob) == sig, 'final_max_source_signature')
    row = json.loads(expand(blob, source_policy['max_case_bytes'])); ix = json.loads(index)
    require((row['id'], row['station'], row['local_date'], row['local_hour'], row['cutoff_utc']) ==
        (key, ix['station'], day, ix['hour'], cutoff), 'final_max_source_index')
    require(ix['cutoff'] == cutoff and ix['day'] == day and row['prediction']['event_slug'] == slug, 'final_max_source_event')
    digest = row['input_ids']['model_policy']
    raw = expand(db.execute('SELECT body FROM inputs WHERE sha=?', (digest,)).fetchone()[0], 100000)
    require(sha(raw) == digest, 'final_max_source_model_policy_hash')
    return row, json.loads(raw)


def metric(row, prediction, final, at, source_policy):
    require(utc(prediction['generated_at_utc']) < utc(final['label_known_by_utc']) <= utc(at), 'final_max_label_not_future_to_prediction')
    original = case_losses(row, final, at, source_policy)
    tokens = [c['token_id'] for c in prediction['contracts']]
    winner = tokens.index(final['winning_yes_token'])
    losses = {}
    for name, values in prediction['vectors'].items():
        result = score(values, winner); cumulative = rps = 0.
        for i, val in enumerate(values[:-1]):
            cumulative += val; rps += (cumulative - int(winner <= i))**2
        result.update(mean_binary_brier=result['multiclass_brier']/len(values), ranked_probability_score=rps/(len(values)-1))
        losses[name] = result
    require(abs(losses['original_decayed_current_bias']['multiclass_brier'] - original['losses']['decayed_current_bias']['multiclass_brier']) < 1e-10, 'final_max_original_score_changed')
    return dict(original, losses=losses, decision_at_utc=prediction['generated_at_utc'],
        comparison_source_at_utc=prediction['source_prediction_at_utc'], rejections={})


def run(root, output):
    started = time.monotonic(); root = root.resolve(); output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    p_raw = bounded(root/'config/free_metar_final_max_v2.json', 100000); p = json.loads(p_raw); policy_check(p)
    cp_raw = bounded(root/'config/free_metar_calibration_v1.json', 100000); cp = json.loads(cp_raw)
    code = {f:sha(bounded(root/f, 1000000)) for f in CODE}
    identity = fingerprint(dict(code=code, policy_sha256=sha(p_raw), source_binding_sha256=sha(cp_raw)))
    source = root/'outputs/free_metar_outcome_score_v1/evidence.sqlite'
    require(source.resolve() != (output/'evidence.sqlite').resolve(), 'final_max_output_aliases_source')
    require(source.stat().st_size <= 268435456, 'final_max_source_size')
    def guard(): require(time.monotonic()-started < p['max_wall_seconds'], 'final_max_wall_budget')
    with (output/'run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        with sqlite3.connect(source.resolve().as_uri()+'?mode=ro', uri=True, timeout=.5) as src, sqlite3.connect(output/'evidence.sqlite', timeout=.5) as db:
            src.execute('PRAGMA query_only=ON'); src.execute('BEGIN')
            sm = dict(src.execute('SELECT key,value FROM meta')); sp = json.loads(sm['policy'])
            require(sm['identity'] == cp['source_score_identity'] and sm['evaluation_mode'] == 'prospective_hourly_score_collection', 'final_max_source_identity')
            require(fingerprint(dict(code=json.loads(sm['code']), policy_sha256=sm['policy_sha256'], mode=sm['evaluation_mode'])) == sm['identity'], 'final_max_source_recipe')
            require(all(code.get(f) == h for f,h in json.loads(sm['code']).items()), 'final_max_source_code_changed')
            require(sp['source_collection_identity'] == cp['source_collection_identity'] and sp['source_model_identity'] == cp['source_model_identity'], 'final_max_source_binding')
            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if tables:
                require('meta' in tables, 'final_max_foreign_database')
                require(dict(db.execute('SELECT key,value FROM meta'))['identity'] == identity, 'final_max_recipe_changed_new_epoch_required')
            else:
                db.executescript('''CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                  CREATE TABLE predictions(id TEXT PRIMARY KEY,slug TEXT NOT NULL,source_signature TEXT NOT NULL,generated TEXT NOT NULL,sha TEXT NOT NULL,body BLOB NOT NULL);
                  CREATE TABLE scores(id TEXT PRIMARY KEY,final_signature TEXT NOT NULL,sha TEXT NOT NULL,body TEXT NOT NULL);
                  CREATE TABLE outcomes(slug TEXT PRIMARY KEY,sha TEXT NOT NULL,receipt TEXT NOT NULL,body BLOB NOT NULL);
                  CREATE TABLE rejections(id TEXT PRIMARY KEY,at TEXT NOT NULL,reason TEXT NOT NULL);''')
                # Existing historical cases are intentionally never relabelled prospective.
                values=dict(identity=identity,epoch=now(),cursor=str(src.execute('SELECT COALESCE(MAX(rowid),0) FROM cases').fetchone()[0]),
                    code=encoded(code).decode(),policy=encoded(p).decode(),source_binding=encoded(cp).decode())
                db.executemany('INSERT INTO meta VALUES(?,?)', values.items()); db.commit()
            meta=dict(db.execute('SELECT key,value FROM meta')); epoch=meta['epoch']; at=now()
            pages=p['max_database_mib']*1048576//db.execute('PRAGMA page_size').fetchone()[0]
            db.execute('PRAGMA max_page_count='+str(pages))
            conflicts={r[0] for r in src.execute('SELECT id FROM case_conflicts')}
            quarantine={r[0] for r in src.execute('SELECT slug FROM quarantines')}
            count=db.execute('SELECT COUNT(*) FROM predictions').fetchone()[0]; added=0; rejected=Counter()
            query='SELECT rowid,id,slug,day,decision,input_ids,body,source_signature FROM cases WHERE rowid>? ORDER BY rowid LIMIT ?'
            for seq,*record in src.execute(query,(int(meta['cursor']),p['max_cases_per_run'])):
                guard(); key,slug,day,cutoff,_,_,sig=record
                if count >= p['max_stored_cases']: break
                try:
                    require(key not in conflicts and slug not in quarantine, 'final_max_source_quarantined')
                    require(utc(cutoff) >= utc(epoch), 'final_max_before_epoch')
                    require(src.execute('SELECT 1 FROM finals WHERE slug=?',(slug,)).fetchone() is None, 'final_max_outcome_already_known')
                    row,mp=source_row(src, record, sp)
                    generated=now(); prediction=predict(row,p,cp,mp,generated)
                    raw=encoded(dict(source_row=row,prediction=prediction))
                    require(len(raw) <= 500000, 'final_max_case_size')
                    db.execute('INSERT INTO predictions VALUES(?,?,?,?,?,?)',(key,slug,sig,generated,sha(raw),gzip.compress(raw,mtime=0)))
                    count+=1;added+=1
                except (ValueError,KeyError,TypeError) as exc:
                    reason=str(exc);rejected[reason]+=1
                    db.execute('INSERT OR IGNORE INTO rejections VALUES(?,?,?)',(key,now(),reason))
                db.execute("UPDATE meta SET value=? WHERE key='cursor'",(str(seq),));db.commit()
            scored=0;score_errors=[]; attempted_scores=0
            pending=db.execute('SELECT id,slug,source_signature FROM predictions WHERE id NOT IN (SELECT id FROM scores) ORDER BY generated').fetchall()
            for key,slug,sig in pending:
                guard()
                if attempted_scores >= p['max_cases_per_run']:break
                if key in conflicts or slug in quarantine:continue
                final_row=src.execute('SELECT signature,body FROM finals WHERE slug=?',(slug,)).fetchone()
                if not final_row:continue
                attempted_scores+=1
                try:
                    digest,blob=db.execute('SELECT sha,body FROM predictions WHERE id=?',(key,)).fetchone()
                    record=src.execute('SELECT id,slug,day,decision,input_ids,body,source_signature FROM cases WHERE id=?',(key,)).fetchone()
                    require(record is not None and record[-1]==sig,'final_max_source_revised')
                    original,_=source_row(src,record,sp)
                    raw=expand(blob,500000);require(sha(raw)==digest,'final_max_saved_prediction_hash')
                    saved=json.loads(raw);require(saved['source_row']==original,'final_max_saved_source_changed')
                    pred=saved['prediction']; require(pred['prediction_sha256']==fingerprint({k:v for k,v in pred.items() if k!='prediction_sha256'}),'final_max_prediction_hash')
                    stored=json.loads(final_row[1]); receipt=stored['receipt']
                    fraw=expand(src.execute('SELECT body FROM inputs WHERE sha=?',(stored['raw_gamma_sha256'],)).fetchone()[0],sp['max_http_response_bytes'])
                    final=resolved_event(fraw,receipt,slug,now(),stored['local_date'])
                    require(final==stored and final_row[0]==final['outcome_signature'],'final_max_final_replay')
                    result=metric(original,pred,final,now(),sp);mraw=encoded(result)
                    db.execute('INSERT INTO outcomes VALUES(?,?,?,?) ON CONFLICT(slug) DO NOTHING',(slug,sha(fraw),encoded(receipt).decode(),gzip.compress(fraw,mtime=0)))
                    db.execute('INSERT INTO scores VALUES(?,?,?,?)',(key,final['outcome_signature'],sha(mraw),mraw.decode()));db.commit();scored+=1
                except (ValueError,KeyError,TypeError) as exc:score_errors.append(dict(id=key,reason=str(exc)))
            metrics=[];invalid=[]
            for key,slug,sig,final_sig,digest,body in db.execute('SELECT p.id,p.slug,p.source_signature,s.final_signature,s.sha,s.body FROM scores s JOIN predictions p ON p.id=s.id'):
                guard()
                current=src.execute('SELECT source_signature FROM cases WHERE id=?',(key,)).fetchone()
                current_final=src.execute('SELECT signature FROM finals WHERE slug=?',(slug,)).fetchone()
                if key in conflicts or slug in quarantine or current!=(sig,) or current_final!=(final_sig,):invalid.append(key);continue
                require(sha(body.encode())==digest,'final_max_score_hash');metrics.append(json.loads(body))
            result=dict(schema_version='free_metar_final_max_collection_v2',status='OK' if not score_errors and not invalid else 'PARTIAL',identity=identity,
                epoch=epoch,generated_at_utc=now(),source_identity=sm['identity'],new_predictions=added,total_predictions=count,
                source_latest_prediction_utc=src.execute('SELECT MAX(decision) FROM cases').fetchone()[0],
                new_scores=scored,scored_predictions=len(metrics),invalid_score_ids=invalid,score_errors=score_errors,
                new_rejections=dict(rejected),rejections=dict(db.execute('SELECT reason,COUNT(*) FROM rejections GROUP BY reason')),
                pending_predictions=count-db.execute('SELECT COUNT(*) FROM scores').fetchone()[0],
                capacity_reached=count>=p['max_stored_cases'],scoreboard=scoreboard(metrics,now()),network_requests=0,
                evaluated_selection='all eligible hourly forecasts independent of trade intents or fills',
                actual_orders_sent=False,decision_influence=False,economic_eligible=False,promotion_allowed=False,
                source_gap_status='UNVALIDATED_SENSITIVITY_SCENARIOS',profit_verified=False,wall_seconds=time.monotonic()-started)
            temp=output/'latest.json.incoming';temp.write_bytes(encoded(result)+b'\n');temp.replace(output/'latest.json')
            return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,default=ROOT);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();result=run(args.root,args.output)
    print(json.dumps({k:v for k,v in result.items() if k!='scoreboard'},indent=2))
