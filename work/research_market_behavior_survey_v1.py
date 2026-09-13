import urllib.request,urllib.parse,json,concurrent.futures,time
from pathlib import Path
OUT=Path('/Users/mac/Projects/polymeteo/outputs/market_behavior_20260911')
CITIES=['singapore','helsinki','amsterdam','istanbul','hong-kong','austin','houston','chicago','seattle','atlanta']
def get(url):
 with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'PolymeteoResearch/1.0'}),timeout=15) as r:return json.load(r)
def event(job):
 city,day=job;slug=f'highest-temperature-in-{city}-on-september-{day}-2026';p=OUT/(slug+'.json')
 try:
  raw=get('https://gamma-api.polymarket.com/events?'+urllib.parse.urlencode({'slug':slug}));p.write_text(json.dumps(raw))
  es=[e for e in raw if e.get('slug')==slug]
  if len(es)!=1:return {'slug':slug,'error':'EVENT_MISSING'}
  e=es[0];ms=e.get('markets',[]);data=[]
  for m in ms:
   prices=json.loads(m['outcomePrices']) if isinstance(m.get('outcomePrices'),str) else m.get('outcomePrices',[])
   tokens=json.loads(m['clobTokenIds']) if isinstance(m.get('clobTokenIds'),str) else m.get('clobTokenIds',[])
   sides=json.loads(m['outcomes']) if isinstance(m.get('outcomes'),str) else m.get('outcomes',[])
   if 'Yes' not in sides:continue
   i=sides.index('Yes');data.append({'label':m.get('groupItemTitle'),'token':tokens[i],'final':float(prices[i]),'volume':m.get('volume'),'condition':m.get('conditionId')})
  return dict(slug=slug,city=city,day=day,closed=e.get('closed'),markets=data)
 except Exception as x:return dict(slug=slug,error=str(x))
if __name__=='__main__':
 with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:events=list(pool.map(event,[(c,d) for c in CITIES for d in (7,8,9)]))
 (OUT/'events_index.json').write_text(json.dumps(events,indent=2));print('events',len(events),'errors',[e for e in events if 'error' in e])
 e=next(e for e in events if e.get('city')=='singapore' and e.get('day')==9)
 winner=next(m for m in e['markets'] if m['final']==1)
 h=get('https://clob.polymarket.com/prices-history?'+urllib.parse.urlencode({'market':winner['token'],'interval':'max','fidelity':5}))
 (OUT/'sample_history.json').write_text(json.dumps(h));print('sample',winner['label'],len(h.get('history',[])),str(h)[:300])
