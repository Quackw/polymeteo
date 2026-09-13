"""Bounded read-only audit of saved checkpoint refusals and original weather fields."""
import json,sqlite3,gzip,sys
from pathlib import Path
from collections import Counter,defaultdict
from datetime import timedelta
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.remaining_heating_state_v1 import clock,number,ZONES
from zoneinfo import ZoneInfo

def raw_observations(row,seen):
    st=row['station'];day=row['local_date'];w=row.get('input_weather') or {}
    f=((w.get('heating_inputs') or {}).get('fields') or {}).get('temperature_c') or {}
    current=w.get('current_observation') or {}
    candidates=[dict(station=current.get('station'),source=current.get('source'),temperature_c=current.get('temperature_c'),observed_at_utc=current.get('observation_utc'),received_at_utc=current.get('received_at_utc'),origin='current_observation'),dict(station=f.get('station'),source=f.get('source'),temperature_c=f.get('value'),observed_at_utc=f.get('observed_at_utc'),received_at_utc=f.get('received_at_utc'),origin='heating_temperature')]
    if row['observation_state'].get('observation'):candidates.append(row['observation_state']['observation']|{'origin':'selected'})
    for o in candidates:
        at=clock(o.get('observed_at_utc'));rec=clock(o.get('received_at_utc'))
        if o.get('station')!=st or not o.get('source') or not number(o.get('temperature_c')) or not -90<=o['temperature_c']<=65 or not at or not rec or not at<=rec<=seen:continue
        if at.astimezone(ZoneInfo(ZONES[st])).date().isoformat()!=day:continue
        yield o|{'available_at_utc':seen.isoformat(),'day':day}

def run(folder):
    src=sqlite3.connect('file:'+str(folder/'source.sqlite')+'?mode=ro',uri=True);db=sqlite3.connect('file:'+str(folder/'scores.sqlite')+'?mode=ro',uri=True)
    cursor=db.execute('select seq from cursor where id=1').fetchone()[0];allraw=defaultdict(list);selected=defaultdict(list);first={};last=None
    for seq,body in src.execute('select rowid,body from runs order by rowid'):
        if seq>cursor:break
        r=json.loads(gzip.decompress(body));seen=clock(r['generated_at_utc']);last=seen
        for e in r['events']:
            key=(e['station'],e['local_date']);allraw[key].extend(raw_observations(e,seen))
            o=e['observation_state'].get('observation')
            if o:selected[key].append(o)
    totals=Counter();stations=defaultdict(Counter);rows=[]
    for body,encoded in db.execute('select body,score from predictions'):
        p=json.loads(body);v=json.loads(encoded)['checkpoint'];status=v['status'];stations[p['station']][status]+=1
        if status!='LABEL_COVERAGE_GAP':continue
        cut=clock(p['cutoff']);lo=cut+timedelta(minutes=30);hi=cut+timedelta(minutes=40);key=(p['station'],p['day']);source=p['observation']['source']
        same=[o for o in allraw[key] if o['source']==source];eligible=[o for o in same if lo<=clock(o['observed_at_utc'])<=hi]
        other=[o for o in allraw[key] if lo<=clock(o['observed_at_utc'])<=hi and o['source']!=source]
        before=max((clock(o['observed_at_utc']) for o in same if cut<clock(o['observed_at_utc'])<lo),default=None)
        after=min((clock(o['observed_at_utc']) for o in same if clock(o['observed_at_utc'])>hi),default=None)
        cause='ELIGIBLE_RAW_NOT_IMPORTED' if eligible else 'OTHER_SOURCE_ONLY_IN_WINDOW' if other else 'WINDOW_BETWEEN_OBSERVATIONS' if before and after else 'NEXT_OBSERVATION_NOT_YET_IN_ARCHIVE'
        totals[cause]+=1;stations[p['station']][cause]+=1
        rows.append(dict(station=p['station'],day=p['day'],model=p['model'],cutoff=p['cutoff'],source=source,window_start=lo.isoformat(),window_end=hi.isoformat(),reason=cause,nearest_before=before.isoformat() if before else None,nearest_after=after.isoformat() if after else None,eligible_raw=eligible[:3],other_source_samples=other[:3]))
    summary=dict(as_of_archive=last.isoformat(),source_cursor=cursor,counts=dict(totals),stations=dict(stations),gaps=rows,raw_observations={st+'|'+day:v for (st,day),v in allraw.items()})
    (folder/'audit.json').write_text(json.dumps(summary,indent=2));print(json.dumps(dict(as_of=last.isoformat(),counts=dict(totals),stations=dict(stations))))
if __name__=='__main__':run(Path(sys.argv[1]).resolve())
