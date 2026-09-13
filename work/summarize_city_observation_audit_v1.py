"""Reproducible descriptive audit. No trading eligibility or uptime claim."""
from collections import defaultdict
from datetime import datetime, timezone
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics
import sys
from zoneinfo import ZoneInfo

def dt(v):
    return datetime.fromisoformat(v.replace('Z','+00:00'))

def quantile(values, p):
    return round(sorted(values)[max(0, math.ceil(len(values)*p)-1)], 2) if values else None

def age(at, observed):
    return round((at-dt(observed)).total_seconds()/60,2) if observed else None

root=Path(sys.argv[1]); probe=json.loads((root/'probe_v1.json').read_text())
now=dt(probe['collected_at_utc']); groups=defaultdict(list); receipts={r['name']:r for r in probe['receipts']}
for r in probe['receipts']:
    if r['status']!='ok':continue
    assert hashlib.sha256(r['body'].encode()).hexdigest()==r['sha256'], 'body hash'
    if not r['name'].startswith('awc24_'):continue
    data=json.loads(r['body']);assert len(data)<400, 'possibly truncated AWC response'
    requested=set(r['name'].removeprefix('awc24_').split('_'))
    for record in data:
        assert record['icaoId'] in requested, 'unexpected station'
        if isinstance(record.get('temp'),(int,float)) and math.isfinite(record['temp']):
            record['_query_received']=r['received_at_utc'];groups[record['icaoId']].append(record)

rows=[];generation=dt(probe['passport']['generated_at_utc'])
for station in probe['stations']:
    s=station['icao'];data=groups[s];times=sorted(set(r['obsTime'] for r in data))
    lags=[];bad=0
    for r in data:
        lag=(dt(r['receiptTime']).timestamp()-r['obsTime'])/60
        if lag<0 or dt(r['receiptTime'])>dt(r['_query_received']):bad+=1
        else:lags.append(lag)
    gaps=[(b-a)/60 for a,b in zip(times,times[1:])]
    row=dict(station=s,city=station['city'],temperature_records=len(data),unique_observation_times=len(times),
        history_span_hours=round((times[-1]-times[0])/3600,2) if times else None,
        cadence_p50_min=quantile(gaps,.5),cadence_p95_min=quantile(gaps,.95),max_gap_min=max(gaps) if gaps else None,
        provider_lag_p50_min=quantile(lags,.5),provider_lag_p95_min=quantile(lags,.95),invalid_receipt_clocks=bad,
        latest_awc_age_min=round((now.timestamp()-times[-1])/60,2) if times else None,
        txt_status=receipts.get('txt_'+s,{}).get('status','not_applicable'),txt_latest_age_min=None)
    txt=receipts.get('txt_'+s,{})
    if txt.get('status')=='ok':
        lines=txt['body'].splitlines();assert any(line.startswith(s+' ') for line in lines), 'TXT station'
        stamp=datetime.strptime(lines[0],'%Y/%m/%d %H:%M').replace(tzinfo=timezone.utc)
        row['txt_latest_age_min']=round((now-stamp).total_seconds()/60,2)
    day=generation.astimezone(ZoneInfo(station['tz'])).date().isoformat()
    ev=next((e for e in probe['passport']['events'] if e['station']==s and e['local_date']==day),None)
    row.update(passport_event_present=ev is not None,passport_weather_age_min=None,passport_aviation_age_min=None,passport_source=None)
    if ev:
        row.update(passport_weather_age_min=age(generation,ev['weather']['source_observed_at_utc']),
            passport_aviation_age_min=age(generation,ev['aviation']['observation_utc']),passport_source=ev['weather']['source'])
    if s=='HKO':
        h=json.loads(receipts['hko_current']['body']);temperatures=h['temperature']
        hko=next(x for x in temperatures['data'] if x['place']=='Hong Kong Observatory')
        row.update(hko_temp_c=hko['value'],hko_observation_at=temperatures['recordTime'],
            hko_age_min=age(now,temperatures['recordTime']),candidate_band='SEPARATE_HKO_PRODUCT')
    elif len(times)<20 or row['history_span_hours']<20 or row['max_gap_min']>90 or bad:
        row['candidate_band']='GAPS_OR_LIMITED_EVIDENCE'
    elif row['cadence_p50_min']<=30 and row['provider_lag_p95_min']<=10 and row['txt_latest_age_min']<=60:
        row['candidate_band']='GOOD_EXTERNAL_24H'
    else:row['candidate_band']='SLOWER_OR_DELAYED_EXTERNAL'
    rows.append(row)
(root/'cities.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')
fields=list(dict.fromkeys(k for r in rows for k in r))
with (root/'cities.csv').open('w') as f:
    w=csv.DictWriter(f,fields);w.writeheader();w.writerows(rows)
summary=dict(collected_at_utc=probe['collected_at_utc'],stations=len(rows),valid_temperature_records=sum(len(v) for v in groups.values()),
    receipt_count=len(probe['receipts']),http_successes=sum(r['status']=='ok' for r in probe['receipts']),
    good_external=[r['station'] for r in rows if r['candidate_band']=='GOOD_EXTERNAL_24H'],
    stale_passport_weather_over90=[r['station'] for r in rows if (r['passport_weather_age_min'] or 0)>90],
    stale_passport_aviation_over90=[r['station'] for r in rows if (r['passport_aviation_age_min'] or 0)>90],
    evidence_scope='one public availability sweep plus retained 24h provider observation/receipt history; not prospective uptime',
    input_sha256=hashlib.sha256((root/'probe_v1.json').read_bytes()).hexdigest(),runtime_mutated=False)
(root/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary,indent=2))
for r in rows:
    print(r['station'],r['city'],r['candidate_band'],'N',r['unique_observation_times'],'gap',r['cadence_p50_min'],r['max_gap_min'],'lag95',r['provider_lag_p95_min'],'internal',r['passport_weather_age_min'])
