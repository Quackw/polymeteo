#!/usr/bin/env python3
"""Paired source experiment, immutable predictions, exact-target scoring only."""
from pathlib import Path
import sys,json,sqlite3,gzip,hashlib,fcntl,argparse
from datetime import datetime,timezone,timedelta,time
from zoneinfo import ZoneInfo
from collections import Counter,defaultdict
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.five_city_context_ablation_v1 import candidate
from core.five_city_error_score_v1 import mean_max,exact_label,ZONES

def enc(x):return json.dumps(x,sort_keys=True,allow_nan=False).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def run(root,out):
 out.mkdir(parents=True,exist_ok=True)
 with (out/'run.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  now=datetime.now(timezone.utc).isoformat()
  files=['core/five_city_context_ablation_v1.py','work/run_five_city_context_ablation_v1.py','core/five_city_error_score_v1.py','core/free_metar_final_max_v2.py','core/free_market_model_v2.py']
  identity=sha(enc({p:sha((root/p).read_bytes()) for p in files}))
  ro=lambda p:sqlite3.connect((root/p).resolve().as_uri()+'?mode=ro',uri=True,timeout=2)
  with ro('outputs/five_city_observation_pilot_v1/journal.sqlite') as original,ro('outputs/five_city_pilot_v2/journal.sqlite') as v2,sqlite3.connect(out/'journal.sqlite') as db:
   db.executescript('CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT);CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY,body BLOB);')
   meta=dict(db.execute('SELECT k,v FROM meta'));source_id=dict(v2.execute('SELECT key,value FROM meta'))['identity']
   if meta:assert meta['identity']==identity and meta['source_identity']==source_id,'new_epoch_required'
   else:
    meta=dict(identity=identity,source_identity=source_id,activation=now);db.executemany('INSERT INTO meta VALUES(?,?)',meta.items())
   page=db.execute('PRAGMA page_size').fetchone()[0];assert db.execute('PRAGMA page_count').fetchone()[0]*page<128*1048576*.85
   db.execute('PRAGMA max_page_count='+str(128*1048576//page))
   history=defaultdict(dict);count=0
   assert v2.execute('SELECT count(*) FROM runs').fetchone()[0]<10000
   for rid,at,blob in v2.execute('SELECT id,source_at,body FROM runs ORDER BY source_at'):
    raw=original.execute('SELECT report FROM runs WHERE id=?',(rid,)).fetchone()
    if not raw:continue
    old=json.loads(gzip.decompress(raw[0]));new=json.loads(gzip.decompress(blob))
    assert new['source_run_id']==rid and new['identity']==source_id
    for row in old['rows']:
     city=row['station']
     for p in row.get('context',[]):
      if p.get('source') not in ('fmi_t2m','nea_temperature'):continue
      if p.get('station') not in ('100968','S24'):continue
      history[city][(p['observed_at_utc'],p['received_at_utc'])]=p
     threshold=datetime.fromisoformat(at)-timedelta(hours=2)
     history[city]={k:p for k,p in history[city].items() if datetime.fromisoformat(p['observed_at_utc'])>=threshold}
    for row in new['rows']:
     cid=sha(enc([rid,row['station']]))
     if db.execute('SELECT 1 FROM cases WHERE id=?',(cid,)).fetchone():continue
     model=row.get('model_response');result=dict(city=row['station'],day=row['local_date'],cutoff=at,source_run_id=rid,
      source_v2_report_sha256=sha(gzip.decompress(blob)),source_observation_report_sha256=sha(gzip.decompress(raw[0])),
      cohort='HISTORICAL_REPLAY' if at<meta['activation'] else 'FORWARD_SHADOW',status='MODEL_UNAVAILABLE',predictions={})
     if model:
      result['predictions']={v:mean_max(model,v) for v in model['components']}
      try:
       if row['station'] not in ('EFHK','WSSS'):raise ValueError('NO_ADDITIONAL_SOURCE_IN_THIS_EXPERIMENT')
       adjusted,evidence=candidate(model,list(history[row['station']].values()),at)
       result.update(status='PAIRED',evidence=evidence)
       result['predictions']['context_trend']=mean_max(adjusted,'decayed_current_bias')
      except (ValueError,KeyError,TypeError,ZeroDivisionError) as e:result.update(status='CONTEXT_UNAVAILABLE',reason=str(e))
     result['ready']=datetime.now(timezone.utc).isoformat()
     db.execute('INSERT INTO cases VALUES(?,?)',(cid,gzip.compress(enc(result),mtime=0)));count+=1
   db.commit()
   passports=json.loads((root/'outputs/official_weather_closeouts/latest.json').read_bytes());labels=passports.get('passports',{})
   allrows=[];matched=defaultdict(list);counts=Counter()
   for blob, in db.execute('SELECT body FROM cases'):
    r=json.loads(gzip.decompress(blob));counts[r.get('reason',r['status'])]+=1
    label,reason=exact_label(labels.get(r['city']+'|'+r['day']),r['city'],r['day'],now)
    end=datetime.combine(datetime.fromisoformat(r['day']).date()+timedelta(days=1),time(),ZoneInfo(ZONES[r['city']]))
    eligible=r['cohort']=='HISTORICAL_REPLAY' or datetime.fromisoformat(r['ready'])<end
    r['label']=label;r['label_status']=reason;r['errors']={}
    if label and eligible:
     r['errors']={k:abs(v-label['value_c']) for k,v in r['predictions'].items()}
     if r['status']=='PAIRED':matched[(r['city'],r['day'],r['cohort'],datetime.fromisoformat(r['cutoff']).astimezone(ZoneInfo(ZONES[r['city']])).hour)].append(r)
    allrows.append(r)
   controls=[min(rr,key=lambda r:r['cutoff']) for rr in matched.values()];groups=defaultdict(list)
   for r in controls:groups[(r['city'],r['day'],r['cohort'])].append(r)
   days=[]
   for (city,day,cohort),rr in groups.items():
    mae={k:sum(r['errors'][k] for r in rr)/len(rr) for k in ('observed_max_plus_remaining','decayed_current_bias','context_trend')}
    days.append(dict(city=city,day=day,cohort=cohort,hourly_controls=len(rr),mae_c=mae,context_minus_baseline_mae_c=mae['context_trend']-mae['decayed_current_bias']))
   report=dict(generated_at_utc=now,identity=identity,activation=meta['activation'],new_cases=count,total_cases=len(allrows),status_counts=dict(counts),paired_exact_rows=sum(r['status']=='PAIRED' and bool(r['errors']) for r in allrows),day_scores=days,
    label_snapshot_generated=passports.get('generated_at_utc'),source_ablation='FMI/NEA trend hypothesis only; other sources excluded',
    actual_orders_sent=False,decision_influence=False,profit_proven=False,limitations='Fixed untrained hypothesis. Exact-label passports not independently refetched; no market PnL. Paired eligible subset only; historical forecasts computed after outcomes.')
   for name,data in [('latest.json',enc(report)),('cases.jsonl',b'\n'.join(enc(r) for r in allrows)+b'\n')]:
    tmp=out/(name+'.tmp');tmp.write_bytes(data);tmp.replace(out/name)
   return report
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(run(a.root,a.output)))
