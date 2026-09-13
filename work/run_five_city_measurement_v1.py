#!/usr/bin/env python3
"""Read existing observations and quotes; write an independent measurement journal."""
from pathlib import Path
import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import gzip
import hashlib
import json
import sqlite3
import sys
import time
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from core.five_city_measurement_v1 import STATIONS, encoded, digest, epoch, sample, probe, exit_probe, stats

def now(): return datetime.now(timezone.utc).isoformat()
def read(path,limit=16000000):
    if path.stat().st_size>limit: raise ValueError('input_size_limit:'+str(path))
    return path.read_bytes()
def write(path,obj):
    tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(encoded(obj)+'\n');tmp.replace(path)
def body(row): return json.loads(row[0])
def run(root,out):
    started=time.monotonic();out.mkdir(parents=True,exist_ok=True)
    with (out/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        policy=json.loads(read(root/'config/five_city_measurement_v1.json'))
        assert tuple(policy['stations'])==STATIONS and policy['live_orders_allowed'] is False and policy['decision_influence'] is False
        assert policy['budget_usd']==1 and policy['exit_horizons_seconds']==[900,3600] and policy['max_quote_age_seconds']==120
        identity=digest({p:hashlib.sha256(read(root/p)).hexdigest() for p in
            ['core/five_city_measurement_v1.py','work/run_five_city_measurement_v1.py','config/five_city_measurement_v1.json']})
        with sqlite3.connect(out/'journal.sqlite',timeout=2) as db:
            db.executescript('CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);'
                'CREATE TABLE IF NOT EXISTS samples(id TEXT PRIMARY KEY,at TEXT,station TEXT,body TEXT);'
                'CREATE TABLE IF NOT EXISTS observations(id TEXT PRIMARY KEY,station TEXT,body TEXT);'
                'CREATE TABLE IF NOT EXISTS probes(id TEXT PRIMARY KEY,station TEXT,ready REAL,body TEXT);'
                'CREATE TABLE IF NOT EXISTS outcomes(id TEXT PRIMARY KEY,body TEXT);'
                'CREATE INDEX IF NOT EXISTS sample_clock ON samples(at);')
            meta=dict(db.execute('SELECT key,value FROM meta'))
            assert not meta or meta['identity']==identity,'measurement_identity_changed_new_epoch_required'
            if not meta:
                meta=dict(identity=identity,activation=now(),cursor='')
                db.executemany('INSERT INTO meta VALUES(?,?)',meta.items());db.commit()
            cap=min(policy['max_database_mib'],128)*1048576;page=db.execute('PRAGMA page_size').fetchone()[0]
            assert db.execute('PRAGMA page_count').fetchone()[0]*page < cap*.85,'measurement_storage_full_no_deletion'
            db.execute('PRAGMA max_page_count='+str(cap//page))
            pilot=root/'outputs/five_city_observation_pilot_v1/journal.sqlite'
            with sqlite3.connect(pilot.resolve().as_uri()+'?mode=ro',uri=True,timeout=2) as source:
                # Only committed runs with their verified-ready record qualify.
                rows=source.execute('SELECT r.id,r.at,r.report,t.body FROM runs r JOIN timings t ON r.id=t.id WHERE r.at>? ORDER BY r.at LIMIT 100',(meta['cursor'],)).fetchall()
            imported=0
            for rid,at,blob,t in rows:
                report=json.loads(gzip.decompress(blob));timing=json.loads(t)
                assert tuple(report['stations'])==STATIONS and report['actual_orders_sent'] is False
                assert meta.get('pilot_identity',report['identity'])==report['identity'],'pilot_epoch_changed_measure_separately'
                if 'pilot_identity' not in meta:
                    meta['pilot_identity']=report['identity'];db.execute('INSERT INTO meta VALUES(?,?)',('pilot_identity',report['identity']))
                for row in report['rows']:
                    s=sample(row,report,timing);s.update(run_id=rid)
                    sid=digest([rid,s['station']])
                    db.execute('INSERT OR IGNORE INTO samples VALUES(?,?,?,?)',(sid,at,s['station'],encoded(s)))
                    if s['observation_key']:
                        first=db.execute('SELECT 1 FROM observations WHERE station=? LIMIT 1',(s['station'],)).fetchone() is None
                        observation=dict(s,first_observation_in_archive_left_censored=first,
                            first_recorded_receive_delay_seconds=None if first else (
                                epoch(s['received'])-epoch(s['observed']) if epoch(s['received']) is not None else None))
                        db.execute('INSERT OR IGNORE INTO observations VALUES(?,?,?)',(s['observation_key'],s['station'],encoded(observation)))
                    # Historical runs provide latency evidence only. Never reconstruct a past fill from today's book.
                    ready=epoch(s['ready'])
                    if ready and ready>=epoch(meta['activation']) and s['probabilities']:
                        token=max(s['probabilities'],key=s['probabilities'].get)
                        for side in ['YES','NO']:
                            p=dict(sample=s,yes_token=token,side=side,status='PENDING',entry=None,
                                reason='NO_POST_DECISION_BOOK_YET',quotes_considered=0,selection='model_favourite_bucket',
                                independent_probe=True,fees_verified=False,actual_orders_sent=False)
                            db.execute('INSERT OR IGNORE INTO probes VALUES(?,?,?,?)',(digest([sid,token,side]),s['station'],ready,encoded(p)))
                db.execute("UPDATE meta SET value=? WHERE key='cursor'",(at,));imported+=1
            clock=time.time();captured=now();raw=read(root/'outputs/atomic_probability_passport/latest.json');packet=json.loads(raw)
            events={(e['icao'],e['local_date'],e['event_slug']):e for e in packet.get('events',[]) if e.get('icao') in STATIONS}
            # Only the most recent two hours can still gain an entry or fixed-horizon exit.
            active=db.execute('SELECT id,body FROM probes WHERE ready>?',(clock-7800,)).fetchall()
            for pid,b in active:
                p=json.loads(b);s=p['sample'];ready=epoch(s['ready']);event=events.get((s['station'],s['day'],s['event']),{})
                ladder=event.get('market_ladder',[])
                yes=next((q for q in ladder if q.get('token_id')==p['yes_token'] and q.get('side')=='YES'),None)
                q=yes if p['side']=='YES' else next((q for q in ladder if yes and q.get('side')=='NO' and q.get('condition_id')==yes.get('condition_id') and q.get('condition_id')),None)
                if p['entry'] is None and p['status']=='PENDING':
                    if clock-ready>policy['entry_window_seconds']:
                        p['status']='EXPIRED_NO_ENTRY'
                    else:
                        result=probe(q,s['ready'],clock,policy['budget_usd']);p['reason']=result['status'];p['quotes_considered']+=1
                        if result['status']=='VISIBLE_DEPTH_ONLY':
                            p.update(entry=result,status='ENTRY_DEPTH_OBSERVED',token=q['token_id'],
                                     first_entry_detected_at=captured,entry_packet_sha256=hashlib.sha256(raw).hexdigest(),
                                     entry_quote=q,model_probability=(s['probabilities'][p['yes_token']] if p['side']=='YES' else 1-s['probabilities'][p['yes_token']]),ready_to_quote_seconds=epoch(q['received_at_utc'])-ready)
                if p['entry']:
                    for horizon in policy['exit_horizons_seconds']:
                        oid=digest([pid,horizon]);due=epoch(p['entry']['quote_received'])+horizon
                        if clock<due or db.execute('SELECT 1 FROM outcomes WHERE id=?',(oid,)).fetchone():continue
                        result=dict(status='WAITING_FRESH_EXIT_BOOK')
                        if q and q.get('token_id')==p.get('token') and due <= (epoch(q.get('received_at_utc')) or 0) <= due+300:
                            result=exit_probe(q,p['entry'],clock)
                            # The first eligible fixed-horizon snapshot, including missing depth, is final.
                            if result['status'] not in ['CLOCK_MISSING','FUTURE_CLOCK','BOOK_NOT_AFTER_DECISION','STALE_BOOK','FETCH_NOT_OK']:
                                result.update(probe_id=pid,station=s['station'],side=p['side'],horizon_seconds=horizon,
                                    horizon_lateness_seconds=epoch(q['received_at_utc'])-due,quote=q,measured_at=captured)
                                db.execute('INSERT INTO outcomes VALUES(?,?)',(oid,encoded(result)))
                        if clock>due+300 and not db.execute('SELECT 1 FROM outcomes WHERE id=?',(oid,)).fetchone():
                            db.execute('INSERT INTO outcomes VALUES(?,?)',(oid,encoded(dict(probe_id=pid,station=s['station'],side=p['side'],horizon_seconds=horizon,status='EXIT_WINDOW_MISSED',last_reason=result['status']))))
                db.execute('UPDATE probes SET body=? WHERE id=?',(encoded(p),pid))
            # Expire pending records missed during a prolonged outage instead of silently omitting them.
            for pid,b in db.execute('SELECT id,body FROM probes WHERE ready<=?',(clock-7800,)).fetchall():
                p=json.loads(b)
                if p['status']=='PENDING':p['status']='EXPIRED_NO_ENTRY';db.execute('UPDATE probes SET body=?',(encoded(p),pid))
                if p.get('entry'):
                    for h in policy['exit_horizons_seconds']:
                        db.execute('INSERT OR IGNORE INTO outcomes VALUES(?,?)',(digest([pid,h]),encoded(dict(probe_id=pid,station=p['sample']['station'],side=p['side'],horizon_seconds=h,status='EXIT_WINDOW_MISSED'))))
            db.commit()
            cutoff=datetime.fromtimestamp(clock-86400,timezone.utc).isoformat()
            samples=[body(x) for x in db.execute('SELECT body FROM samples WHERE at>=? ORDER BY at',(cutoff,))]
            observations=[body(x) for x in db.execute('SELECT body FROM observations')]
            probes=[body(x) for x in db.execute('SELECT body FROM probes WHERE ready>=?',(clock-86400,))]
            outcomes=[body(x) for x in db.execute('SELECT body FROM outcomes ORDER BY rowid DESC LIMIT 10000')]
            summary=[]
            for st in STATIONS:
                a=[s for s in samples if s['station']==st];o=[s for s in observations if s['station']==st and (epoch(s['ready']) or 0)>=clock-86400]
                pp=[p for p in probes if p['sample']['station']==st]
                summary.append(dict(station=st,runs=len(a),distinct_observation_versions=len(o),
                    observation_age_seconds=stats(s['observation_age_seconds'] for s in a),
                    first_recorded_receive_delay_seconds=stats(s['first_recorded_receive_delay_seconds'] for s in o),
                    receive_to_ready_seconds=stats(s['receive_to_ready_seconds'] for s in a),
                    model_available=sum(s['model_status']=='RESEARCH_RESPONSE_AVAILABLE' for s in a),
                    reasons=dict(Counter(s['model_reason'] for s in a if s['model_reason'])),
                    max_current_bias_effect_pp=stats(s['max_current_bias_effect_pp'] for s in a),
                    latest=a[-1] if a else None,probe_status=dict(Counter(p['status'] for p in pp)),
                    probe_reasons=dict(Counter(p['reason'] for p in pp)),
                    ready_to_entry_book_seconds=stats(p.get('ready_to_quote_seconds') for p in pp),
                    exit_status=dict(Counter(x['status'] for x in outcomes if x.get('station')==st))))
            result=dict(schema_version='five_city_measurement_report_v1',generated_at_utc=captured,identity=identity,
                activation_utc=meta['activation'],imported_runs=imported,measurement_window_hours=24,stations=summary,
                pilot_last_run_at=rows[-1][1] if rows else meta['cursor'],
                pilot_age_seconds=clock-epoch(rows[-1][1] if rows else meta['cursor']) if (rows or meta['cursor']) else None,
                safety=dict(actual_orders_sent=False,decision_influence=False,live_changed=False,risk_changed=False,telegram_changed=False),
                limitations=['Depth snapshots do not prove actual fills. Probes overlap and are not a portfolio.',
                    'Net PnL unavailable until exact fees and execution are verified.',
                    'Book must be newer than verified-ready; max age120s, entry window600s.',
                    'First observation per station in archive is left censored; new versions thereafter use first recorded receipt.',
                    'One unvalidated probability scenario; no fitted weights or causal weather-only attribution.',
                    'Exit at15/60min uses first eligible snapshot, including no depth; gaps>5min are censored.'],
                database_bytes=(out/'journal.sqlite').stat().st_size,wall_seconds=time.monotonic()-started,
                profit_verified=False,execution_verified=False)
            write(out/'latest.json',result)
            lines=['# Измерения пяти городов','',f'Срез: {captured}. Окно24ч. Реальных заявок нет.','',
                '| Станция | Запуски | Новые версии погоды | Первое получение p95, сек | Получение → готовность p95, сек | Модель |',
                '|---|---:|---:|---:|---:|---:|']
            for s in summary:
                fmt=lambda v:'—' if v is None else str(round(v,1))
                lines.append(f"| {s['station']} | {s['runs']} | {s['distinct_observation_versions']} | {fmt(s['first_recorded_receive_delay_seconds']['p95'])} | {fmt(s['receive_to_ready_seconds']['p95'])} | {s['model_available']}/{s['runs']} |")
            lines+=['','Для первого наблюдения каждой станции задержка обнаружения неизвестна до старта архива.',
                'Входы/выходы — независимые проверки видимой глубины; не сделки и не суммируемый портфель.',
                'Комиссии не подтверждены: чистый PnL не рассчитывается.']
            for s in summary:lines.append(f"\n{s['station']}: входы {s['probe_status']}; причины {s['probe_reasons']}; выходы {s['exit_status']}")
            (out/'latest.md').write_text('\n'.join(lines)+'\n')
            return result
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    print(encoded(run(a.root.resolve(),a.output.resolve())))
