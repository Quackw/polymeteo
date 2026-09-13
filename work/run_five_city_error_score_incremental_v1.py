#!/usr/bin/env python3
"""Append-only forecast copies/label revisions. Existing collectors own final targets."""
from pathlib import Path
import argparse,fcntl,gzip,hashlib,json,sqlite3,sys
from datetime import datetime,timezone
from collections import Counter,defaultdict
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.five_city_error_score_v1 import evaluate,ZONES
from core.native_outcome_score_v1 import resolved_event
from work.run_native_outcome_score_v1 import expand

CASE_HASHES={}

def now():return datetime.now(timezone.utc).isoformat()
def enc(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def read(path,cap=32000000):
    with path.open('rb') as f:b=f.read(cap+1)
    assert len(b)<=cap,'input_size_limit';return b

def run(root,out):
    out.mkdir(parents=True,exist_ok=True)
    with (out/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        at=now();clock=datetime.fromisoformat(at)
        code={p:sha(read(root/p)) for p in ['core/five_city_error_score_v1.py','work/run_five_city_error_score_v1.py','core/native_outcome_score_v1.py','core/free_metar_final_max_v2.py','work/run_native_outcome_score_v1.py']}
        identity=sha(enc(code));source=root/'outputs/five_city_pilot_v2/journal.sqlite'
        with sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True,timeout=2) as src,sqlite3.connect(out/'journal.sqlite',timeout=2) as db:
            db.executescript('CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);CREATE TABLE IF NOT EXISTS forecasts(id TEXT PRIMARY KEY,source_id TEXT,body BLOB,sha TEXT);CREATE TABLE IF NOT EXISTS evaluations(id TEXT PRIMARY KEY,case_id TEXT,at TEXT,body BLOB);CREATE TABLE IF NOT EXISTS label_evidence(sha TEXT PRIMARY KEY,body BLOB);')
            source_identity=dict(src.execute('SELECT key,value FROM meta'))['identity'];meta=dict(db.execute('SELECT key,value FROM meta'))
            assert not meta or (meta['identity']==identity and meta['source_identity']==source_identity),'score_epoch_changed'
            if not meta:
                db.executemany('INSERT INTO meta VALUES(?,?)',[('identity',identity),('source_identity',source_identity),('cursor','')]);db.commit()
            page=db.execute('PRAGMA page_size').fetchone()[0];assert db.execute('PRAGMA page_count').fetchone()[0]*page<128*1048576*.85,'score_storage_full_no_deletion'
            db.execute('PRAGMA max_page_count='+str(128*1048576//page))
            records=src.execute('SELECT id,source_at,ready_at,mode,body FROM runs WHERE source_at>? ORDER BY source_at LIMIT 100',(meta.get('cursor',''),)).fetchall()
            for rid,cutoff,ready,mode,blob in records:
                report=json.loads(gzip.decompress(blob));assert report['identity']==source_identity
                for row in report['rows']:
                    assert row['station'] in ZONES
                    case=dict(row=row,cutoff=cutoff,ready=ready,mode=mode,v2_identity=source_identity,source_run_id=rid,source_report_sha256=sha(gzip.decompress(blob)))
                    raw=enc(case);cid=sha(enc([rid,row['station']]))
                    db.execute('INSERT INTO forecasts VALUES(?,?,?,?)',(cid,rid,gzip.compress(raw,mtime=0),sha(raw)))
                db.execute("UPDATE meta SET value=? WHERE key='cursor'",(cutoff,))
            cases=[];case_bytes={};CASE_HASHES.clear()
            for cid,blob,digest in db.execute('SELECT id,body,sha FROM forecasts'):
                raw=gzip.decompress(blob);assert sha(raw)==digest;case=json.loads(raw);cases.append((cid,case));case_bytes[cid]=raw;CASE_HASHES[id(case)]=digest
            assert len(cases)<=20000,'score_case_limit'
            requests={}
            for cid,c in cases:
                r=c['row'];key=r['station']+'|'+r['local_date']
                if r.get('event_slug'):requests[key]=dict(station=r['station'],market_date=r['local_date'],market_temperature_unit='C',case_id='FIVE_CITY_V2_'+key.replace('|','_'),event_slug=r['event_slug'])
            manifest=dict(evidence_role='market_control',purpose='Five-city forecast evaluation, including days with no entries',requests=list(requests.values()))
            tmp=out/'requests.tmp';tmp.write_bytes(enc(manifest));tmp.replace(out/'closeout_requests.json')
            closeouts=json.loads(read(root/'outputs/official_weather_closeouts/latest.json')).get('passports',{})
            observations=[]
            with sqlite3.connect((root/'outputs/five_city_observation_pilot_v1/journal.sqlite').resolve().as_uri()+'?mode=ro',uri=True,timeout=2) as original:
                count=original.execute('SELECT count(*) FROM runs').fetchone()[0];assert count<=10000,'observation_archive_limit'
                seen=set()
                db.execute('CREATE TABLE IF NOT EXISTS observation_projection(run_id TEXT PRIMARY KEY,body BLOB)')
                for rid, in original.execute('SELECT id FROM runs ORDER BY at'):
                    cached=db.execute('SELECT body FROM observation_projection WHERE run_id=?',(rid,)).fetchone()
                    if cached:
                        projected=json.loads(gzip.decompress(cached[0]))
                    else:
                        blob=original.execute('SELECT report FROM runs WHERE id=?',(rid,)).fetchone()[0]
                        projected=[dict(station=r['station'],current={k:r.get('current',{}).get(k) for k in ('observed_at_utc','temperature_c','received_at_utc')}) for r in json.loads(gzip.decompress(blob))['rows'] if r.get('current')]
                        db.execute('INSERT INTO observation_projection VALUES(?,?)',(rid,gzip.compress(enc(projected),mtime=0)))
                    for r in projected:
                        c=r.get('current') or {}
                        if c.get('observed_at_utc') and r['station'] in ZONES:
                            observed=datetime.fromisoformat(c['observed_at_utc']);key=(r['station'],c['observed_at_utc'],c['temperature_c'])
                            if key not in seen:
                                from zoneinfo import ZoneInfo
                                observations.append(dict(station=r['station'],day=observed.astimezone(ZoneInfo(ZONES[r['station']])).date().isoformat(),observed=c['observed_at_utc'],received=c['received_at_utc'],temperature_c=c['temperature_c']));seen.add(key)
            finals={};final_errors={}
            with sqlite3.connect((root/'outputs/native_outcome_score_v1/evidence.sqlite').resolve().as_uri()+'?mode=ro',uri=True,timeout=2) as labels:
                for slug in {c['row'].get('event_slug') for cid,c in cases if c['row'].get('event_slug')}:
                    entry=labels.execute('SELECT signature,body FROM finals WHERE slug=? AND slug NOT IN (SELECT slug FROM quarantines)',(slug,)).fetchone()
                    if not entry:continue
                    try:
                        stored=json.loads(entry[1]);blob=labels.execute('SELECT body FROM inputs WHERE sha=?',(stored['raw_gamma_sha256'],)).fetchone()[0]
                        label=resolved_event(expand(blob,2000000),stored['receipt'],slug,at,stored['local_date'])
                        assert stored==label and entry[0]==label['outcome_signature'];finals[slug]=label
                    except (ValueError,AssertionError,KeyError,TypeError) as exc:final_errors[slug]=str(exc)
            results=[];groups=defaultdict(list)
            for cid,c in cases:
                r=c['row'];p=closeouts.get(r['station']+'|'+r['local_date']);f=finals.get(r.get('event_slug'))
                result=evaluate(c,p,f,observations,at);evidence=enc(dict(passport=p,market_final=f));eh=sha(evidence)
                db.execute('INSERT OR IGNORE INTO label_evidence VALUES(?,?)',(eh,gzip.compress(evidence,mtime=0)))
                result.update(case_id=cid,label_evidence_sha256=eh)
                body=enc(result);eid=sha(body);db.execute('INSERT OR IGNORE INTO evaluations VALUES(?,?,?,?)',(eid,cid,at,gzip.compress(body,mtime=0)))
                results.append(result)
                # Do not count frequent same-day forecasts as independent weather days.
                local=datetime.fromisoformat(c['cutoff']).astimezone(__import__('zoneinfo').ZoneInfo(ZONES[r['station']]))
                groups[(r['station'],r['local_date'],local.hour,c['mode'])].append((c['cutoff'],result))
            selected=[min(v,key=lambda x:x[0])[1] for v in groups.values()]
            summary=[]
            for st in ZONES:
                rr=[r for r in results if r['station']==st];hourly=[r for r in selected if r['station']==st]
                metrics={}
                for cohort in {r['cohort'] for r in hourly}:
                    by_day=defaultdict(list)
                    for r in hourly:
                        if r['cohort']==cohort and r['temperature_errors']:by_day[r['day']].append(r['temperature_errors']['decayed_current_bias']['absolute_error_c'])
                    day_maes=[sum(v)/len(v) for v in by_day.values()]
                    metrics[cohort]=dict(independent_final_days=len(day_maes),day_equal_weight_mae_c=sum(day_maes)/len(day_maes) if day_maes else None)
                summary.append(dict(station=st,forecast_rows=len(rr),hourly_controls=len(hourly),statuses=dict(Counter(r['status'] for r in rr)),exact_target_status=dict(Counter(r.get('exact_label_status','MODEL_UNAVAILABLE') for r in rr)),market_target_status=dict(Counter(r.get('market_label_status','MODEL_UNAVAILABLE') for r in rr)),metrics=metrics))
            db.commit()
            result=dict(generated_at_utc=at,identity=identity,source_identity=source_identity,summary=summary,
                independent_station_days=len(requests),new_source_runs=len(records),label_errors=final_errors,
                label_class='Gamma reported final replay plus existing finalized station passport; exact labels are not inferred from winning buckets',
                matched_forecasts=len(cases),training_applied=False,decision_influence=False,actual_orders_sent=False,
                observational_warming_is_partial=True,source_ablation='current_bias_on_vs_off only; no claim all APIs evaluated',
                database_bytes=(out/'journal.sqlite').stat().st_size)
            tmp=out/'latest.tmp';tmp.write_bytes(enc(result));tmp.replace(out/'latest.json')
            # Human-readable output and a bounded training/export table, including pending and unavailable rows.
            tmp=out/'cases.tmp'
            with tmp.open('w') as stream:
                for (cid,c),res in zip(cases,results):stream.write('{"evaluation":'+enc(res).decode()+',"forecast":'+case_bytes[cid].decode()+'}\n')
            tmp.replace(out/'cases.jsonl')
            (out/'latest.md').write_text('# Оценка ошибок пяти городов\n\n'+at+'\n\n'+ '\n'.join(f"- {s['station']}: {s['forecast_rows']} прогнозов; {s['statuses']}; {s['metrics']}" for s in summary)+'\n\nОжидание итогов не считается нулевой ошибкой. Параметры модели не обучались.\n')
            return result
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(run(a.root,a.output)))
