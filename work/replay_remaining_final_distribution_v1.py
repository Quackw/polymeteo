"""Bounded offline comparison; never writes a wallet or replaces probabilities."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core.remaining_final_distribution_v1 import build

def replay(data):
    generations={g['at']:g for g in data['generations']};out=[]
    for x in data['weather_samples']:
        candidates=[r.get('cooling_assessment') for r in generations.get(x['at'],{}).get('rows',[]) if r.get('station')==x['station'] and r.get('cooling_assessment')]
        models=candidates[0].get('models',[]) if candidates else []
        identity=all(m.get('station')==x['station'] and m.get('local_date')==x['local_date'] and m.get('evaluated_at_utc')==x['at'] for m in models)
        complete=len(models)==2 and all(m.get('status')=='AVAILABLE_RESEARCH' and (m.get('forecast') or {}).get('status')=='AVAILABLE_RESEARCH' for m in models)
        row=dict(station=x['station'],at=x['at'],event=x['event'],status='UNAVAILABLE',reason='MATCHED_FUTURE_CURVES_MISSING',decision_influence=False)
        if identity and complete:
            peaks=[m['bias_adjusted_future_peak_c'] for m in models]
            scenarios=[build(buckets=(x.get('probabilities') or {}).get('rows',[]),achieved_max_c=x['max'],future_peaks_c=peaks,residual_std_c=s) for s in (.5,1.,1.5,2.)]
            row.update(status='SHADOW_SENSITIVITY_ONLY',reason=None,original=x['probabilities'],scenarios=scenarios)
        out.append(row)
    return out
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--input',type=Path,required=True);a.add_argument('--output',type=Path,required=True);v=a.parse_args()
    rows=replay(json.loads(v.input.read_text()));v.output.write_text(json.dumps(rows,ensure_ascii=False,indent=2))
    from collections import Counter
    print(json.dumps(dict(rows=len(rows),status=Counter(x['status'] for x in rows),runtime_changed=False)))
