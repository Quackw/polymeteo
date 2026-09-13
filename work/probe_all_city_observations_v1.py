"""Read-only bounded remote probe; JSON to stdout, no runtime mutations.

Run over SSH stdin on the verified observation server. Archive output locally.
AWC 24-hour records measure historical provider receipt lag, not our ingest lag.
"""
import concurrent.futures as cf
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
import urllib.parse
import urllib.request

ROOT = Path('/opt/weather-hunt/new-chat')
START = time.monotonic()


def now():
    return datetime.now(timezone.utc).isoformat()


def fetch(job):
    name, url, cap = job
    r = dict(name=name, url=url, requested_at_utc=now(), status='unavailable')
    if time.monotonic() - START > 300:
        return dict(r, reason='total_time_budget')
    begin = time.monotonic()
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'POLYMETEO bounded observation audit (no trading)'})
        with urllib.request.urlopen(req, timeout=12) as response:
            body = response.read(cap + 1)
            if len(body) > cap:
                raise ValueError('body_budget_exceeded')
            r.update(http_status=response.status, body=body.decode('utf-8-sig'),
                     sha256=hashlib.sha256(body).hexdigest(), bytes=len(body), status='ok')
    except Exception as exc:
        r['reason'] = type(exc).__name__ + ': ' + str(exc)
    r.update(received_at_utc=now(), request_seconds=round(time.monotonic()-begin, 3))
    return r


plan = json.loads((ROOT/'config/free_forecast_plan_v1.json').read_text())
stations = plan['stations']
airports = [s['icao'] for s in stations if s['icao'] != 'HKO']
assert len(airports) == 48 and not {'ZSJN', 'ZHCC'}.intersection(airports)
jobs = []
for i in range(0, len(airports), 4):
    group = airports[i:i+4]
    query = urllib.parse.urlencode(dict(ids=','.join(group), format='json', hours=24))
    jobs.append(('awc24_'+'_'.join(group), 'https://aviationweather.gov/api/data/metar?'+query, 1500000))
for station in airports:
    jobs.append(('txt_'+station, 'https://tgftp.nws.noaa.gov/data/observations/metar/stations/'+station+'.TXT', 10000))
jobs.append(('hko_current', 'https://data.weather.gov.hk/weatherAPI/opendata/weather.php?dataType=rhrread&lang=en', 250000))
with cf.ThreadPoolExecutor(max_workers=3) as pool:
    receipts = list(pool.map(fetch, jobs))

path = ROOT/'outputs/atomic_probability_passport/latest.json'
assert path.stat().st_size < 20000000
raw = path.read_bytes()
passport = json.loads(raw)
surface = []
for e in passport.get('events', []):
    w = e.get('weather') or {}
    aviation = w.get('aviation_context') or {}
    wu = w.get('wu_intraday_settlement_station_observation') or {}
    surface.append(dict(station=e.get('icao'), local_date=e.get('local_date'),
        event_slug=e.get('event_slug'),
        weather={k:w.get(k) for k in ['current_temp_c','source','source_observed_at_utc','source_snapshot_utc','source_status','date_aligned']},
        aviation={k:aviation.get(k) for k in ['current_temp_c','observation_utc','source_first_seen_at_utc','source','wind_speed_knots','cloud_cover_category']},
        wu={k:wu.get(k) for k in ['fetched_at_utc','latest_observation_at_utc','status','station','local_date']}))
print(json.dumps(dict(schema_version='all_city_observation_probe_v1', collected_at_utc=now(),
    stations=stations, receipts=receipts, passport=dict(generated_at_utc=passport.get('generated_at_utc'),
    sha256=hashlib.sha256(raw).hexdigest(), events=surface),
    request_limit=61, parallelism=3, runtime_mutated=False), ensure_ascii=False))
