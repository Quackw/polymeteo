"""Prospective US guidance experiment. Diagnostic fixed means, no trading imports."""
import argparse,datetime as dt,gzip,hashlib,json,sqlite3,fcntl,math
from pathlib import Path
from zoneinfo import ZoneInfo
STATIONS={'KATL':'America/New_York','KMIA':'America/New_York','KDAL':'America/Chicago','KAUS':'America/Chicago','KHOU':'America/Chicago'}
def utc(s):
 d=dt.datetime.fromisoformat(s.replace('Z','+00:00'))
 if d.tzinfo is None:raise ValueError('naive_clock')
 return d.astimezone(dt.timezone.utc)
def finite(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and -90<=v<=65
def enc(v):return json.dumps(v,sort_keys=True,allow_nan=False).encode()
def high_water(r,station,day,now):
 if r.get('station')!=station or r.get('local_date')!=day or r.get('day_max_first_seen_status')!='PROVEN':raise ValueError('high_identity')
 ob=utc(r['day_max_observation_utc']);seen=utc(r['day_max_first_seen_at_utc']);captured=utc(r['captured_at_utc'])
 if not(ob<=seen<=captured<=now) or (now-captured).total_seconds()>600 or ob.astimezone(ZoneInfo(STATIONS[station])).date().isoformat()!=day:raise ValueError('high_clock')
 if not finite(r['day_max_c']):raise ValueError('high_value')
 return r['day_max_c']
def remaining(curve,cycle,now,end,high,max_age):
 if not 0<=(now-utc(cycle)).total_seconds()/3600<=max_age:raise ValueError('cycle_age')
 points={}
 for t,v in curve:
  t=utc(t)
  if not finite(v):raise ValueError('temperature')
  if t in points and points[t]!=v:raise ValueError('conflicting_point')
  points[t]=v
 # Hourly products must bracket now and reach the last local hour, without interior gaps.
 before=[t for t in points if t<=now];after=[t for t in points if now<t<=end]
 if not before or not after:raise ValueError('remaining_window')
 start=max(before)
 if (now-start).total_seconds()>3600 or max(after)<end-dt.timedelta(hours=1):raise ValueError('remaining_window')
 ts=sorted(t for t in points if start<=t<=end)
 if any((b-a).total_seconds()>3600 for a,b in zip(ts,ts[1:])):raise ValueError('remaining_gap')
 return max(high,max(points[t] for t in ts if t<end))
def hrrr_with_tail(curve, cycle, now, end, high, models):
 if not 0 <= (now-utc(cycle)).total_seconds()/3600 <= 4:raise ValueError('hrrr_cycle_age')
 if not all(m in models for m in ['gfs','icon']):raise ValueError('global_tail_missing')
 h={utc(t):v for t,v in curve};a={utc(t):v for t,v in models['gfs']['curve']};b={utc(t):v for t,v in models['icon']['curve']}
 future=sorted(t for t in h if now<t<end)
 if not future:raise ValueError('hrrr_no_future')
 last=max(future)
 joined=[(t.isoformat(),v) for t,v in h.items() if t<=last]
 joined += [(t.isoformat(),(a[t]+b[t])/2) for t in sorted(set(a)&set(b)) if last<t<=end]
 return remaining(joined,cycle,now,end,high,4),last.isoformat()

def label(p,station,day,now):
 if not(p.get('status')=='PROVEN' and p.get('source_finalized') is True and p.get('station_aligned') is True and p.get('date_aligned') is True and p.get('station')==station and p.get('market_date')==day and p.get('settlement_source_identity_status')=='PROVEN'):return None
 try:
  end=(dt.datetime.fromisoformat(day).replace(tzinfo=ZoneInfo(STATIONS[station]))+dt.timedelta(days=1)).astimezone(dt.timezone.utc)
  digest=p['source_payload_sha256'];v=p['official_daily_max_c']
  if not(finite(v) and end<=utc(p['collected_at_utc'])<=now and len(digest)==64 and all(c in '0123456789abcdef' for c in digest) and p.get('source_url')):return None
  return dict(value_c=v,source_payload_sha256=digest,source_url=p['source_url'],known_by=p['collected_at_utc'],authority='EXISTING_PROVEN_FINAL_PASSPORT_NOT_RAW_REFETCHED')
 except (KeyError,ValueError,TypeError):return None

def run(root,out):
 out.mkdir(parents=True,exist_ok=True)
 with (out/'run.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);now=dt.datetime.now(dt.timezone.utc);hashes={}
  def read(name):
   p=root/'outputs'/name
   if p.stat().st_size>16*1048576:raise ValueError('input_size')
   raw=p.read_bytes();hashes[name]=hashlib.sha256(raw).hexdigest();return json.loads(raw)
  us=read('us_official_source_snapshot.json');direct=read('free_forecast_shadow_v1/latest.json')
  extra={m:read('us_'+m+'_shadow_snapshot.json') for m in ['hrrr','nbm']}
  passports=read('official_weather_closeouts/latest.json')['passports']
  identity=hashlib.sha256(Path(__file__).read_bytes()).hexdigest();made=[]
  with sqlite3.connect(out/'journal.sqlite',timeout=2) as db:
   db.executescript('CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT); CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY,body BLOB); CREATE TABLE IF NOT EXISTS labels(id TEXT,hash TEXT,body BLOB,PRIMARY KEY(id,hash));')
   meta=dict(db.execute('SELECT k,v FROM meta'))
   if meta and meta['identity']!=identity:raise ValueError('identity_changed_new_epoch_required')
   if not meta:db.executemany('INSERT INTO meta VALUES(?,?)',[('identity',identity),('activation',now.isoformat())])
   page=db.execute('PRAGMA page_size').fetchone()[0]
   if db.execute('PRAGMA page_count').fetchone()[0]*page>60*1048576:raise ValueError('storage_budget_no_delete')
   db.execute('PRAGMA max_page_count='+str(64*1048576//page))
   for station,zone in STATIONS.items():
    local=now.astimezone(ZoneInfo(zone));day=local.date().isoformat();cid=station+'|'+day+'|'+str(local.hour)
    if db.execute('SELECT 1 FROM cases WHERE id=?',(cid,)).fetchone():continue
    end=(local.replace(hour=0,minute=0,second=0,microsecond=0)+dt.timedelta(days=1)).astimezone(dt.timezone.utc)
    r=dict(station=station,day=day,cutoff=now.isoformat(),local_hour=local.hour,input_hashes=dict(hashes),models={},rejections={},variants={},decision_influence=False)
    try:
     obs=next(x for x in us['rows'] if x['station']==station);high=high_water(obs,station,day,now);r['sampled_high_c']=high;r['high_evidence']=obs
    except (ValueError,KeyError,StopIteration) as e:r['rejections']['observation']=str(e);high=None
    if high is not None:
     for m in ['gfs','icon','hrrr','nbm']:
      try:
       if m in extra:
        d=extra[m];row=next(x for x in d['rows'] if x['station']==station and x['local_date']==day)
        if utc(d['generated_at_utc'])>now:raise ValueError('future_product')
        curve=[(p['valid_utc'],p['temperature_c']) for p in row['trajectory']];cycle=row['cycle_utc']
       else:
        row=next(x for x in direct['rows'] if x['station']==station and x['local_date']==day and x['model']==m)
        if utc(row['available_at_utc'])>now or any(utc(p['received_at_utc'])>now for p in row['curve']):raise ValueError('future_receipt')
        curve=[(p['valid_at_utc'],p['temperature_c']) for p in row['curve']];cycle=row['cycle_utc']
       if m=='hrrr':
        prediction,boundary=hrrr_with_tail(curve,cycle,now,end,high,r['models'])
        r['models'][m]=dict(predicted_max_c=prediction,cycle=cycle,curve=curve,global_tail_after_utc=boundary,semantics='HRRR_THEN_GFS_ICON_MEAN_NOT_HRRR_FULL_DAY')
       else:r['models'][m]=dict(predicted_max_c=remaining(curve,cycle,now,end,high,8 if m=='nbm' else 12),cycle=cycle,curve=curve)
      except (ValueError,KeyError,StopIteration) as e:r['rejections'][m]=str(e) or 'missing_station_day'
     for name,ms in [('base',['gfs','icon']),('plus_hrrr_global_tail',['gfs','icon','hrrr']),('plus_nbm',['gfs','icon','nbm']),('plus_both_global_tail',['gfs','icon','hrrr','nbm'])]:
      if all(m in r['models'] for m in ms):r['variants'][name]=sum(r['models'][m]['predicted_max_c'] for m in ms)/len(ms)
    r['ready']=dt.datetime.now(dt.timezone.utc).isoformat();r['ready_before_day_end']=utc(r['ready'])<end
    db.execute('INSERT INTO cases VALUES(?,?)',(cid,gzip.compress(enc(r),mtime=0)));made.append(dict(station=station,variants=list(r['variants']),rejections=r['rejections']))
   # Only same-cutoff complete comparisons. Earlier forecasts never rewritten by outcome corrections.
   scores=[];pending=0;count=0
   for cid,blob in db.execute('SELECT id,body FROM cases'):
    count+=1
    if count>10000:raise ValueError('case_budget')
    r=json.loads(gzip.decompress(blob));target=label(passports.get(r['station']+'|'+r['day'],{}),r['station'],r['day'],now)
    if not target:pending+=1;continue
    db.execute('INSERT OR IGNORE INTO labels VALUES(?,?,?)',(cid,hashlib.sha256(enc(target)).hexdigest(),gzip.compress(enc(target),mtime=0)))
    if r['ready_before_day_end'] and 'base' in r['variants']:
     for name,v in r['variants'].items():
      if name!='base':scores.append(dict(station=r['station'],day=r['day'],hour=r['local_hour'],variant=name,base_error_c=abs(r['variants']['base']-target['value_c']),variant_error_c=abs(v-target['value_c'])))
   db.commit()
   result=dict(generated_at_utc=now.isoformat(),activation=dict(db.execute('SELECT k,v FROM meta'))['activation'],identity=identity,new_cases=made,cases=count,pending_exact_labels=pending,paired_scores=scores,decision_influence=False,orders_sent=False,telegram_sent=False,method='Hourly first cutoff, fixed equal means of per-model remaining hourly maxima floored at common observed high. Diagnostic base, NOT production probability-model reproduction. Missing variants retained, pairwise same-cutoff scores only.',limitations='No fees, orders, bucket probabilities, PnL or official-label creation. Labels rely on existing attested passports. Multiple hours are correlated; compare equal station-days.')
   p=out/'latest.tmp';p.write_bytes(enc(result));p.replace(out/'latest.json');print(json.dumps({k:v for k,v in result.items() if k not in ['paired_scores','method','limitations']}))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.root,a.output)
