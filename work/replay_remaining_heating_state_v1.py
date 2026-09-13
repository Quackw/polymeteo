"""Offline replay only; optional forecast rows must be received before cutoff."""
import argparse,gzip,json,sys,collections
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.remaining_heating_state_v1 import evaluate,clock

def run(timeline,output):
    histories=collections.defaultdict(list);counts=collections.defaultdict(collections.Counter);n=0;events=set()
    with gzip.open(timeline,'rt') as stream,gzip.open(output/'diagnostics.jsonl.gz','wt') as target:
        for line in stream:
            g=json.loads(line)
            for e in g['events']:
                key=(e['icao'],e['local_date']);events.add(key)
                out=evaluate(e,histories[key],g['received']);obs=out.get('observation')
                if obs:
                    histories[key].append(obs)
                    histories[key]=[p for p in histories[key] if 0<=(clock(g['received'])-clock(p['observed_at_utc'])).total_seconds()<=7200]
                    histories[key]=list({(p['source'],p['observed_at_utc'],p['temperature_c']):p for p in histories[key]}.values())
                original=e.get('final_bucket_probabilities')
                assert out['probability_override'] is None and not out['decision_influence']
                target.write(json.dumps(dict(event=e['event_slug'],generation=g['generation'],as_of=g['received'],original_probabilities=original,diagnostic=out))+'\n')
                counts[e['icao']][out['observed_state']]+=1;counts[e['icao']]['rows']+=1
                counts[e['icao']]['forecast_available']+=out.get('forecast',{}).get('status')=='AVAILABLE_RESEARCH';n+=1
    summary=dict(rows=n,station_days=len(events),stations=dict(counts),trading_changed=False,
                 forecast_input='not present in archived passport; separate native archive returned no cases for 11–12 September')
    (output/'summary.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--timeline',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True);run(a.timeline,a.output)
