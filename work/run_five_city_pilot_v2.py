#!/usr/bin/env python3
"""V2 replay/forward shadow of immutable v1 inputs, without more source requests."""
from pathlib import Path
import argparse,fcntl,gzip,json,sqlite3,sys,time,hashlib
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from work.run_five_city_observation_pilot_v1 import load,code_identity,sha,encoded
from core.free_market_model_v2 import fingerprint,utc
from core.free_forecast_pair_v1 import unpack
from core.five_city_pilot_v2 import STATIONS,hko_observation,response

def now():return datetime.now(timezone.utc).isoformat()
def run(root,out,limit=4):
    out.mkdir(parents=True,exist_ok=True)
    with (out/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        source=root/'outputs/five_city_observation_pilot_v1/journal.sqlite'
        identity=fingerprint(dict(new_files={p:sha((root/p).read_bytes()) for p in ['core/five_city_pilot_v2.py','work/run_five_city_pilot_v2.py']},original_dependencies=code_identity(root)))
        expected=fingerprint(dict(code=code_identity(root),policy_sha256=sha((root/'config/five_city_observation_pilot_v1.json').read_bytes()),model_policy_sha256=sha((root/'config/free_metar_intraday_v1.json').read_bytes())))
        with sqlite3.connect(out/'journal.sqlite',timeout=2) as db, sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True,timeout=2) as src:
            db.executescript('CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,source_at TEXT,ready_at TEXT,mode TEXT,body BLOB);')
            meta=dict(db.execute('SELECT key,value FROM meta'))
            assert not meta or meta['identity']==identity,'v2_identity_changed_use_new_epoch'
            assert dict(src.execute('SELECT key,value FROM meta'))['identity']==expected,'v1_dependency_drift'
            if not meta:
                meta=dict(identity=identity,activation=now(),cursor='',history='{}');db.executemany('INSERT INTO meta VALUES(?,?)',meta.items());db.commit()
            page=db.execute('PRAGMA page_size').fetchone()[0];assert db.execute('PRAGMA page_count').fetchone()[0]*page < 128*1048576*.85,'v2_storage_full_no_history_deletion'
            db.execute('PRAGMA max_page_count='+str(128*1048576//page))
            history=json.loads(meta['history']);new=[]
            originals=src.execute('SELECT r.id,r.at,r.manifest,r.report,t.body FROM runs r JOIN timings t ON r.id=t.id WHERE r.at>? ORDER BY r.at LIMIT ?',(meta['cursor'],min(8,limit))).fetchall()
            for rid,at,manifest,blob,timing in originals:
                old=json.loads(gzip.decompress(blob));assert old['identity']==expected
                m=json.loads(manifest);inputs={k:load(src,v) for k,v in m['inputs'].items()}
                rows=[];plan={s['icao']:s for s in json.loads(inputs['plan'])['stations']};policy=json.loads(inputs['model_policy']);packet=json.loads(inputs['passport'])
                try:
                    pair,envelope=unpack(inputs['pair'],at)
                    assert envelope['scope_sha256']==fingerprint(json.loads(inputs['plan'])['stations']),'forecast_coordinate_scope'
                    product=json.loads(pair['direct']);forecast_error=None
                except (ValueError,KeyError,TypeError,AssertionError) as exc:product=None;forecast_error=str(exc)
                for row in old['rows']:
                    station=row['station'];st=plan[station];day=row['local_date'];obs=row.get('observation')
                    result=dict(station=station,local_date=day,event_slug=row.get('event_slug'),v1_status=row['model_response']['status'],v1_reason=row['model_response'].get('reason'),observation=None)
                    try:
                        if station=='HKO':obs=hko_observation(row,json.loads(inputs['hko_state']),history,at)
                        result['observation']=obs
                        assert obs is not None,'waiting_valid_current_observation'
                        assert product is not None,'forecast_unavailable:'+str(forecast_error)
                        matches=[e for e in packet['events'] if e['icao']==station and e['local_date']==day and e['event_slug']==row.get('event_slug')]
                        assert len(matches)==1,'market_day_missing_or_ambiguous'
                        model=response(product,st,matches[0],obs,policy,at)
                        result.update(status='AVAILABLE',model_response=model,
                            unchanged_probabilities=model['probability_vectors']==row['model_response'].get('probability_vectors'))
                    except (ValueError,KeyError,TypeError,AssertionError) as exc:
                        result.update(status='UNAVAILABLE',reason=str(exc),model_response=None)
                    rows.append(result)
                ready=now();mode='HISTORICAL_REPLAY_NOT_EXECUTABLE' if utc(at)<utc(meta['activation']) else 'FORWARD_SHADOW_NO_ENTRY'
                report=dict(schema_version='five_city_pilot_v2',identity=identity,source_run_id=rid,source_cutoff_utc=at,
                    source_manifest_sha256=sha(manifest.encode()),source_report_sha256=sha(gzip.decompress(blob)),
                    original_ready_utc=json.loads(timing)['verified_ready_at_utc'],v2_ready_utc=ready,
                    mode=mode,rows=rows,actual_orders_sent=False,decision_influence=False,profit_proven=False,
                    current_policy='original_fixed_unvalidated_probabilities; boundary and observed_max repair only')
                db.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(rid,at,ready,mode,gzip.compress(encoded(report),mtime=0)))
                db.execute("UPDATE meta SET value=? WHERE key='cursor'",(at,));new.append(report)
            db.execute("UPDATE meta SET value=? WHERE key='history'",(encoded(history).decode(),));db.commit()
            if not new:
                latest=db.execute('SELECT body FROM runs ORDER BY source_at DESC LIMIT 1').fetchone();last=json.loads(gzip.decompress(latest[0])) if latest else {}
            else:last=new[-1]
            summary={s:dict(total=0,v1_available=0,v2_available=0,recovered=0,regressed=0,unchanged=0,reasons={}) for s in STATIONS}
            for b, in db.execute('SELECT body FROM runs'):
                for r in json.loads(gzip.decompress(b))['rows']:
                    x=summary[r['station']];old_ok=r['v1_status']=='RESEARCH_RESPONSE_AVAILABLE';ok=r['status']=='AVAILABLE'
                    x['total']+=1;x['v1_available']+=old_ok;x['v2_available']+=ok;x['recovered']+=ok and not old_ok;x['regressed']+=old_ok and not ok;x['unchanged']+=r.get('unchanged_probabilities',False)
                    if not ok:x['reasons'][r['reason']]=x['reasons'].get(r['reason'],0)+1
            output=dict(generated_at_utc=now(),identity=identity,activation_utc=meta['activation'],processed_this_run=len(new),
                source_latest_at=src.execute('SELECT max(at) FROM runs').fetchone()[0],last=last,summary=summary,
                database_bytes=(out/'journal.sqlite').stat().st_size,actual_orders_sent=False,decision_influence=False)
            tmp=out/'latest.tmp';tmp.write_bytes(encoded(output));tmp.replace(out/'latest.json')
            return output
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);p.add_argument('--limit',type=int,default=4);a=p.parse_args();print(json.dumps(run(a.root,a.output,a.limit)))
