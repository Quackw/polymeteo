"""Incremental read-only import of the hourly archive; writes an isolated score DB."""
import argparse,gzip,hashlib,json,sqlite3,sys,time
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.remaining_heating_score_v1 import score,POLICY
from core.remaining_heating_state_v1 import clock,ZONES

def enc(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)
def run(source,output,as_of=None):
    start=time.monotonic();now=clock(as_of) if as_of else datetime.now(timezone.utc);output.mkdir(parents=True,exist_ok=True)
    result=dict(schema_version=POLICY,evaluated_at_utc=now.isoformat(),status='ERROR',decision_influence=False,settlement_scored=False,calibration_fitted=False,checkpoint_forecast_kind='reconstructed_from_frozen_inputs')
    result['scorer_sha256']=hashlib.sha256(Path(__file__).read_bytes()+(ROOT/'core/remaining_heating_score_v1.py').read_bytes()).hexdigest()
    try:
        src=sqlite3.connect('file:'+str(source.resolve())+'?mode=ro',uri=True,timeout=2)
        with sqlite3.connect(output/'scores.sqlite',timeout=2) as db:
            db.execute('PRAGMA max_page_count=16384')
            assert db.execute('PRAGMA page_size').fetchone()[0]==4096
            db.executescript('''CREATE TABLE IF NOT EXISTS cursor(id INTEGER PRIMARY KEY,seq INTEGER,run_id TEXT);
CREATE TABLE IF NOT EXISTS predictions(id TEXT PRIMARY KEY,station TEXT,day TEXT,body TEXT,score TEXT);
CREATE INDEX IF NOT EXISTS pred_day ON predictions(station,day);
CREATE TABLE IF NOT EXISTS observations(id TEXT PRIMARY KEY,station TEXT,day TEXT,body TEXT);
CREATE INDEX IF NOT EXISTS obs_day ON observations(station,day);
CREATE TABLE IF NOT EXISTS curves(id TEXT PRIMARY KEY,body BLOB);
CREATE TABLE IF NOT EXISTS refusals(id TEXT PRIMARY KEY,station TEXT,reason TEXT);
CREATE TABLE IF NOT EXISTS meta(id INTEGER PRIMARY KEY,policy TEXT);''')
            oldmeta=db.execute('select policy from meta where id=1').fetchone()
            if oldmeta and oldmeta[0]!=POLICY+'|'+result['scorer_sha256']:raise ValueError('POLICY_CHANGED_REQUIRES_NEW_SCORE_DATABASE')
            db.execute('insert or ignore into meta values(1,?)',(POLICY+'|'+result['scorer_sha256'],))
            old=db.execute('select seq,run_id from cursor where id=1').fetchone();seq=old[0] if old else 0
            if old and src.execute('select id from runs where rowid=?',(seq,)).fetchone()!=(old[1],):raise ValueError('SOURCE_HISTORY_CHANGED')
            affected=set();imported=0
            for n,ident,body in src.execute('select rowid,id,body from runs where rowid>? order by rowid limit 256',(seq,)):
                rec=json.loads(gzip.decompress(body));at=clock(rec['generated_at_utc'])
                if at>now:break
                version=rec.get('calculation_id','LEGACY_VERSION_UNRECORDED')
                for e in rec['events']:
                    st=e['station'];day=e['local_date']
                    if st not in ZONES:continue
                    affected.add((st,day));o=e['observation_state'].get('observation')
                    if o:
                        raw=enc(o);oid=hashlib.sha256(raw.encode()).hexdigest();db.execute('insert or ignore into observations values(?,?,?,?)',(oid,st,day,raw))
                    for m in e['models']:
                        key=ident+'|'+st+'|'+day+'|'+m['model'];d=m.get('diagnostic',{})
                        if d.get('status')!='AVAILABLE_RESEARCH' or not d.get('observation'):
                            db.execute('insert or ignore into refusals values(?,?,?)',(key,st,d.get('reason',m.get('reason','UNAVAILABLE'))));continue
                        digest=m['curve_sha256'];found=db.execute('select id from curves where id=?',(digest,)).fetchone()
                        if not found:
                            blob=src.execute('select body from curves where sha=?',(digest,)).fetchone()[0];raw=gzip.decompress(blob)
                            if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('CURVE_HASH_MISMATCH')
                            f=json.loads(raw)
                            if f['station']!=st or f['local_date']!=day or f['model']!=m['model'] or f['pair_id']!=rec['pair_id']:raise ValueError('CURVE_IDENTITY_MISMATCH')
                            if not clock(f['cycle_utc'])<=clock(f['received_at_utc'])<=at:raise ValueError('FUTURE_FORECAST_INPUT')
                            db.execute('insert into curves values(?,?)',(digest,blob))
                        cached=json.loads(gzip.decompress(db.execute('select body from curves where id=?',(digest,)).fetchone()[0]))
                        if cached['station']!=st or cached['local_date']!=day or cached['model']!=m['model'] or cached['pair_id']!=rec['pair_id'] or not clock(cached['cycle_utc'])<=clock(cached['received_at_utc'])<=at:raise ValueError('FORECAST_IDENTITY_OR_AVAILABILITY')
                        pred=dict(station=st,day=day,model=m['model'],cutoff=at.isoformat(),observation=d['observation'],remaining_heating_c=d['remaining_heating_c'],predicted_peak_at_utc=d.get('estimated_remaining_peak_at_utc'),curve_sha256=digest,calculation_id=version,generation=rec['capture_generation_id'])
                        db.execute('insert or ignore into predictions values(?,?,?,?,NULL)',(key,st,day,enc(pred)))
                seq=n;db.execute('insert or replace into cursor values(1,?,?)',(seq,ident));imported+=1
            # Pending rows mature as time passes even when the collector has no new data.
            for st,day in db.execute("select distinct station,day from predictions where score is null or score like '%PENDING%'"):affected.add((st,day))
            changed=0;scored=0
            for st,day in sorted(affected):
                observations=[json.loads(x[0]) for x in db.execute('select body from observations where station=? and day=?',(st,day))]
                cache={}
                for ident,body,prior in db.execute('select id,body,score from predictions where station=? and day=?',(st,day)).fetchall():
                    p=json.loads(body);digest=p['curve_sha256']
                    if digest not in cache:cache[digest]=json.loads(gzip.decompress(db.execute('select body from curves where id=?',(digest,)).fetchone()[0]))['curve']
                    v=enc(score(p,observations,cache[digest],now.isoformat()));scored+=1
                    if v!=prior:db.execute('update predictions set score=? where id=?',(v,ident));changed+=1
            groups={};statuses={};station_statuses={};gap_reasons={}
            for st,day,body,s in db.execute('select station,day,body,score from predictions'):
                p=json.loads(body);v=json.loads(s) if s else {}
                for phase,out in v.items():
                    if not isinstance(out,dict):continue
                    status=out['status'];statuses[phase+'|'+status]=statuses.get(phase+'|'+status,0)+1
                    station_statuses.setdefault(st,{})[phase+'|'+status]=station_statuses.setdefault(st,{}).get(phase+'|'+status,0)+1
                    if phase=='checkpoint' and out.get('reason'):
                        reason=out['reason'];gap_reasons[reason]=gap_reasons.get(reason,0)+1
                    if not status.startswith('SCORED_'):continue
                    key=(st,day,p['model'],p['calculation_id'],phase);agg=groups.setdefault(key,[0,0.,0.]);agg[0]+=1;agg[1]+=out['absolute_error_c'];agg[2]+=out['baseline_absolute_error_c']
            # First average within a station-day/version; multiple polls are not days.
            result['station_day_metrics']=[dict(station=k[0],day=k[1],model=k[2],calculation_id=k[3],phase=k[4],cutoffs=v[0],mae_c=v[1]/v[0],baseline_mae_c=v[2]/v[0]) for k,v in sorted(groups.items())]
            result.update(status='OK',imported_runs=imported,last_source_rowid=seq,source_runs_remaining=src.execute('select count(*) from runs where rowid>?',(seq,)).fetchone()[0],evaluated_predictions=scored,changed_scores=changed,predictions=db.execute('select count(*) from predictions').fetchone()[0],refusals=db.execute('select count(*) from refusals').fetchone()[0],statuses=statuses,station_statuses=station_statuses,gap_reasons=gap_reasons,sampled_remainder_station_days=len({(k[0],k[1]) for k in groups if k[4]=='remainder'}),checkpoint_station_days=len({(k[0],k[1]) for k in groups if k[4]=='checkpoint'}))
            db.commit()
        src.close()
    except Exception as ex:result.update(status='ERROR',error=str(ex))
    result['wall_seconds']=time.monotonic()-start
    tmp=output/'latest.json.tmp';tmp.write_text(enc(result));tmp.replace(output/'latest.json');return result
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--as-of');a=p.parse_args();r=run(a.source,a.output,a.as_of);print(enc({k:v for k,v in r.items() if k!='station_day_metrics'}));sys.exit(1 if r['status']=='ERROR' else 0)
