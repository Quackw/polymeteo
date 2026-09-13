#!/usr/bin/env python3
"""Isolated historical heating dataset. No trading imports or runtime writes."""
import re
import argparse,csv,datetime as dt,hashlib,io,json,math,statistics,time,urllib.request
from collections import defaultdict,Counter
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1]
STATIONS={'ATL':('KATL','America/New_York'),'MIA':('KMIA','America/New_York'),'DAL':('KDAL','America/Chicago'),'AUS':('KAUS','America/Chicago'),'HOU':('KHOU','America/Chicago')}
def sha(b):return hashlib.sha256(b).hexdigest()
def writecsv(p,rows):
 p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('w',newline='') as f:
  if rows:w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def temperature(row, station):
 metar=row.get('metar','').strip()
 if metar and metar.split()[0] != station:raise ValueError('raw_station_mismatch')
 try:
  value=float(row.get('tmpf','M'))
  if math.isfinite(value):return (value-32)*5/9,'tmpf'
 except ValueError:pass
 match=re.search(r'\bT([01])(\d{3})[01]\d{3}\b',metar)
 if match:return (-1 if match[1]=='1' else 1)*int(match[2])/10,'raw_metar_T_group'
 match=re.search(r'(?<!\S)(M?\d{2})/(?:M?\d{2}|//)(?!\S)',metar)
 if match:return float(match[1].replace('M','-')),'raw_metar_whole_degree'
 raise ValueError('missing_temperature')
def normalize(raw,receipt):
 result=[];bad=Counter()
 for row in csv.DictReader(io.StringIO(raw.decode())):
  sid=row.get('station','');sid=sid[1:] if sid.startswith('K') else sid
  if sid not in STATIONS:raise ValueError('unexpected_station:'+sid)
  station,tz=STATIONS[sid]
  try:
   t=dt.datetime.fromisoformat(row['valid'])
   t=t.replace(tzinfo=dt.timezone.utc) if t.tzinfo is None else t.astimezone(dt.timezone.utc)
   temp,method=temperature(row,station)
   if not math.isfinite(temp) or not -80<=temp<=60:raise ValueError('temperature')
   if not receipt['start']<=t.isoformat()<receipt['end']:raise ValueError('outside_request')
  except (ValueError,KeyError):bad['invalid_temperature_or_clock']+=1;continue
  local=t.astimezone(ZoneInfo(tz))
  result.append(dict(station=station,observed_at_utc=t.isoformat(),local_date=local.date().isoformat(),temperature_c=round(temp,5),wind_knots=row.get('sknt',''),wind_direction=row.get('drct',''),relative_humidity=row.get('relh',''),cloud_cover=row.get('skyc1',''),
    temperature_method=method,source='IEM_HFMETAR_report_type_1',downloaded_at_utc=receipt['received'],payload_sha256=receipt['sha256'],historical_availability_unknown=True))
 return result,dict(bad)
def build(rows):
 groups=defaultdict(dict);conflicts=set()
 for r in rows:
  key=r['station'],r['local_date'];ob=r['observed_at_utc']
  if ob in groups[key] and groups[key][ob]['temperature_c']!=r['temperature_c']:conflicts.add(key)
  groups[key][ob]=r
 examples=[];days=[];zones={v[0]:v[1] for v in STATIONS.values()}
 for (station,day),points in sorted(groups.items()):
  rr=sorted(points.values(),key=lambda r:r['observed_at_utc']);ts=[dt.datetime.fromisoformat(r['observed_at_utc']) for r in rr]
  start=dt.datetime.combine(dt.date.fromisoformat(day),dt.time(),ZoneInfo(zones[station]));end=start+dt.timedelta(days=1)
  seconds=(end.astimezone(dt.timezone.utc)-start.astimezone(dt.timezone.utc)).total_seconds();expected=round(seconds/300)
  gaps=[(ts[0]-start).total_seconds(),(end-ts[-1]).total_seconds()]+[(b-a).total_seconds() for a,b in zip(ts,ts[1:])]
  eligible=len(rr)>=.9*expected and max(gaps)<=1200 and (station,day) not in conflicts
  maximum=max(r['temperature_c'] for r in rr);peak=next(r['observed_at_utc'] for r in rr if r['temperature_c']==maximum)
  days.append(dict(station=station,local_date=day,observations=len(rr),expected_five_minute_records=expected,max_gap_seconds=max(gaps),eligible=eligible,conflicting_records=(station,day) in conflicts,sampled_daily_max_c=maximum,first_sampled_peak_utc=peak,official_final=False))
  if not eligible:continue
  for hour in range(8,21):
   cutoff=start+dt.timedelta(hours=hour);before=[r for r in rr if dt.datetime.fromisoformat(r['observed_at_utc'])<=cutoff];after=[r for r in rr if dt.datetime.fromisoformat(r['observed_at_utc'])>cutoff]
   if not before or not after:continue
   cur=before[-1]
   if (cutoff-dt.datetime.fromisoformat(cur['observed_at_utc'])).total_seconds()>900:continue
   high=max(r['temperature_c'] for r in before)
   prior=[r for r in before if dt.datetime.fromisoformat(r['observed_at_utc'])<=cutoff-dt.timedelta(hours=1)]
   trend=cur['temperature_c']-prior[-1]['temperature_c'] if prior and (cutoff-dt.timedelta(hours=1)-dt.datetime.fromisoformat(prior[-1]['observed_at_utc'])).total_seconds()<=900 else ''
   examples.append(dict(station=station,local_date=day,local_hour=hour,cutoff_utc=cutoff.astimezone(dt.timezone.utc).isoformat(),current_c=cur['temperature_c'],known_sampled_high_c=high,temperature_change_1h_c=trend,current_observed_at_utc=cur['observed_at_utc'],current_age_seconds=(cutoff-dt.datetime.fromisoformat(cur['observed_at_utc'])).total_seconds(),wind_direction=cur['wind_direction'] if 'wind_direction' in cur else '',wind_knots=cur['wind_knots'],relative_humidity=cur['relative_humidity'],cloud_cover=cur['cloud_cover'],target_remaining_gain_c=max(0,maximum-high),target_sampled_max_c=maximum,target_first_peak_utc=peak,target_is_official_final=False,availability_basis='observation_time_only_historical_not_executable'))
 return examples,days
def baseline(examples):
 dates=sorted({r['local_date'] for r in examples})
 if len(dates)<8:return dict(status='INSUFFICIENT_DAYS')
 split=dates[int(len(dates)*.75)];train=[r for r in examples if r['local_date']<split];test=[r for r in examples if r['local_date']>=split];groups=defaultdict(list)
 for r in train:groups[(r['station'],r['local_hour'])].append(r['target_remaining_gain_c'])
 artifact={s+'|'+str(h):dict(median_remaining_gain_c=statistics.median(v),training_examples=len(v)) for (s,h),v in groups.items()}
 errors=defaultdict(list);predictions=[]
 for r in test:
  v=groups.get((r['station'],r['local_hour']))
  if v:
   gain=statistics.median(v)
   errors[(r['station'],r['local_date'])].append((abs(gain-r['target_remaining_gain_c']),r['target_remaining_gain_c']))
   predictions.append(dict(station=r['station'],cutoff_utc=r['cutoff_utc'],local_date=r['local_date'],local_hour=r['local_hour'],predicted_sampled_max_c=r['known_sampled_high_c']+gain,target_sampled_max_c=r['target_sampled_max_c'],availability_basis=r['availability_basis']))
 scores=[]
 for station in sorted({k[0] for k in errors}):
  daily=[(statistics.mean(x[0] for x in v),statistics.mean(x[1] for x in v)) for k,v in errors.items() if k[0]==station]
  scores.append(dict(station=station,holdout_days=len(daily),median_gain_baseline_mae_c=statistics.mean(x[0] for x in daily),zero_further_gain_mae_c=statistics.mean(x[1] for x in daily)))
 return dict(status='HISTORICAL_BASELINE_ONLY',holdout_start=split,train_days=len({r['local_date'] for r in train}),test_days=len({r['local_date'] for r in test}),parameters=artifact,scores=scores,holdout_predictions=predictions,decision_influence=False,limitations='No forecast inputs, no settlement target, no market PnL. Chronological holdout, equal city-day weighting. Not a validated replacement for current model.')
def run(root,start,end,fetch):
 rawdir=root/'data/raw/iem_asos/us_heating_v1';rawdir.mkdir(parents=True,exist_ok=True);allrows=[];receipts=[];a=start
 while a<end:
  b=min(end,(a.replace(day=28)+dt.timedelta(days=4)).replace(day=1));path=rawdir/f'{a}_{b}.csv';meta=path.with_suffix('.receipt.json')
  query=[('station',s) for s in STATIONS]+[('data',v) for v in ['tmpf','sknt','drct','relh','skyc1','metar']]+[('report_type','1'),('sts',a.isoformat()+'T00:00:00Z'),('ets',b.isoformat()+'T00:00:00Z'),('tz','Etc/UTC'),('format','onlycomma'),('missing','M')]
  url='https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?'+urlencode(query)
  if not path.exists() or not meta.exists():
   if not fetch:raise ValueError('missing_raw_use_fetch')
   request=dt.datetime.now(dt.timezone.utc).isoformat()
   with urllib.request.urlopen(url,timeout=120) as r:
    raw=r.read(40*1048576+1);assert len(raw)<=40*1048576 and r.status==200
   receipt=dict(http_status=200,url=url,request=request,received=dt.datetime.now(dt.timezone.utc).isoformat(),sha256=sha(raw),start=a.isoformat()+'T00:00:00+00:00',end=b.isoformat()+'T00:00:00+00:00')
   parsed,_=normalize(raw,receipt)
   if not parsed:raise ValueError('empty_dataset')
   path.write_bytes(raw);meta.write_text(json.dumps(receipt,indent=2));time.sleep(1.1)
  raw=path.read_bytes();receipt=json.loads(meta.read_text());assert sha(raw)==receipt['sha256'];rows,bad=normalize(raw,receipt);allrows.extend(rows);receipts.append(dict(receipt,rows=len(rows),rejected=bad));print(a,b,len(rows),flush=True);a=b
 examples,days=build(allrows);model=baseline(examples)
 writecsv(root/'data/processed/station_observations/iem_us_heating_v1.csv',allrows)
 writecsv(root/'data/training/remaining_heating/iem_us_heating_v1.csv',examples)
 out=root/'reports/analysis/iem_us_heating_v1';out.mkdir(parents=True,exist_ok=True);writecsv(out/'day_coverage.csv',days)
 writecsv(out/'holdout_predictions.csv',model.pop('holdout_predictions',[]))
 (out/'baseline.json').write_text(json.dumps(model,indent=2));report=dict(start=str(start),end=str(end),raw_rows=len(allrows),examples=len(examples),station_days=len(days),eligible_days=sum(d['eligible'] for d in days),receipts=receipts,scores=model.get('scores'),decision_influence=False,official_targets_joined=False)
 (out/'latest.json').write_text(json.dumps(report,indent=2));print(json.dumps({k:v for k,v in report.items() if k!='receipts'}))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--start',type=dt.date.fromisoformat,required=True);p.add_argument('--end',type=dt.date.fromisoformat,required=True);p.add_argument('--fetch',action='store_true');a=p.parse_args();run(a.root,a.start,a.end,a.fetch)
