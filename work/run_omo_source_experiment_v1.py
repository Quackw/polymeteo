#!/usr/bin/env python3
"""Bounded OMO observation experiment. Existing AWC/NWS/WU snapshots are read only."""
import argparse,datetime as dt,fcntl,gzip,hashlib,io,json,math,sqlite3,time,urllib.request,urllib.error
from pathlib import Path
import netCDF4
import numpy as np
STATIONS=('KATL','KMIA','KLGA','KORD','KDAL','KAUS','KHOU','KBKF','KLAX','KSEA','KSFO')
BASE='https://madis-data.ncep.noaa.gov/madisPublic1/data/LDAD/hfmetar/netCDF/'
def now():return dt.datetime.now(dt.timezone.utc).isoformat()
def utc(x):
 if isinstance(x,(int,float)):return dt.datetime.fromtimestamp(x,dt.timezone.utc)
 d=dt.datetime.fromisoformat(x.replace('Z','+00:00'))
 if d.tzinfo is None:raise ValueError('naive_time')
 return d.astimezone(dt.timezone.utc)
def enc(x):return json.dumps(x,sort_keys=True,allow_nan=False).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def atom(path,body):
 p=path.with_suffix(path.suffix+'.tmp');p.write_bytes(body);p.replace(path)
def read(path,cap=8*1048576):
 if path.stat().st_size>cap:raise ValueError('snapshot_size')
 return path.read_bytes()
def text(x):return b''.join(x.filled(b'').reshape(-1).tolist()).decode(errors='replace').strip('\x00 ')
def parse_omo(raw):
 with gzip.GzipFile(fileobj=io.BytesIO(raw)) as z:data=z.read(64*1048576+1)
 if len(data)>64*1048576:raise ValueError('decompression_limit')
 result=[]
 with netCDF4.Dataset('memory',memory=data) as d:
  if d['temperature'].units.lower()!='kelvin':raise ValueError('unexpected_temperature_unit')
  # Decode the arrays once: no per-station repeated full-file scans.
  ids=d['stationId'][:];temps=d['temperature'][:];times=d['observationTime'][:];qc=d['temperatureDD'][:]
  for i,x in enumerate(ids):
   s=text(x)
   if s not in STATIONS or np.ma.is_masked(temps[i]) or np.ma.is_masked(times[i]):continue
   result.append(dict(source='omo',station=s,observation_time=utc(float(times[i])).isoformat(),temperature_c=round(float(temps[i])-273.15,3),qc=bytes(qc[i]).decode(),identity='EXACT_STATION_CODE_NOT_SETTLEMENT_AUTHORITY'))
 return result

def fetch_omo(out,clock,slot):
 hour=clock-dt.timedelta(hours=slot);url=BASE+hour.strftime('%Y%m%d_%H00.gz');p=out/f'cache_{slot}.gz';mp=out/f'cache_{slot}.json'
 meta=json.loads(mp.read_bytes()) if mp.exists() else {};headers={'User-Agent':'Polymeteo-OMO-shadow/1.0'}
 if meta.get('url')==url and p.exists():
  if meta.get('etag'):headers['If-None-Match']=meta['etag']
  if meta.get('last_modified'):headers['If-Modified-Since']=meta['last_modified']
 receipt=dict(source='omo',url=url,request_time=now(),status=None)
 try:
  try:
   with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=8) as response:
    if response.url!=url:raise ValueError('unexpected_redirect')
    raw=response.read(5*1048576+1)
    if len(raw)>5*1048576:raise ValueError('download_limit')
    receipt.update(status=response.status,received_time=now(),payload_sha256=sha(raw),bytes=len(raw))
    records=parse_omo(raw)
    atom(p,raw);atom(mp,enc(dict(url=url,etag=response.headers.get('ETag'),last_modified=response.headers.get('Last-Modified'),sha256=sha(raw))))
  except urllib.error.HTTPError as e:
   if e.code!=304:raise
   raw=read(p,5*1048576)
   if sha(raw)!=meta.get('sha256'):raise ValueError('cache_hash_mismatch')
   receipt.update(status=304,received_time=now(),payload_sha256=sha(raw),bytes=0)
   records=parse_omo(raw)
  for r in records:r.update(available_at=receipt['received_time'],provenance_sha256=receipt['payload_sha256'],time_basis='OUR_HTTP_RECEIPT')
  return receipt,records
 except Exception as e:
  receipt.update(status=getattr(e,'code',None),received_time=now(),error=type(e).__name__)
  return receipt,[]

def existing(root,clock):
 result=[];receipts=[]
 for family,path in [('us',root/'outputs/us_official_source_snapshot.json'),('wu',root/'outputs'/('wu_fast_current_'+clock.date().isoformat()+'.json'))]:
  receipt=dict(source=family,path=str(path),read_at=now())
  try:
   raw=read(path);d=json.loads(raw);h=sha(raw);receipt.update(status='READ',payload_sha256=h,snapshot_at=d.get('generated_at_utc'))
   if family=='us':
    for row in d['rows']:
     if row['station'] not in STATIONS:continue
     for source in ['awc','nws']:
      p=row.get(source)
      if not p:continue
      result.append(dict(source=source,station=row['station'],observation_time=p.get('observation_utc'),temperature_c=p.get('temp_c'),available_at=row.get('captured_at_utc',d['generated_at_utc']),qc=None,identity='EXISTING_COLLECTOR_STATION_MAPPING',time_basis='AGGREGATE_COLLECTOR_SNAPSHOT_NOT_HTTP_RECEIPT',provenance_sha256=h))
   else:
    for station,p in d.get('stations',{}).items():
     if station not in STATIONS or p.get('fetch_status')!='ok':continue
     if p.get('station')!=station:continue
     result.append(dict(source='wu_context',station=station,observation_time=p.get('observed_at_utc'),temperature_c=p.get('temp_c'),available_at=p.get('received_at_utc'),qc=None,identity=p.get('operational_observation_identity_status','UNPROVEN'),settlement_identity=p.get('event_source_contract_status'),time_basis='EXISTING_WU_RECEIPT_STATION_IDENTITY_NOT_PROMOTED',provenance_sha256=h))
  except Exception as e:receipt.update(status='UNAVAILABLE',error=type(e).__name__)
  receipts.append(receipt)
 return receipts,result

def record(db,r,poll,clock,initial):
 try:
  ob=utc(r['observation_time']);available=utc(r['available_at']);temp=r['temperature_c']
  if not isinstance(temp,(int,float)) or not math.isfinite(temp) or not -90<=temp<=65:raise ValueError('temperature')
  if not ob<=available<=clock:raise ValueError('clocks')
  if r['station'] not in STATIONS:raise ValueError('scope')
 except (ValueError,TypeError,KeyError):return 'rejected'
 r=dict(r,observation_time=ob.isoformat(),available_at=available.isoformat())
 key=sha(enc([r['source'],r['station'],r['observation_time'],temp,r.get('qc')]))
 old=db.execute('SELECT 1 FROM records WHERE id=?',(key,)).fetchone()
 if old:return 'duplicate'
 previous=db.execute('SELECT max(available_at) FROM records WHERE source=? AND station=? AND observation=?',(r['source'],r['station'],r['observation_time'])).fetchone()[0]
 prior_source=db.execute('SELECT 1 FROM records WHERE source=? AND station=? AND poll!=? LIMIT 1',(r['source'],r['station'],poll)).fetchone()
 r.update(first_seen_by_experiment=clock.isoformat(),initial_left_censored=initial or prior_source is None,correction_or_qc_revision=previous is not None,poll_id=poll)
 db.execute('INSERT INTO records VALUES(?,?,?,?,?,?,?,?)',(key,r['source'],r['station'],r['observation_time'],r['available_at'],clock.isoformat(),poll,enc(r)))
 return 'new'

def run(root,out):
 out.mkdir(parents=True,exist_ok=True);started=time.monotonic()
 with (out/'run.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  identity=sha(Path(__file__).read_bytes());clock=dt.datetime.now(dt.timezone.utc);poll=now()
  with sqlite3.connect(out/'journal.sqlite',timeout=2) as db:
   db.executescript('CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT); CREATE TABLE IF NOT EXISTS polls(id TEXT PRIMARY KEY,body BLOB); CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY,source TEXT,station TEXT,observation TEXT,available_at TEXT,first_seen TEXT,poll TEXT,body BLOB); CREATE INDEX IF NOT EXISTS rec_latest ON records(source,station,observation);')
   meta=dict(db.execute('SELECT k,v FROM meta'));initial=not meta
   if meta and meta['identity']!=identity:raise ValueError('NEW_EPOCH_REQUIRED')
   if not meta:
    meta=dict(identity=identity,activation=poll);db.executemany('INSERT INTO meta VALUES(?,?)',meta.items());db.commit()
   page=db.execute('PRAGMA page_size').fetchone()[0];db.execute('PRAGMA max_page_count='+str(192*1048576//page))
   if db.execute('PRAGMA page_count').fetchone()[0]*page>160*1048576:raise ValueError('STORAGE_LIMIT_NO_HISTORY_DELETION')
   receipts=[];records=[]
   for slot in [0,1]:
    receipt,rr=fetch_omo(out,clock,slot);receipts.append(receipt);records.extend(rr)
   er,rr=existing(root,dt.datetime.now(dt.timezone.utc));receipts.extend(er);records.extend(rr)
   finished=dt.datetime.now(dt.timezone.utc);counts=dict(new=0,duplicate=0,rejected=0)
   for r in records:counts[record(db,r,poll,finished,initial)]+=1
   db.execute('INSERT INTO polls VALUES(?,?)',(poll,enc(dict(receipts=receipts,counts=counts,completed_at=finished.isoformat()))));db.commit()
   cities=[]
   for station in STATIONS:
    sources={}
    for source in ['omo','awc','nws','wu_context']:
     row=db.execute('SELECT body FROM records WHERE source=? AND station=? ORDER BY observation DESC,first_seen DESC LIMIT 1',(source,station)).fetchone()
     if row:
      r=json.loads(row[0]);sources[source]=dict(observation_time=r['observation_time'],temperature_c=r['temperature_c'],age_seconds=(finished-utc(r['observation_time'])).total_seconds(),first_seen=r['first_seen_by_experiment'],available_at=r['available_at'],qc=r.get('qc'),identity=r['identity'],time_basis=r['time_basis'],initial_left_censored=r['initial_left_censored'])
    a=sources.get('omo');n=sources.get('nws')
    cities.append(dict(station=station,sources=sources,omo_observation_time_lead_vs_nws_seconds=(utc(a['observation_time'])-utc(n['observation_time'])).total_seconds() if a and n else None))
   report=dict(schema_version='omo_source_experiment_v1',generated_at_utc=finished.isoformat(),identity=identity,activation_utc=meta['activation'],polls=db.execute('SELECT count(*) FROM polls').fetchone()[0],records=db.execute('SELECT count(*) FROM records').fetchone()[0],counts=counts,latest_receipts=receipts,cities=cities,elapsed_seconds=time.monotonic()-started,
    status='DEGRADED' if any(r.get('error') for r in receipts) else 'COLLECTING',decision_influence=False,orders_sent=False,telegram_sent=False,
    comparison_scope='OMO HTTP vs existing AWC/NWS snapshots and WU context; no additional AWC/NWS/WU calls',
    limitations=['WU station identity not promoted; context only','No orderbook capture, no executable trade or profit proof','Snapshot comparison not exact provider publication latency','Historical initial OMO rows left censored','No full historical NetCDF archive: extracted records and payload hashes retained; only two cached raw files','Do not count calendar days as complete experiment days without coverage checks'])
   atom(out/'latest.json',enc(report));return report
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 try:
  r=run(a.root,a.output);print(json.dumps({k:r[k] for k in ['generated_at_utc','status','polls','records','counts','elapsed_seconds']}))
 except Exception as e:
  a.output.mkdir(parents=True,exist_ok=True);atom(a.output/'last_failure.json',enc(dict(at=now(),error=type(e).__name__,reason=str(e)[:180])));raise
