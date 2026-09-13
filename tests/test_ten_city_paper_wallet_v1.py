from datetime import datetime,timezone
from core.ten_city_paper_wallet_v1 import initial,open_candidate,mark,settle
AT=datetime(2026,9,11,12,tzinfo=timezone.utc)

def candidate():
    return dict(status='ADMITTED',side='YES',event_slug='event',token_id='token',condition_id='condition',
                shares=5,entry={'net_usd':2.,'full':True})

def test_balances_separate_and_duplicate_never_reopens():
    original=initial();s,result=open_candidate(original,candidate(),AT)
    assert result=='OPENED_SCENARIO_PAPER' and original['cash']['YES']==100
    assert s['cash']=={'YES':98.,'NO':100.}
    again,result=open_candidate(s,candidate(),AT)
    assert result=='EVENT_ALREADY_SEEN' and again==s

def test_stale_mark_clears_previous_profit():
    s,_=open_candidate(initial(),candidate(),AT)
    book=dict(candidate(),fetch_status='ok',received_at_utc=AT.isoformat(),bids_top=[{'price':.6,'size':5}])
    s=mark(s,'event',book,AT);assert s['positions']['event']['mark_pnl']>0
    s=mark(s,'event',None,AT);assert s['positions']['event']['mark_pnl'] is None

def test_settlement_exact_token_once():
    s,_=open_candidate(initial(),candidate(),AT)
    receipt=dict(event_slug='event',token_id='wrong',condition_id='condition',status='VERIFIED_FINAL',
                 response_sha256='hash',token_payout=1,received_at_utc=AT.isoformat())
    assert settle(s,'event',receipt,AT)[1]=='SETTLEMENT_UNPROVEN'
    receipt['token_id']='token';s,status=settle(s,'event',receipt,AT)
    assert status=='SETTLED_SCENARIO_PAPER' and s['realized']=={'YES':3.,'NO':0.}
    assert settle(s,'event',receipt,AT)[0]==s

def test_blocked_never_spends():
    c=candidate();c['status']='BLOCKED'
    assert open_candidate(initial(),c,AT)[0]==initial()
