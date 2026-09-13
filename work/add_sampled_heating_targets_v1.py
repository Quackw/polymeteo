"""Future same-source observations label a sampled target, never continuous truth."""
import argparse,collections,gzip,json,sqlite3
from datetime import datetime,timedelta,time
from pathlib import Path
from zoneinfo import ZoneInfo
from work.record_ten_city_weather_validation_v2 import ZONES


def clock(x):return datetime.fromisoformat(x.replace('Z','+00:00'))
def run(dbpath,input_path,output):
 series=collections.defaultdict(dict);conflicts=set();current={};asof=None
 with sqlite3.connect(dbpath.resolve().as_uri()+'?mode=ro',uri=True) as db:
  for received,blob in db.execute('SELECT received,body FROM captures ORDER BY received'):
   asof=clock(received)
   c=json.loads(gzip.decompress(blob))
   for e in c['events']:
    s=e['icao'];f=((e.get('weather') or {}).get('heating_inputs') or {}).get('fields',{}).get('temperature_c') or {}
    try:
     ob=clock(f['observed_at_utc']);rc=clock(f['received_at_utc']);cap=clock(e['captured_at_utc']);known=clock(received);v=f['value'];source=f['source']
     if not (f['station']==s and source and ob<=rc<=cap<=known and isinstance(v,(float,int)) and not isinstance(v,bool)):continue
     day=ob.astimezone(ZoneInfo(ZONES[s])).date().isoformat()
     if day!=e['local_date']:continue
     key=(s,day,source);stamp=ob.isoformat()
     if stamp in series[key] and series[key][stamp]['temperature_c']!=v:conflicts.add(key)
     series[key].setdefault(stamp,dict(observed_at=stamp,known_at=max(rc,known).isoformat(),temperature_c=v))
     current[(s,day,cap.isoformat())]=(source,stamp)
    except (KeyError,ValueError,TypeError):continue
 count=0;total=0
 with input_path.open() as inp,output.open('w') as out:
  for line in inp:
   r=json.loads(line);total+=1;k=(r['station'],r['day'],clock(r['cutoff']).isoformat());origin=current.get(k)
   target=dict(status='NO_SAME_SOURCE_FUTURE_SERIES',continuous_daily_peak_proven=False)
   if origin:
    source,stamp=origin;key=(r['station'],r['day'],source);past=series[key][stamp]
    future=[x for x in series[key].values() if clock(x['observed_at'])>clock(r['cutoff'])]
    if future and key not in conflicts:
     peak=max(future,key=lambda x:(x['temperature_c'],-clock(x['observed_at']).timestamp()))
     target.update(status='SAMPLED_FUTURE_TARGET_ONLY',source=source,
       future_sample_max_c=peak['temperature_c'],gain_above_current_c=max(0,peak['temperature_c']-past['temperature_c']),
       sampled_future_peak_at=peak['observed_at'],samples=len(future),last_observation=max(x['observed_at'] for x in future),
       target_available_at=max(x['known_at'] for x in future),complete_day_proven=False)
     cutoff=clock(r['cutoff']);end=datetime.combine(datetime.fromisoformat(r['day']).date()+timedelta(days=1),time(),ZoneInfo(ZONES[r['station']]))
     points=sorted(clock(x['observed_at']) for x in future)
     gaps=[(points[0]-cutoff).total_seconds()]+[(b-a).total_seconds() for a,b in zip(points,points[1:])]+[(end-points[-1]).total_seconds()]
     max_gap=max(gaps)
     target.update(local_day_ended=bool(asof and asof>=end),max_unobserved_gap_seconds=max_gap,
       sampled_window_coverage_pass=bool(asof and asof>=end and max_gap<=2100),
       coverage_policy='ended_local_day_max_gap_35min_sampling_only')
     count+=1
   r['sampled_heating_target']=target;out.write(json.dumps(r,allow_nan=False)+'\n')
 return dict(rows=total,sampled_targets=count,continuous_peak_targets=0,weights_deployed=False)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for k in ('database','input','output'):p.add_argument('--'+k,required=True,type=Path)
 a=p.parse_args();print(json.dumps(run(a.database,a.input,a.output)))
