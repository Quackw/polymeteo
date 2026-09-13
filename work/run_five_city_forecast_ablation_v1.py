#!/usr/bin/env python3
"""Prospective source comparison on immutable same-cutoff model inputs, no network."""
import argparse,fcntl,gzip,hashlib,json,sqlite3,sys
from pathlib import Path
from datetime import datetime,timezone,timedelta,time
from zoneinfo import ZoneInfo
from collections import defaultdict,Counter
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.five_city_forecast_ablation_v1 import predictions,score
from core.five_city_error_score_v1 import exact_label,ZONES

def enc(x):return json.dumps(x,sort_keys=True,allow_nan=False).encode()
def run(root,out):
 out.mkdir(parents=True,exist_ok=True)
 with (out/'run.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  now=datetime.now(timezone.utc).isoformat()
  identity=hashlib.sha256(b''.join((root/p).read_bytes() for p in ['work/run_five_city_forecast_ablation_v1.py','core/five_city_forecast_ablation_v1.py','core/five_city_error_score_v1.py','core/free_metar_final_max_v2.py'])).hexdigest()
  source=root/'outputs/five_city_pilot_v2/journal.sqlite'
  with sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True,timeout=2) as src,sqlite3.connect(out/'journal.sqlite') as db:
   db.executescript('CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT); CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY,body BLOB);')
   meta=dict(db.execute('SELECT k,v FROM meta'));source_id=dict(src.execute('SELECT key,value FROM meta'))['identity']
   if meta:assert meta['identity']==identity and meta['source_identity']==source_id,'NEW_EPOCH_REQUIRED'
   else:
    # Begin at newest known cutoff, then retain every subsequent run; no hindsight ranking.
    latest=src.execute('SELECT max(source_at) FROM runs').fetchone()[0]
    meta=dict(identity=identity,source_identity=source_id,activation=now,cursor='',start=latest or now)
    db.executemany('INSERT INTO meta VALUES(?,?)',meta.items());db.commit()
   page=db.execute('PRAGMA page_size').fetchone()[0];assert page*db.execute('PRAGMA page_count').fetchone()[0]<100*1048576
   db.execute('PRAGMA max_page_count='+str(128*1048576//page))
   originals=src.execute('SELECT id,source_at,body FROM runs WHERE source_at>=? AND source_at>? ORDER BY source_at LIMIT 2',(meta['start'],meta['cursor'])).fetchall()
   for rid,at,blob in originals:
    report=json.loads(gzip.decompress(blob));assert report['identity']==source_id and report['source_run_id']==rid
    for row in report['rows']:
     r=dict(station=row['station'],day=row['local_date'],cutoff=at,source_run_id=rid,source_report_sha256=hashlib.sha256(gzip.decompress(blob)).hexdigest(),cohort='HISTORICAL_REPLAY' if at<meta['activation'] else 'FORWARD_SHADOW',status='MODEL_UNAVAILABLE')
     if row.get('model_response'):
      try:r.update(status='PAIRED',**predictions(row['model_response']))
      except ValueError as e:r.update(status='UNPAIRED',reason=str(e))
     r['ready']=datetime.now(timezone.utc).isoformat()
     db.execute('INSERT INTO cases VALUES(?,?)',(rid+'|'+row['station'],gzip.compress(enc(r),mtime=0)))
    db.execute("UPDATE meta SET v=? WHERE k='cursor'",(at,))
   db.commit()
   passports=json.loads((root/'outputs/official_weather_closeouts/latest.json').read_bytes())['passports']
   groups=defaultdict(list);counts=Counter();scored=0;pending=0
   for blob, in db.execute('SELECT body FROM cases'):
    r=json.loads(gzip.decompress(blob));counts[r['status']]+=1
    if r['status']!='PAIRED':continue
    label,reason=exact_label(passports.get(r['station']+'|'+r['day']),r['station'],r['day'],now)
    end=datetime.combine(datetime.fromisoformat(r['day']).date()+timedelta(days=1),time(),ZoneInfo(ZONES[r['station']]))
    if not label:pending+=1;continue
    if r['cohort']=='FORWARD_SHADOW' and datetime.fromisoformat(r['ready'])>=end:counts['LATE_EXPERIMENT_READY']+=1;continue
    r['scores']=score(r,label['value_c']);scored+=1
    hour=datetime.fromisoformat(r['cutoff']).astimezone(ZoneInfo(ZONES[r['station']])).hour
    groups[(r['station'],r['day'],r['cohort'],hour)].append(r)
   daily=defaultdict(list)
   for (station,day,cohort,hour),rr in groups.items():daily[(station,day,cohort)].append(min(rr,key=lambda r:r['cutoff']))
   days=[]
   for (station,day,cohort),rr in daily.items():
    common=set.intersection(*(set(r['scores']) for r in rr))
    scores={k:{metric:sum(r['scores'][k][metric] for r in rr)/len(rr) for metric in ('mae_c','multiclass_brier','log_loss','rps')} for k in sorted(common)}
    days.append(dict(station=station,day=day,cohort=cohort,hourly_controls=len(rr),scores=scores))
   result=dict(generated_at_utc=now,identity=identity,activation=meta['activation'],processed_source_runs=len(originals),status_counts=dict(counts),paired_scored=scored,waiting_exact_target=pending,day_scores=days,
    backlog=src.execute('SELECT count(*) FROM runs WHERE source_at>=? AND source_at>?',(meta['start'],dict(db.execute('SELECT k,v FROM meta'))['cursor'])).fetchone()[0],
    scope='Direct forecast families actually present in v2; common observations, cutoffs, contracts and fixed 1C gap. FMI/NEA have separate context experiment.',
    probability_label='Bucket implied by finalized station temperature, not independently verified market payout',
    includes_no_entry_cases=True,decision_influence=False,actual_orders_sent=False,profit_proven=False,
    limitations='No learned weights, no source selection, no execution/PnL claim. Historical and forward cohorts separate. Source outages are not randomized interventions. Daily/hour controls reduce repeated-cutoff overweighting.')
   tmp=out/'latest.tmp';tmp.write_bytes(enc(result));tmp.replace(out/'latest.json');return result
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(run(a.root,a.output)))
