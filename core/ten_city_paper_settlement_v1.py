"""Exact public Gamma result validation; prices alone never establish resolution."""
import hashlib
import json
from core.final_bucket_no_shadow_v1 import clock


def validate(raw,position,at):
    try:
        if len(raw)>2_000_000:return None
        payload=json.loads(raw)
        events=[e for e in payload if isinstance(e,dict) and e.get('slug')==position['event_slug']]
        if len(events)!=1:return None
        markets=[m for m in events[0].get('markets',[]) if m.get('conditionId')==position['condition_id']]
        if len(markets)!=1:return None
        m=markets[0]
        if m.get('closed') is not True or m.get('umaResolutionStatus')!='resolved':return None
        closed=clock(m.get('closedTime') or events[0].get('closedTime'))
        if not closed or closed>at:return None
        def array(key):
            x=m.get(key);return json.loads(x) if isinstance(x,str) else x
        tokens=array('clobTokenIds');prices=array('outcomePrices');outcomes=array('outcomes')
        if not all(isinstance(x,list) and len(x)==2 for x in (tokens,prices,outcomes)):return None
        if len(set(tokens))!=2 or set(str(x).upper() for x in outcomes)!={'YES','NO'}:return None
        if any(isinstance(x,bool) for x in prices):return None
        values=list(map(float,prices))
        if sorted(values)!=[0.,1.]:return None
        idx=tokens.index(position['token_id'])
        if str(outcomes[idx]).upper()!=position['side']:return None
        return dict(status='VERIFIED_FINAL',event_slug=position['event_slug'],condition_id=position['condition_id'],
            token_id=position['token_id'],token_payout=values[idx],closed_at_utc=closed.isoformat(),
            received_at_utc=at.isoformat(),response_sha256=hashlib.sha256(raw).hexdigest())
    except (ValueError,TypeError,KeyError,AttributeError):return None
