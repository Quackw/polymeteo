"""One bounded public GET per cycle, only for this wallet's ended local days."""
from datetime import timedelta
from zoneinfo import ZoneInfo
import urllib.parse
import urllib.request
from core.final_bucket_no_shadow_v1 import ZONES, clock
from core.ten_city_paper_settlement_v1 import validate
from core.ten_city_paper_wallet_v1 import settle


def fetch(slug):
    url='https://gamma-api.polymarket.com/events?'+urllib.parse.urlencode({'slug':slug})
    req=urllib.request.Request(url,headers={'User-Agent':'PolymeteoPaperReadOnly/1.0'})
    with urllib.request.urlopen(req,timeout=5) as response:
        if response.status!=200:raise ValueError('HTTP_STATUS')
        if urllib.parse.urlsplit(response.url).hostname!='gamma-api.polymarket.com':raise ValueError('REDIRECT_HOST')
        raw=response.read(2_000_001)
    if len(raw)>2_000_000:raise ValueError('OVERSIZED_RESPONSE')
    return raw


def probe(state,at,fetcher=fetch):
    retries=state.setdefault('settlement_probes',{})
    for slug,p in state['positions'].items():
        if p['status']!='OPEN':continue
        zone=ZONES.get(p.get('station'))
        if not zone or p.get('local_date','9999')>=at.astimezone(ZoneInfo(zone)).date().isoformat():continue
        last=clock(retries.get(slug))
        if last and (at-last).total_seconds()<1800:continue
        retries[slug]=at.isoformat()
        try:
            raw=fetcher(slug);receipt=validate(raw,p,at)
            status='NOT_FINAL_OR_IDENTITY_MISMATCH'
            if receipt:state,status=settle(state,slug,receipt,at)
            state['last_settlement_probe']=dict(event_slug=slug,status=status,at=at.isoformat())
            return state,raw,receipt
        except Exception as exc:
            state['last_settlement_probe']=dict(event_slug=slug,status='UNAVAILABLE',error_type=type(exc).__name__,at=at.isoformat())
            return state,None,None
    return state,None,None
