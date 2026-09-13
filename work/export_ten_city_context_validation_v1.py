#!/usr/bin/env python3
"""Bounded read-only extraction to stdout; run against authoritative runtime root."""
import argparse,gzip,hashlib,json,sqlite3
from datetime import datetime,timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ZONES={'WSSS':'Asia/Singapore','EFHK':'Europe/Helsinki','EHAM':'Europe/Amsterdam',
       'LTFM':'Europe/Istanbul','HKO':'Asia/Hong_Kong','KAUS':'America/Chicago',
       'KHOU':'America/Chicago','KORD':'America/Chicago','KSEA':'America/Los_Angeles','KATL':'America/New_York'}


def export(root):
    def ro(name):
        db=sqlite3.connect((root/'outputs'/name/'journal.sqlite').resolve().as_uri()+'?mode=ro',uri=True,timeout=2)
        db.execute('PRAGMA query_only=ON')
        return db
    a,b=ro('five_city_pilot_v2'),ro('five_city_observation_pilot_v1')
    cases=[];seen=set();runs=0
    try:
        for rid,at,blob in a.execute('select id,source_at,body from runs order by source_at limit 10000'):
            runs+=1;v=json.loads(gzip.decompress(blob))
            raw=b.execute('select report from runs where id=?',(rid,)).fetchone()
            if not raw:continue
            old={r['station']:r for r in json.loads(gzip.decompress(raw[0]))['rows']}
            for row in v['rows']:
                s=row['station']
                if s not in ZONES:continue
                day=row['local_date'];key=(s,day,datetime.fromisoformat(at).astimezone(ZoneInfo(ZONES[s])).hour)
                if key in seen:continue
                seen.add(key);orig=old.get(s,{})
                cases.append(dict(station=s,day=day,cutoff=at,ready=v.get('v2_ready_utc'),mode=v.get('mode'),
                    source_run_id=rid,model=row.get('model_response'),
                    original={k:orig.get(k) for k in ['current','existing_model_weather','context']},
                    source_sha256=hashlib.sha256(blob+raw[0]).hexdigest()))
    finally:a.close();b.close()
    p=json.loads((root/'outputs/atomic_probability_passport/latest.json').read_bytes())
    events=p['events'];events=list(events.values()) if isinstance(events,dict) else events
    selected=[{k:e.get(k) for k in ['icao','local_date','captured_at_utc','model','weather','final_bucket_probabilities']} for e in events if e.get('icao') in ZONES]
    l=json.loads((root/'outputs/official_weather_closeouts/latest.json').read_bytes())
    return dict(exported_at_utc=datetime.now(timezone.utc).isoformat(),source_runs=runs,
        export_limit_reached=runs==10000,
        selection='first_saved_run_per_station_local_day_hour_before_label_join',cases=cases,
        current_events=selected,passport_generated_at_utc=p.get('generated_at_utc'),
        labels={k:v for k,v in l['passports'].items() if k.split('|')[0] in ZONES},labels_generated_at_utc=l.get('generated_at_utc'))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);a=p.parse_args()
    print(json.dumps(export(a.root),allow_nan=False))
