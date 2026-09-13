#!/usr/bin/env python3
"""Historical sampled heating/peak targets; no trading or source substitution."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime,timedelta,timezone
import gzip,hashlib,json,math,re,sys,tarfile
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.active_station_scope_v1 import PAUSED_STATIONS
from core.free_market_model_v2 import fingerprint,utc
from core.intraday_source_analog_v1 import training_record


def require(ok,reason):
 if not ok:raise ValueError(reason)


def quantile(xs,q):
 if not xs:return None
 a=sorted(xs);i=(len(a)-1)*q;l=int(i);return a[l]+(a[min(l+1,len(a)-1)]-a[l])*(i-l)


def parse_day(raw,name,stations):
 match=re.search(r'(?:wu_web_)?([a-zA-Z0-9]{4})_(\d{4}-\d{2}-\d{2})(?:[^0-9]|$)',Path(name).name)
 require(match is not None,'filename_station_date_missing');station,day=match[1].upper(),match[2]
 require(station in stations and station not in PAUSED_STATIONS and station!='HKO','station_outside_scope')
 payload=json.loads(raw);metadata=payload['metadata'];unit=metadata['units'];require(unit in ('e','m'),'native_unit_unknown')
 require(metadata.get('status_code')==200,'source_response_failed')
 require(str(metadata.get('location_id','')).split(':')[0].upper()==station,'payload_station_mismatch')
 zone=ZoneInfo(stations[station]['tz']);points={};ignored=0
 for row in payload['observations']:
  require(str(row.get('obs_id') or row.get('key') or '').upper()==station,'observation_station_mismatch')
  if row.get('temp') is None:ignored+=1;continue
  at=datetime.fromtimestamp(float(row['valid_time_gmt']),timezone.utc)
  if at.astimezone(zone).date().isoformat()!=day:continue
  temp=float(row['temp']);temp=(temp-32)*5/9 if unit=='e' else temp
  require(math.isfinite(temp) and -90<=temp<=65,'invalid_temperature')
  if at.isoformat() in points:require(abs(points[at.isoformat()]-temp)<1e-8,'conflicting_same_time_observation')
  points[at.isoformat()]=temp
 require(points,'no_matching_day_samples')
 start=datetime.combine(datetime.fromisoformat(day).date(),datetime.min.time(),zone).astimezone(timezone.utc);end=start.astimezone(zone)+timedelta(days=1);end=end.astimezone(timezone.utc)
 ordered=sorted(points.items());times=[start]+[utc(t) for t,_ in ordered]+[end];gap=max((b-a).total_seconds()/60 for a,b in zip(times,times[1:]))
 return dict(station=station,city=stations[station]['city'],local_date=day,timezone=str(zone),native_unit='F' if unit=='e' else 'C',
  points=ordered,sample_count=len(ordered),max_gap_minutes=gap,full_sampled_day=gap<=90,
  response_sha256=hashlib.sha256(raw).hexdigest(),source=name,missing_temp_rows=ignored,
  raw_metadata_transaction_id=metadata.get('transaction_id'),operational_receipt_attested=False)


def features_and_labels(day):
 points=day['points'];zone=ZoneInfo(day['timezone']);maximum=max(v for _,v in points);peak=[utc(t).astimezone(zone) for t,v in points if abs(v-maximum)<1e-8]
 day_summary={k:v for k,v in day.items() if k!='points'}
 day_summary.update(sampled_final_high_c=maximum,first_peak_local=peak[0].isoformat(),last_peak_local=peak[-1].isoformat(),
  first_peak_hour=peak[0].hour+peak[0].minute/60,last_peak_hour=peak[-1].hour+peak[-1].minute/60,continuous_maximum_proven=False)
 cases=[]
 for hour in [6,9,12,15,18,21]:
  at=datetime.combine(datetime.fromisoformat(day['local_date']).date(),datetime.min.time(),zone)+timedelta(hours=hour)
  before=[(t,v) for t,v in points if utc(t)<=at];after=[(t,v) for t,v in points if utc(t)>at]
  if not before or not after or (at-utc(before[-1][0])).total_seconds()>90*60:continue
  high=max(v for _,v in before);current=before[-1][1];remaining=max(v for _,v in after);last_record=min(utc(t) for t,v in before if v==high)
  cases.append(dict(station=day['station'],city=day['city'],local_date=day['local_date'],month=day['local_date'][:7],local_hour=hour,
   feature_cutoff_utc=at.astimezone(timezone.utc).isoformat(),high_so_far_c=high,current_c=current,cooling_from_high_c=high-current,
   hours_since_first_current_high=(at-last_record).total_seconds()/3600,remaining_sampled_peak_c=remaining,
   remaining_gain_c=max(0.,remaining-high),new_record_later=remaining>high+1e-8,at_least_one_c_gain=remaining>=high+1.-1e-8,
   final_first_peak_local=peak[0].isoformat(),source_response_sha256=day['response_sha256'],
   evidence_class='retrospective_observation_path_not_historical_receipt_replay',source_family='wu_history',
   continuous_maximum_proven=False,operational_receipt_attested=False,economic_eligible=False))
 return day_summary,cases


def group_stats(cases):
 return dict(cases=len(cases),station_days=len({(r['station'],r['local_date']) for r in cases}),
  new_record_days=sum(r['new_record_later'] for r in cases),at_least_one_c_days=sum(r['at_least_one_c_gain'] for r in cases),
  probability_new_record=sum(r['new_record_later'] for r in cases)/len(cases),
  median_remaining_gain_c=median(r['remaining_gain_c'] for r in cases),p90_remaining_gain_c=quantile([r['remaining_gain_c'] for r in cases],.9))


def build(server_tar,output):
 require(not output.exists(),'output_exists');stations={r['icao']:r for r in json.loads((ROOT/'config/free_forecast_plan_v1.json').read_text())['stations']}
 days=defaultdict(list);rejects=[];input_receipts=[]
 def consume(raw,name):
  require(len(raw)<=2000000,'raw_file_size');entry=dict(path=name,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest());input_receipts.append(entry)
  try:r=parse_day(raw,name,stations);days[r['station'],r['local_date']].append(r)
  except (ValueError,KeyError,TypeError,OverflowError) as e:rejects.append(dict(path=name,reason=str(e)))
 for p in sorted((ROOT/'data').glob('*/raw/wu_web_*.json')):consume(p.read_bytes(),str(p.relative_to(ROOT)))
 with tarfile.open(server_tar) as tar:
  manifest=json.load(tar.extractfile('receipt.json'))
  for e in manifest['files']:
   if not e['path'].startswith('peak_shift_wu_raw_'):continue
   raw=tar.extractfile(e['path']).read();require(len(raw)==e['bytes'] and hashlib.sha256(raw).hexdigest()==e['sha256'],'remote_receipt_mismatch')
   consume(raw,'server68/'+e['path'])
 summaries=[];cases=[];conflicts=[]
 for key,versions in sorted(days.items()):
  observed=defaultdict(list)
  for r in versions:
   for t,v in r['points']:observed[t].append(v)
  if any(max(v)-min(v)>1e-8 for v in observed.values()):
   conflicts.append(dict(station=key[0],local_date=key[1],reason='different_temperature_versions',sources=[v['source'] for v in versions]));continue
  # Select one complete response; never fill gaps by mixing receipts or products.
  chosen=min(versions,key=lambda r:(not r['full_sampled_day'],-r['sample_count'],r['source']))
  if not chosen['full_sampled_day']:
   rejects.append(dict(path=chosen['source'],reason='incomplete_sampled_day',max_gap_minutes=chosen['max_gap_minutes']));continue
  summary,rows=features_and_labels(chosen);summary['same_station_day_files']=len(versions);summaries.append(summary);cases.extend(rows)
 grouped=defaultdict(list);profiles=defaultdict(list)
 for r in cases:grouped[r['station'],r['month'],r['local_hour']].append(r)
 for r in summaries:profiles[r['station'],r['local_date'][:7]].append(r)
 profile_rows=[dict(station=k[0],month=k[1],city=v[0]['city'],days=len(v),first_peak_p10_hour=quantile([r['first_peak_hour'] for r in v],.1),first_peak_p50_hour=quantile([r['first_peak_hour'] for r in v],.5),first_peak_p90_hour=quantile([r['first_peak_hour'] for r in v],.9),last_peak_p50_hour=median(r['last_peak_hour'] for r in v),night_peak_days=sum(r['first_peak_hour']<6 or r['first_peak_hour']>=21 for r in v)) for k,v in sorted(profiles.items())]
 stats=[dict(station=k[0],month=k[1],local_hour=k[2],**group_stats(v)) for k,v in sorted(grouped.items())]
 # Original receipt-aware archive records remain a separate evidence cohort.
 p=json.loads((ROOT/'config/intraday_source_analog_v1.json').read_text());dataset=ROOT/'outputs/profit_causal_dataset_v1_2026-09-08/hko_adapter_repaired/cases.jsonl.gz'
 require(hashlib.sha256(dataset.read_bytes()).hexdigest()==p['source_dataset_sha256'],'causal_dataset_sha')
 causal=[];proxy=[];causal_reject=Counter()
 with gzip.open(dataset,'rt') as f:
  for line in f:
   try:r=training_record(json.loads(line),p)
   except (ValueError,KeyError,TypeError) as e:causal_reject[str(e)]+=1;continue
   r['target_semantics']='remaining_gain_same_WU_source' if r['family']=='wu_web_history_station_observations' else 'NOAA_final_minus_WU_high_mixed_error'
   (causal if r['family']=='wu_web_history_station_observations' else proxy).append(r)
 report=dict(schema_version='historical_heating_peak_dataset_v1',input_files=len(input_receipts),accepted_station_days=len(summaries),stations=len({r['station'] for r in summaries}),
  first_date=min(r['local_date'] for r in summaries),last_date=max(r['local_date'] for r in summaries),hourly_cases=len(cases),
  exclusions=dict(Counter(r['reason'] for r in rejects)),conflicting_station_days=len(conflicts),
  causal_WU_cases=len(causal),causal_WU_station_days=len({(r['station'],r['target_date']) for r in causal}),causal_WU_dates=len({r['target_date'] for r in causal}),
  NOAA_proxy_cases=len(proxy),causal_exclusions=dict(causal_reject),
  profiles=profile_rows,station_month_hour_statistics=stats,
  after_cooling_by_hour={str(h):group_stats(v) for h in [6,9,12,15,18,21] if (v:=[r for r in cases if r['local_hour']==h and r['cooling_from_high_c']>=1.-1e-8])},
  raw_source_scope='WU historical; not METAR coefficients',retrospective_profiles_not_independent_validation=True,
  receipt_aware_scope='archive clocks as recorded, not independently attested',weights_fitted=False,weights_deployed=False,profit_verified=False)
 output.mkdir(parents=True)
 for name,data in [('days',summaries),('weather_cases',cases),('causal_WU_cases',causal),('NOAA_proxy_cases',proxy),('input_receipts',input_receipts),('rejections',rejects),('conflicts',conflicts)]:
  raw=b''.join(json.dumps(r,sort_keys=True,allow_nan=False).encode()+b'\n' for r in data);(output/(name+'.jsonl.gz')).write_bytes(gzip.compress(raw,mtime=0))
 (output/'report.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
 print(json.dumps({k:v for k,v in report.items() if k not in ['profiles','station_month_hour_statistics']},indent=2))

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--server-tar',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();build(a.server_tar,a.output)
