import json
from datetime import datetime,timezone
from core.ten_city_paper_settlement_v1 import validate
from core.ten_city_paper_wallet_v1 import initial
from work.ten_city_settlement_probe_v1 import probe
AT=datetime(2026,9,11,12,tzinfo=timezone.utc)
P=dict(event_slug='e',condition_id='c',token_id='n',side='NO',station='WSSS',local_date='2026-09-10',status='OPEN',shares=5,cost_usd=2)

def raw(**changes):
    m=dict(conditionId='c',closed=True,umaResolutionStatus='resolved',closedTime='2026-09-11T01:00:00Z',
        clobTokenIds=['y','n'],outcomePrices=['0','1'],outcomes=['Yes','No']);m.update(changes)
    return json.dumps([{'slug':'e','markets':[m]}]).encode()

def test_exact_final_and_rejections():
    assert validate(raw(),P,AT)['token_payout']==1
    for changes in ({'umaResolutionStatus':'proposed'},{'conditionId':'x'},{'outcomePrices':['.01','.99']},
                    {'outcomes':['No','Yes']},{'closedTime':'2027-01-01T00:00:00Z'},{'clobTokenIds':['n','n']}):
        assert validate(raw(**changes),P,AT) is None

def test_close_once_and_no_requests_for_empty_wallet():
    calls=[]
    def fetch(slug):calls.append(slug);return raw()
    empty,_,_=probe(initial(),AT,fetch);assert calls==[]
    s=initial();s['positions']['e']=dict(P)
    s,body,r=probe(s,AT,fetch)
    assert s['positions']['e']['status']=='CLOSED' and s['realized']['NO']==3
    s,_,_=probe(s,AT,fetch);assert calls==['e'] and s['realized']['NO']==3

def test_retry_backoff_does_not_lose_open_position():
    calls=[]
    def fetch(slug):calls.append(slug);raise TimeoutError()
    s=initial();s['positions']['e']=dict(P)
    s,_,_=probe(s,AT,fetch);s,_,_=probe(s,AT,fetch)
    assert calls==['e'] and s['positions']['e']['status']=='OPEN'
