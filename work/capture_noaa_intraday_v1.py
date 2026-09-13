"""Bounded paper-only NOAA table collector; no orders or model modifications."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import threading
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

ROOT = Path(os.environ.get('WEATHER_HUNT_ROOT', Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(ROOT))
from core.paper_cohort_scope_v2 import validate, ZONES
from core.event_source_authority_v1 import exact_event_source_authority
from core.noaa_intraday_cache_v1 import refresh


def utc():
    return datetime.now(timezone.utc).isoformat()


def read_response(request, opener, limit):
    with opener(request, timeout=8) as response:
        body = response.read(limit + 1)
        if len(body) > limit:
            raise ValueError('RESPONSE_TOO_LARGE')
        return body, response.status


class Transport:
    def __init__(self, opener=urllib.request.urlopen):
        self.opener = opener
        self.token = None
        self.token_error = False
        self.lock = threading.Lock()

    def __call__(self, policy):
        with self.lock:
            if self.token_error:
                raise ValueError('TOKEN_FETCH_FAILED')
            if self.token is None:
                try:
                    body, status = read_response('https://www.weather.gov/source/wrh/apiKey.js', self.opener, 65536)
                    if status != 200:
                        raise ValueError('TOKEN_FETCH_FAILED')
                    self.token = re.search(r'mesoToken=[\'\"]([a-zA-Z0-9]+)', body.decode()).group(1)
                except Exception:
                    self.token_error = True
                    raise ValueError('TOKEN_FETCH_FAILED') from None
        query = urllib.parse.urlencode(dict(STID=policy['station'], showemptystations=1,
            units='temp|F,speed|mph,english' if policy['unit']=='F' else 'metric',
            start=policy['start'].strftime('%Y%m%d%H%M'), end=policy['end'].strftime('%Y%m%d%H%M'),
            complete=1, token=self.token, obtimezone='local'))
        request = urllib.request.Request('https://api.synopticdata.com/v2/stations/timeseries?' + query,
            headers={'User-Agent':'PolymeteoPaperIntraday/1.0','Referer':'https://www.weather.gov/',
                     'Origin':'https://www.weather.gov'})
        body, status = read_response(request, self.opener, 2*1024*1024)
        raw = json.loads(body)
        # Retain the provider fields required for a deterministic table replay,
        # not diagnostics that might echo a credential-bearing request URL.
        retained = {k:raw.get(k) for k in ('STATION','UNITS')}
        retained['SUMMARY'] = {'RESPONSE_CODE':(raw.get('SUMMARY') or {}).get('RESPONSE_CODE')}
        return retained, status, utc()


def atomic(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False))
    temporary.replace(path)


def run(scope, authority, output, *, transport=None, now=None):
    stations = validate(scope)
    now = now or utc()
    output.mkdir(parents=True, exist_ok=True)
    with (output/'writer.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {'status':'WRITER_BUSY','orders_sent':False}
        state_path = output/'state.json'
        previous = json.loads(state_path.read_text()) if state_path.exists() else {}
        transport = transport or Transport()
        def one(station):
            day = datetime.fromisoformat(now.replace('Z','+00:00')).astimezone(ZoneInfo(ZONES[station])).date().isoformat()
            a, reason = exact_event_source_authority(authority, station=station, local_date=day)
            key = station+'|'+day
            if not a or a['provider'] != 'NOAA_WRH':
                return key, None, dict(station=station,local_date=day,status='UNAVAILABLE',
                    reason=reason if not a else 'SEPARATE_PROVIDER_'+a['provider'],requested=False)
            try:
                # The parent five-minute cycle has scheduling jitter. Refresh
                # before the 300s consumer expiry rather than skipping an entire
                # cycle when this invocation is a few seconds early.
                state, result = refresh(previous.get(key), a, now=now, fetch=transport,
                                        retry_seconds=240)
                result.update(station=station, local_date=day)
                return key, state, result
            except Exception as exc:
                return key, previous.get(key), dict(station=station,local_date=day,
                    status='UNAVAILABLE', reason='INPUT_OR_CACHE_INVALID', error_type=type(exc).__name__,requested=False)
        with ThreadPoolExecutor(max_workers=2) as pool:
            records = list(pool.map(one, stations))
        state = {key:value for key,value,_ in records if value is not None}
        # This is a bounded working cache, not an archive of settled trades.
        # Consumers must retain the receipt with any decision that references it.
        atomic(state_path, state)
        report = dict(schema_version='noaa_intraday_collection_v1',generated_at_utc=utc(),
            scope_revision=scope.get('revision'), rows=[r for _,_,r in records],
            requests=sum(bool(r.get('requested')) for _,_,r in records),
            state_path=str(state_path),orders_sent=False,decision_influence=False)
        atomic(output/'latest.json', report)
        return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--scope',type=Path,required=True)
    parser.add_argument('--authority',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    result=run(json.loads(args.scope.read_text()),json.loads(args.authority.read_text()),args.output)
    print(json.dumps({k:v for k,v in result.items() if k!='rows'}))
