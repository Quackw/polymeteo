"""Bounded national-service feasibility probes; run on verified server via stdin."""
import base64, concurrent.futures as cf, hashlib, json, time, urllib.request, urllib.parse
from datetime import datetime, timezone, timedelta

at=datetime.now(timezone.utc)
query=urllib.parse.urlencode(dict(service='WFS',version='2.0.0',request='getFeature',
    storedquery_id='fmi::observations::weather::timevaluepair',fmisid='100968',
    parameters='t2m,rh,ws_10min,wd_10min',starttime=(at-timedelta(hours=2)).isoformat(),endtime=at.isoformat()))
jobs=[
 ('fmi_helsinki_airport','https://opendata.fmi.fi/wfs?'+query,1500000),
 ('dwd_munich_airport','https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/10_minutes/air_temperature/now/10minutenwerte_TU_01262_now.zip',200000),
 ('hko_1min_temperature','https://data.weather.gov.hk/weatherAPI/hko_data/regional-weather/latest_1min_temperature.csv',100000),
 ('singapore_temperature','https://api-open.data.gov.sg/v2/real-time/api/air-temperature',300000),
 ('singapore_rainfall','https://api-open.data.gov.sg/v2/real-time/api/rainfall',300000),
]
def fetch(job):
 name,url,cap=job;r=dict(name=name,url=url,requested_at_utc=datetime.now(timezone.utc).isoformat(),status='unavailable');t=time.monotonic()
 try:
  req=urllib.request.Request(url,headers={'User-Agent':'POLYMETEO bounded open observation research'})
  with urllib.request.urlopen(req,timeout=15) as response:
   raw=response.read(cap+1);assert len(raw)<=cap,'body limit'
   r.update(status='ok',http_status=response.status,bytes=len(raw),body_base64=base64.b64encode(raw).decode(),sha256=hashlib.sha256(raw).hexdigest())
 except Exception as exc:r['reason']=type(exc).__name__+': '+str(exc)
 r.update(received_at_utc=datetime.now(timezone.utc).isoformat(),request_seconds=round(time.monotonic()-t,3));return r
with cf.ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(fetch,jobs))
print(json.dumps(dict(schema_version='free_national_observation_probe_v1',results=results,runtime_mutated=False)))
