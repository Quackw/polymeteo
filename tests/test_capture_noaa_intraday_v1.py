import json
from pathlib import Path
from work.capture_noaa_intraday_v1 import run,Transport,read_response
from core.paper_cohort_scope_v2 import ZONES
from tests.test_noaa_intraday_receipt_v1 import RULE

def inputs():
 stations=['KAUS','KSEA','LTAC','HKO'];scope=dict(schema_version='paper_city_scope_v1',active_station_count=4,active_stations=stations,live_orders_allowed=False,revision='test')
 rows=[]
 for s in stations:
  rows.append(dict(icao=s,local_date='2026-09-12',polymarket_resolution_family='HKO' if s=='HKO' else 'NOAA_WRH',market_unit='F' if s.startswith('K') else 'C',contract_hash='hash-'+s,event_slug='event-'+s,declared_station_code=s,polymarket_station_hint=s,event_found=True,settlement_identity_ready=True,settlement_identity_status='MATCH',source_match_status='match',configured_timezone=ZONES[s],timezone_status='match',rule_excerpt=RULE))
 return scope,dict(schema_version=1,publication_status='PUBLISHED',rows=rows)

def test_one_shared_cache_for_each_exact_event_and_no_hko_substitution(tmp_path):
 scope,authority=inputs();calls=[]
 def fetch(p):
  calls.append(p['station']);raw=dict(SUMMARY={'RESPONSE_CODE':1},UNITS={'air_temp':'Fahrenheit' if p['unit']=='F' else 'Celsius'},STATION=[dict(STID=p['station'],TIMEZONE=str(p['zone']),SHORTNAME='ASOS/AWOS',OBSERVATIONS=dict(date_time=['2026-09-12T16:53:00Z'],air_temp_set_1=[84.5 if p['unit']=='F' else 25]))])
  return raw,200,'2026-09-12T17:00:01Z'
 first=run(scope,authority,tmp_path,transport=fetch,now='2026-09-12T17:00:00Z')
 assert len(calls)==3 and first['requests']==3
 assert sum(r['status']=='PROVEN_INTRADAY_TABLE' for r in first['rows'])==3
 second=run(scope,authority,tmp_path,transport=fetch,now='2026-09-12T17:02:00Z')
 assert len(calls)==3 and second['requests']==0
 state=json.loads((tmp_path/'state.json').read_text());assert len(state)==3
 assert all(v['receipt']['raw'] for v in state.values())
 assert first['orders_sent'] is False and first['decision_influence'] is False

def test_early_next_scheduled_cycle_refreshes_before_consumer_expiry(tmp_path):
 scope,authority=inputs();calls=[];received=['2026-09-12T18:06:08Z']
 def fetch(p):
  calls.append(p['station'])
  raw=dict(SUMMARY={'RESPONSE_CODE':1},UNITS={'air_temp':'Fahrenheit' if p['unit']=='F' else 'Celsius'},STATION=[dict(STID=p['station'],TIMEZONE=str(p['zone']),SHORTNAME='ASOS/AWOS',OBSERVATIONS=dict(date_time=['2026-09-12T17:53:00Z'],air_temp_set_1=[84.5 if p['unit']=='F' else 25]))])
  return raw,200,received[0]
 run(scope,authority,tmp_path,transport=fetch,now='2026-09-12T18:06:04Z')
 received[0]='2026-09-12T18:11:04Z'
 result=run(scope,authority,tmp_path,transport=fetch,now='2026-09-12T18:11:02Z')
 assert result['requests']==3 and len(calls)==6
 from core.noaa_intraday_receipt_v1 import replay
 from core.event_source_authority_v1 import exact_event_source_authority
 state=json.loads((tmp_path/'state.json').read_text())
 a,_=exact_event_source_authority(authority,station='KAUS',local_date='2026-09-12')
 assert replay(state['KAUS|2026-09-12']['receipt'],a,as_of='2026-09-12T18:11:29Z')['status']=='PROVEN_INTRADAY_TABLE'
 assert run(scope,authority,tmp_path,transport=fetch,now='2026-09-12T18:11:30Z')['requests']==0

class Response:
 status=200
 def __init__(self,body):self.body=body
 def __enter__(self):return self
 def __exit__(self,*args):pass
 def read(self,n):return self.body[:n]

def test_response_size_is_bounded():
 import pytest
 with pytest.raises(ValueError,match='RESPONSE_TOO_LARGE'):
  read_response('url',lambda *a,**k:Response(b'x'*20),10)

def test_token_failure_is_not_repeated_per_station():
 calls=[]
 def fail(*args,**kwargs):calls.append(1);raise RuntimeError('secret')
 t=Transport(fail)
 import pytest
 for _ in range(3):
  with pytest.raises(ValueError,match='TOKEN_FETCH_FAILED'):t({})
 assert len(calls)==1
