from copy import deepcopy
import pytest
from core.remaining_source_boundary_v1 import native_f_rows,evaluate_source_event

def fixture():
 labels=['≤91','92','≥94'];slugs=['91forbelow','92-93f','94forhigher']
 return {'event_slug':'event','final_bucket_probabilities':{'rows':[{'bucket_label':x} for x in labels]},'market_ladder':[{'side':'YES','event_slug':'event','market_slug':'event-'+s,'bucket_label':l} for l,s in zip(labels,slugs)]}
def test_native_not_rounded_celsius():
 e=fixture();r=native_f_rows(e)
 assert r[0]['interval_c']['high']==r[1]['interval_c']['low']==(91.5-32)*5/9
 assert r[1]['interval_c']['high']==r[2]['interval_c']['low']
 assert fixture()==e
@pytest.mark.parametrize('suffix',['92-90f','92-93forhigher','92-93c','oops'])
def test_bad_native_range(suffix):
 e=fixture();e['market_ladder'][1]['market_slug']='event-'+suffix
 with pytest.raises(ValueError):native_f_rows(e)
def test_wrong_event():
 e=fixture();e['market_ladder'][0]['event_slug']='other'
 with pytest.raises(ValueError):native_f_rows(e)
def test_missing_source_never_uses_operational_floor():
 e=fixture();e['weather']={'running_daily_max_c':36}
 before=deepcopy(e);r=evaluate_source_event(e,{},None,as_of='2026-09-12T19:00:00Z',residual_std_c=1)
 assert r['status']=='UNAVAILABLE' and e==before

@pytest.mark.parametrize('station',['KAUS','KSEA'])
def test_archived_native_boundaries_and_source_floor(station):
 import json
 from pathlib import Path
 x=json.loads((Path(__file__).parent/'fixtures'/'remaining_source_boundary'/(station+'.json')).read_text())
 before=deepcopy(x)
 r=evaluate_source_event(x['event'],x['context'],x['source_receipt'],as_of=x['at'],residual_std_c=1.5)
 assert r['status']=='SHADOW_SENSITIVITY_ONLY'
 assert r['probability_mass']==pytest.approx(1)
 assert r['achieved_max_c']==r['source_proof']['maximum_c']
 assert r['future_source_alignment']=='UNVALIDATED'
 if station=='KAUS':
  assert r['operational_max_c']==36 and r['source_max_c']==35
 assert x==before

def test_hko_does_not_acquire_noaa_authority():
 e={'weather':{'settlement_source_authority':{'provider':'HKO','running_daily_max_role':'regional','official_settlement_role':'daily_extract'}}}
 r=evaluate_source_event(e,{},None,as_of='2026-09-12T19:00:00Z',residual_std_c=1)
 assert r['reason']=='HKO_REGIONAL_TO_DAILY_EXTRACT_UNVALIDATED'
 assert r['status']=='UNAVAILABLE' and not r['decision_influence']

def test_changed_current_contract_rejects_old_receipt():
 import json
 from pathlib import Path
 x=json.loads((Path(__file__).parent/'fixtures/remaining_source_boundary/KAUS.json').read_text())
 x['event']['weather']['settlement_source_authority']['contract_hash']='changed'
 r=evaluate_source_event(x['event'],x['context'],x['source_receipt'],as_of=x['at'],residual_std_c=1.5)
 assert r['reason']=='CURRENT_AUTHORITY_MISMATCH'

def test_old_observation_keeps_known_max_but_is_not_current_weather():
 import json
 from pathlib import Path
 from datetime import datetime,timedelta
 from core.remaining_source_boundary_v1 import replay_known_maximum
 from core.noaa_intraday_receipt_v1 import replay
 x=json.loads((Path(__file__).parent/'fixtures/remaining_source_boundary/KAUS.json').read_text())
 receipt=x['source_receipt'];a=receipt['authority']
 now=datetime.fromisoformat(receipt['received_time'])+timedelta(hours=1)
 receipt['request_time']=(now-timedelta(seconds=2)).isoformat();receipt['received_time']=(now-timedelta(seconds=1)).isoformat()
 assert replay(receipt,a,as_of=now.isoformat())['reason']=='OBSERVATION_STALE'
 r=replay_known_maximum(receipt,a,as_of=now.isoformat())
 assert r['status']=='PROVEN_INTRADAY_TABLE' and r['maximum_c']==35
 assert not r['current_observation_fresh'] and not r['usable_as_current_temperature']
 later=now+timedelta(minutes=6)
 assert replay_known_maximum(receipt,a,as_of=later.isoformat())['reason']=='FETCH_STALE'
