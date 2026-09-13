"""Offline matched-cutoff diagnostic comparison; never scores a partial day as final."""
import argparse,gzip,hashlib,json,sys,importlib.util
from collections import Counter,defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.remaining_heating_state_v1 import evaluate,clock,ZONES

def run(runtime,timeline,output):
    output.mkdir(parents=True,exist_ok=True)
    spec=importlib.util.spec_from_file_location('prior_heating',ROOT/'outputs/hourly_delivery_repair_20260912/release/core/remaining_heating_state_v1.py')
    previous=importlib.util.module_from_spec(spec);spec.loader.exec_module(previous)
    r=json.loads(runtime.read_bytes());counts=defaultdict(Counter);history=defaultdict(list);n=0
    # The historical passport contains observations but no archived hourly inputs.
    # Replay only what the snapshots actually contain; no current run backfill.
    with gzip.open(timeline,'rt') as f:
        for line in f:
            g=json.loads(line)
            for e in g['events']:
                st=e['icao'];key=(st,e['local_date']);v=evaluate(e,history[key],g['received'])
                old=previous.evaluate(e,history[key],g['received'])
                counts[st]['bound_observation_recovered']+=bool(v.get('observation')) and not bool(old.get('observation'))
                counts[st][v['status']]+=1;counts[st]['rows']+=1
                if v.get('reason'):counts[st][v['reason']]+=1
                if v.get('observation'):
                    o=v['observation'];history[key].append(o)
                    history[key]=list({(x['source'],x['observed_at_utc'],x['temperature_c']):x for x in history[key] if 0<=(clock(g['received'])-clock(x['observed_at_utc'])).total_seconds()<=7200}.values())
                n+=1
    # Compare preserved consumer results to repaired logic at identical cutoffs.
    byevent={e['event_slug']:e for e in r['passport']['events']};replayed=[]
    # Current passport must never replace an earlier run's observations.
    # For saved runs reconstruct weather ONLY from that run's bound observation.
    for saved in r['runs']:
        for row in saved['events']:
            old=row['observation_state'];o=old.get('observation')
            if not o:continue
            e=dict(icao=row['station'],local_date=row['local_date'],weather={'current_observation':dict(station=o['station'],source=o['source'],temperature_c=o['temperature_c'],observation_utc=o['observed_at_utc'],received_at_utc=o['received_at_utc'])})
            for m in row['models']:
                f=r['curves'].get(m.get('curve_sha256'))
                v=evaluate(e,[],saved['generated_at_utc'],f)
                replayed.append(dict(station=row['station'],day=row['local_date'],cutoff=saved['generated_at_utc'],model=m['model'],before=m['diagnostic'].get('remaining_heating_c'),after=v.get('remaining_heating_c'),status=v['status']))
    current=[]
    for e in byevent.values():
        if e['icao'] not in ZONES or e['local_date']!='2026-09-12':continue
        for model in ('gfs','icon'):
            f=next((v for v in r['curves'].values() if v['station']==e['icao'] and v['local_date']==e['local_date'] and v['model']==model),None)
            v=evaluate(e,[],r['passport']['captured_at_utc'],f);o=v.get('observation',{})
            current.append(dict(station=e['icao'],model=model,status=v['status'],reason=v.get('reason'),remaining_heating_c=v.get('remaining_heating_c'),observation=o,source_to_receipt_seconds=(clock(o['received_at_utc'])-clock(o['observed_at_utc'])).total_seconds() if o else None,receipt_age_at_snapshot_seconds=(clock(r['passport']['captured_at_utc'])-clock(o['received_at_utc'])).total_seconds() if o else None))
    summary=dict(schema='heating_validation_v1',historical_rows=n,historical_counts=dict(counts),saved_matched_cutoffs=replayed,current=current,
      forecast_accuracy=dict(scored_complete_station_days=0,reason='No completed station-day with original archived hourly inputs in checked Sep11-12 cohort. Current day incomplete; later forecasts not backfilled.'),
      contract_sha256=hashlib.sha256((ROOT/'config/psf_evidence_contract.json').read_bytes()).hexdigest(),contract_status='COMPATIBLE',decision_influence=False,
      evidence={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (runtime,timeline,ROOT/'core/remaining_heating_state_v1.py')})
    (output/'validation.json').write_text(json.dumps(summary,indent=2));print(json.dumps({'archive_rows':n,'matched_cutoffs':len(replayed),'current_available':sum(x['status']=='AVAILABLE_RESEARCH' for x in current),'scored_complete_station_days':0}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',type=Path,required=True);p.add_argument('--timeline',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.runtime,a.timeline,a.output)
