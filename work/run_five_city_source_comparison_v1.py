#!/usr/bin/env python3
"""Read-only source comparison from existing immutable pilot receipts. No HTTP."""
import argparse
from datetime import datetime, timezone
import fcntl
import gzip
import hashlib
import json
import math
from pathlib import Path
import sqlite3

STATIONS = ('WSSS', 'EFHK', 'EHAM', 'LTFM', 'HKO')


def utc(s):
    d = datetime.fromisoformat(s.replace('Z', '+00:00'))
    if d.tzinfo is None:
        raise ValueError('timezone_required')
    return d.astimezone(timezone.utc)


def encoded(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()


def digest(x):
    return hashlib.sha256(x).hexdigest()


def point(row, city, cutoff):
    value = float(row['temperature_c'])
    observed = utc(row['observed_at_utc'])
    received = utc(row['received_at_utc'])
    if not (math.isfinite(value) and -90 <= value <= 65 and observed <= received <= utc(cutoff)):
        raise ValueError('invalid_temperature_or_clock')
    return dict(city=city, source=row['source'], station=row['station'],
                observed=observed.isoformat(), received=received.isoformat(), value=value,
                role=row.get('role'), settlement_authority=False,
                observation_to_receipt_seconds=(received-observed).total_seconds())


def init(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT);
    CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,at TEXT,ready TEXT,body BLOB);
    CREATE TABLE IF NOT EXISTS points(id TEXT PRIMARY KEY,city TEXT,source TEXT,station TEXT,
       observed TEXT,received TEXT,value REAL,run_id TEXT,classification TEXT,body TEXT);
    CREATE INDEX IF NOT EXISTS point_stream ON points(city,source,station,observed);
    CREATE TABLE IF NOT EXISTS links(run_id TEXT PRIMARY KEY,ready TEXT,body BLOB);
    ''')


def ingest(db, rid, at, ready, report):
    if db.execute('SELECT 1 FROM runs WHERE id=?', (rid,)).fetchone():
        return False
    stream_previous = {}
    result = dict(source_run_id=rid, cutoff=at, original_model_ready=ready,
                  pairs=[], errors=[], source_health=report.get('source_health'),
                  source_report_sha256=digest(encoded(report)), decision_influence=False)
    for r in report['rows']:
        city = r['station']
        if city not in STATIONS:
            raise ValueError('unexpected_city')
        points = []
        for raw in [r.get('current')] + r.get('context', []):
            if not raw or 'temperature_c' not in raw:
                continue
            try:
                p = point(raw, city, at)
            except (ValueError, KeyError, TypeError) as e:
                result['errors'].append(dict(city=city, reason=str(e)))
                continue
            pid = digest(encoded([city, p['source'], p['station'], p['observed'], p['value']]))
            stream = (city, p['source'], p['station'])
            if stream not in stream_previous:
                stream_previous[stream] = db.execute('SELECT observed FROM points WHERE city=? AND source=? AND station=? ORDER BY observed DESC LIMIT 1', stream).fetchone()
            previous = stream_previous[stream]
            correction = db.execute('SELECT 1 FROM points WHERE city=? AND source=? AND station=? AND observed=? AND value<>?',
                                    (city, p['source'], p['station'], p['observed'], p['value'])).fetchone()
            category = ('FIRST_SAMPLE_LEFT_CENSORED' if previous is None else
                        'REVISION_NOT_NEW_OBSERVATION' if correction else
                        'BACKFILL_NOT_NEW_OBSERVATION' if utc(p['observed']) <= utc(previous[0]) else
                        'NEW_OBSERVATION_FIRST_RECEIPT')
            db.execute('INSERT OR IGNORE INTO points VALUES(?,?,?,?,?,?,?,?,?,?)',
                       (pid, city, p['source'], p['station'], p['observed'], p['received'], p['value'], rid, category, encoded(p).decode()))
            p['first_received_at_utc'], p['classification'] = db.execute('SELECT received,classification FROM points WHERE id=?', (pid,)).fetchone()
            p['age_at_cutoff_seconds'] = (utc(at)-utc(p['observed'])).total_seconds()
            points.append(p)
        latest = {}
        for p in points:
            stream = (p['source'], p['station'])
            if stream not in latest or utc(p['observed']) > utc(latest[stream]['observed']):
                latest[stream] = p
        points = list(latest.values())
        main = next((p for p in points if p['source'] in ('noaa_awc_metar', 'hko_regional_1min_mean')), None)
        for p in points:
            if p is main:
                continue
            result['pairs'].append(dict(city=city, local_date=r['local_date'], context=p, airport=main,
                temperature_difference_c=p['value']-main['value'] if main else None,
                observation_time_difference_seconds=(utc(p['observed'])-utc(main['observed'])).total_seconds() if main else None,
                comparison_is_same_instrument=False, lead_over_market_proven=False,
                context_used_by_current_model=False))
    db.execute('INSERT INTO runs VALUES(?,?,?,?)', (rid, at, ready, gzip.compress(encoded(result), mtime=0)))
    return True


def stats(values):
    v = sorted(values)
    if not v:
        return dict(n=0, p50=None, p95=None)
    return dict(n=len(v), p50=v[math.ceil(.5*len(v))-1], p95=v[math.ceil(.95*len(v))-1])


def run(root, out, limit=100):
    out.mkdir(parents=True, exist_ok=True)
    with (out/'run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        srcpath = (root/'outputs/five_city_observation_pilot_v1/journal.sqlite').resolve()
        with sqlite3.connect(srcpath.as_uri()+'?mode=ro', uri=True, timeout=2) as src, sqlite3.connect(out/'journal.sqlite', timeout=2) as db:
            init(db)
            identity = digest(Path(__file__).read_bytes())
            source_identity = dict(src.execute('SELECT key,value FROM meta'))['identity']
            meta = dict(db.execute('SELECT k,v FROM meta'))
            if meta and (meta['identity'] != identity or meta['source_identity'] != source_identity):
                raise ValueError('identity_changed_new_epoch_required')
            if not meta:
                db.executemany('INSERT INTO meta VALUES(?,?)', dict(identity=identity, source_identity=source_identity,
                    activation=datetime.now(timezone.utc).isoformat(), cursor='').items())
                meta = dict(db.execute('SELECT k,v FROM meta'))
            size = db.execute('PRAGMA page_size').fetchone()[0]
            if db.execute('PRAGMA page_count').fetchone()[0]*size > 128*1048576*.85:
                raise ValueError('storage_budget_stop_without_deleting_history')
            db.execute('PRAGMA max_page_count='+str(128*1048576//size))
            originals = src.execute('SELECT r.id,r.at,r.report,t.body FROM runs r JOIN timings t ON t.id=r.id WHERE r.at>? ORDER BY r.at LIMIT ?',
                                    (meta['cursor'], min(100, max(1,limit)))).fetchall()
            for rid, at, blob, timing in originals:
                report = json.loads(gzip.decompress(blob))
                if report['identity'] != source_identity:
                    raise ValueError('source_report_identity_mismatch')
                ready = json.loads(timing)['verified_ready_at_utc']
                if utc(ready) < utc(at):
                    raise ValueError('source_ready_before_cutoff')
                ingest(db, rid, at, ready, report)
                db.execute("UPDATE meta SET v=? WHERE k='cursor'", (at,))
            v2path = (root/'outputs/five_city_pilot_v2/journal.sqlite').resolve()
            if v2path.exists():
                with sqlite3.connect(v2path.as_uri()+'?mode=ro', uri=True, timeout=2) as v2:
                    missing = db.execute('SELECT id FROM runs WHERE id NOT IN (SELECT run_id FROM links) ORDER BY at LIMIT 100').fetchall()
                    for rid, in missing:
                        match = v2.execute('SELECT ready_at,body FROM runs WHERE id=?', (rid,)).fetchone()
                        if match:
                            p = json.loads(gzip.decompress(match[1]))
                            if p['source_run_id'] != rid:
                                raise ValueError('v2_source_id_mismatch')
                            compact = {k:p[k] for k in ('identity', 'source_run_id', 'original_ready_utc', 'v2_ready_utc', 'mode')}
                            compact['original_v2_report_sha256'] = digest(gzip.decompress(match[1]))
                            db.execute('INSERT INTO links VALUES(?,?,?)', (rid, match[0], gzip.compress(encoded(compact), mtime=0)))
            db.commit()
            summary = []
            for city, source, station in db.execute('SELECT DISTINCT city,source,station FROM points ORDER BY city,source'):
                pp = db.execute('SELECT observed,received,classification,value FROM points WHERE city=? AND source=? AND station=? ORDER BY observed',
                                (city, source, station)).fetchall()
                lat = [(utc(received)-utc(observed)).total_seconds() for observed, received, c, v in pp if c=='NEW_OBSERVATION_FIRST_RECEIPT']
                summary.append(dict(city=city, source=source, station=station, unique_versions=len(pp),
                    first_receipt_delay_seconds=stats(lat), latest_observed=pp[-1][0], latest_value=pp[-1][3],
                    new_observation_count=len(lat), other_versions_excluded_from_delay=len(pp)-len(lat)))
            delays = []
            for rid, at, ready, body in db.execute('SELECT r.id,r.at,l.ready,l.body FROM runs r JOIN links l ON r.id=l.run_id'):
                v = json.loads(gzip.decompress(body))
                if v['mode'] == 'FORWARD_SHADOW_NO_ENTRY':
                    delays.append((utc(ready)-utc(v['original_ready_utc'])).total_seconds())
            last = db.execute('SELECT body FROM runs ORDER BY at DESC LIMIT 1').fetchone()
            report = dict(generated_at_utc=datetime.now(timezone.utc).isoformat(), identity=identity,
                source_identity=source_identity, processed_this_run=len(originals), summary=summary,
                source_runs=db.execute('SELECT count(*) FROM runs').fetchone()[0],
                model_links=db.execute('SELECT count(*) FROM links').fetchone()[0],
                source_to_v2_ready_seconds=stats(delays), last=json.loads(gzip.decompress(last[0])) if last else None,
                source_latest_at=src.execute('SELECT max(at) FROM runs').fetchone()[0],
                processed_through=db.execute("SELECT v FROM meta WHERE k='cursor'").fetchone()[0],
                knmi_status='BLOCKED_SHARED_KEY_HTTP_429_NOT_COLLECTING',
                ablation_status='NOT_IMPLEMENTED_CONTEXT_SOURCES_NOT_YET_MODEL_INPUTS',
                interpretation='Receipt delays are pilot first sightings, not provider publication times; distinct instruments are not duplicate delivery channels.',
                error_score_path='outputs/five_city_error_score_v1/latest.json',
                http_requests_made=0, actual_orders_sent=False, decision_influence=False)
            tmp=out/'latest.tmp';tmp.write_bytes(encoded(report));tmp.replace(out/'latest.json')
            lines = ['# Сравнение источников пяти городов', '', 'Первое получение в нашем пилоте; это не время публикации поставщиком.', '', '| Город | Источник | Новые наблюдения | Задержка p50, мин | Задержка p95, мин |', '|---|---|---:|---:|---:|']
            for s in summary:
                d=s['first_receipt_delay_seconds']; fmt=lambda x: '—' if x is None else f'{x/60:.1f}'
                lines.append(f"| {s['city']} | {s['source']} / {s['station']} | {d['n']} | {fmt(d['p50'])} | {fmt(d['p95'])} |")
            lines += ['', 'Разные приборы не приравниваются к расчётной станции. Польза для точности ещё не измерена.', 'KNMI: общий ключ вернул HTTP 429, регулярный сбор не включён.']
            tmp=out/'latest.md.tmp';tmp.write_text('\n'.join(lines)+'\n');tmp.replace(out/'latest.md')
            return report


if __name__ == '__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--output',type=Path,required=True);p.add_argument('--limit',type=int,default=100)
    a=p.parse_args(); print(json.dumps(run(a.root,a.output,a.limit),ensure_ascii=False))
