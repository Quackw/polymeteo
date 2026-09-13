import copy
from tests.test_noaa_intraday_receipt_v1 import fixture
from core.noaa_intraday_cache_v1 import refresh

def test_same_contract_reuses_raw_without_new_request():
 a,raw=fixture();calls=[]
 def fetch(policy):calls.append(policy);return raw,200,'2026-09-12T17:00:01Z'
 state,result=refresh(None,a,now='2026-09-12T17:00:00Z',fetch=fetch)
 assert result['status']=='PROVEN_INTRADAY_TABLE'
 state,again=refresh(state,a,now='2026-09-12T17:02:00Z',fetch=fetch)
 assert len(calls)==1 and again['requested'] is False
 assert state['receipt']['received_time']=='2026-09-12T17:00:01Z'

def test_failed_refresh_preserves_old_clocks_and_backs_off():
 a,raw=fixture();state,_=refresh(None,a,now='2026-09-12T17:00:00Z',fetch=lambda p:(raw,200,'2026-09-12T17:00:01Z'))
 old=copy.deepcopy(state['receipt']);calls=[]
 def fail(p):calls.append(1);raise RuntimeError('secret URL must not escape')
 state,result=refresh(state,a,now='2026-09-12T17:06:00Z',fetch=fail)
 assert state['receipt']==old and result['reason']=='FETCH_STALE'
 assert 'secret' not in str(state)
 state,result=refresh(state,a,now='2026-09-12T17:07:00Z',fetch=fail)
 assert len(calls)==1 and result['requested'] is False

def test_wrong_station_never_replaces_good_receipt():
 a,raw=fixture();state,_=refresh(None,a,now='2026-09-12T17:00:00Z',fetch=lambda p:(raw,200,'2026-09-12T17:00:01Z'))
 old=copy.deepcopy(state['receipt']);bad=copy.deepcopy(raw);bad['STATION'][0]['STID']='KSEA'
 state,_=refresh(state,a,now='2026-09-12T17:06:00Z',fetch=lambda p:(bad,200,'2026-09-12T17:06:01Z'))
 assert state['receipt']==old and state['last_attempt_status']=='ERROR'

def test_next_day_does_not_fetch_yesterdays_event():
 a,_=fixture()
 def fail(p):raise AssertionError('must not fetch')
 _,r=refresh(None,a,now='2026-09-13T12:00:00Z',fetch=fail)
 assert r['reason']=='NOT_CURRENT_LOCAL_DAY' and r['requested'] is False
