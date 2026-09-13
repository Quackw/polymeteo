"""Frozen-input audit; independent piecewise-linear maximum and display units."""
import json,sys,math
from pathlib import Path
from datetime import datetime,timedelta,time
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.remaining_heating_state_v1 import evaluate,clock,ZONES

def independent(f,obs,cut):
    pts=sorted((clock(x['valid_at_utc']),x['temperature_c']) for x in f['curve'])
    def interp(t):
        for (a,av),(b,bv) in zip(pts,pts[1:]):
            if a<=t<=b:return av+(bv-av)*(t-a).total_seconds()/(b-a).total_seconds()
        raise ValueError('outside')
    zone=ZoneInfo(ZONES[f['station']]);end=datetime.combine(cut.astimezone(zone).date()+timedelta(days=1),time(),zone).astimezone(cut.tzinfo);last=end-timedelta(microseconds=1)
    candidates=[(cut,interp(cut)),(last,interp(last))]+[(t,v) for t,v in pts if cut<t<end]
    t,v=max(candidates,key=lambda x:(x[1],-x[0].timestamp()));return max(0.,v-interp(clock(obs['observed_at_utc']))),t

def audit(folder):
    r=json.loads((folder/'runtime.json').read_text());curves=r['curves'];rows=[];checked=0;unchanged=0;withheld=0;maxdiff=0.;reasons={}
    for run in r['runs']:
        cut=clock(run['generated_at_utc'])
        for row in run['events']:
            w=row.get('input_weather')
            if not w:
                o=row['observation_state'].get('observation')
                if not o:continue
                w={'running_daily_max_c':row['observation_state'].get('operational_running_max_c'),'current_observation':dict(station=o['station'],source=o['source'],temperature_c=o['temperature_c'],observation_utc=o['observed_at_utc'],received_at_utc=o['received_at_utc'])}
            e=dict(icao=row['station'],local_date=row['local_date'],weather=w)
            for m in row['models']:
                f=curves.get(m.get('curve_sha256'));v=evaluate(e,[],cut.isoformat(),f);old=m.get('diagnostic',{})
                if v['status']!='AVAILABLE_RESEARCH':continue
                gain,peak=independent(f,v['observation'],cut);diff=abs(gain-v['remaining_heating_c']);assert diff<1e-9;maxdiff=max(maxdiff,diff);checked+=1
                if old.get('status')=='AVAILABLE_RESEARCH':
                    assert math.isclose(old['remaining_heating_c'],v['remaining_heating_c'],abs_tol=1e-9);unchanged+=1
                    if old.get('estimated_remaining_peak_at_utc') and not v['estimated_remaining_peak_at_utc']:withheld+=1
    latest=r['hourly'];assert r['passport']['capture_generation_id']==latest['capture_generation_id'];pmap={(e['icao'],e['local_date']):e for e in r['passport']['events']}
    for row in latest['events']:
        st=row['station'];day=row['local_date'];e=dict(icao=st,local_date=day,weather=row['input_weather']);p=pmap.get((st,day),{});e['weather']=p.get('weather',e['weather']);authority=(p.get('weather') or {}).get('settlement_source_authority') or {};unit=authority.get('native_unit')
        item=dict(station=st,day=day,local_cutoff=clock(latest['generated_at_utc']).astimezone(ZoneInfo(ZONES[st])).isoformat(),market_unit=unit,reported_max_c=e['weather'].get('running_daily_max_c'),operational_max_c=e['weather'].get('operational_running_daily_max_c'),official_history_max_c=e['weather'].get('official_history_running_daily_max_c'),reported_max_authority=authority,models=[])
        for m in row['models']:
            v=evaluate(e,[],latest['generated_at_utc'],curves[m['curve_sha256']]);item['models'].append({'model':m['model'],'diagnostic':v})
            if v['status']=='AVAILABLE_RESEARCH':
                c=v['remaining_temperature_estimate_c'];gain=v['remaining_heating_c'];item['models'][-1].update(research_temperature_native=c*1.8+32 if unit=='F' else c,remaining_gain_native=gain*1.8 if unit=='F' else gain)
        rows.append(item)
    summary=dict(archived_computations_checked=checked,unchanged_numeric_results=unchanged,zero_gain_peak_times_withheld=withheld,max_independent_difference_c=maxdiff,as_of=latest['generated_at_utc'],cities=rows,calibrated=False,trading_changed=False)
    (folder/'audit.json').write_text(json.dumps(summary,indent=2));print(json.dumps({k:v for k,v in summary.items() if k!='cities'}))
if __name__=='__main__':audit(Path(sys.argv[1]))
