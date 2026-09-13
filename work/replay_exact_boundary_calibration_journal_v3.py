"""Reproduce frozen calibration using local processing order, not source clocks alone."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))
from work.build_reached_vs_next_calibration_shadow_v1 import calibrate_probability, parse_time, validate_state


def replay(records):
    seen={};checks=[]
    for row in records:
        key=row['station_day_id'];kind=row['event']
        if kind=='prediction_frozen':
            if key in seen:
                raise ValueError('duplicate frozen prediction '+key)
            observed=parse_time(row['observed_at_utc'])
            prior=[s for s in seen.values() if s['status']=='RESOLVED' and parse_time(s['resolved_at_utc'])<=observed]
            calc=calibrate_probability(row['base_probability_reached_final'],phase=row['phase'],verdict=row.get('fifth_layer_verdict',''),prior_samples=prior)
            error=abs(calc['probability_next_or_hotter']-row['calibrated_probability_next_or_hotter'])
            checks.append(dict(station_day_id=key,absolute_difference=error,
                prior_count_matches=calc['causal_prior_sample_count']==row['calibration_receipt']['causal_prior_sample_count'],
                probability_matches=error<1e-9))
            seen[key]=row
        elif kind in ('prediction_resolved','prediction_quarantined'):
            if key not in seen:
                raise ValueError('outcome before frozen prediction '+key)
            if row['sample_id']!=seen[key]['sample_id']:
                raise ValueError('sample identity changed')
            for field in ('base_probability_reached_final','calibrated_probability_reached_final','frozen_at_utc','observation_id'):
                if row[field]!=seen[key][field]:
                    raise ValueError('frozen prediction rewritten: '+field)
            seen[key]=row
        else:
            raise ValueError('unknown journal event '+kind)
    return seen,checks


def main():
    folder=ROOT/'outputs/exact_boundary_repair_v3/calibration_inputs'
    state_raw=(folder/'reached_next_state.json').read_bytes()
    state=validate_state(json.loads(state_raw));records=[];sources=[]
    for p in sorted((folder/'journals').glob('journal_*.jsonl')):
        raw=p.read_bytes()
        rows=[json.loads(line) for line in raw.splitlines() if line.strip()]
        sources.append(dict(file=p.name,sha256=hashlib.sha256(raw).hexdigest(),rows=len(rows)))
        records.extend(rows)
    seen,checks=replay(records)
    # The state snapshot can predate the journal copy. Compare its frozen fields,
    # never require it to contain outcomes recorded after the snapshot.
    fields=('sample_id','observation_id','frozen_at_utc','base_probability_reached_final','calibrated_probability_reached_final')
    state_matches=sum(k in seen and all(r[f]==seen[k][f] for f in fields) for k,r in state['samples'].items())
    result=dict(created_at_utc=datetime.now(timezone.utc).isoformat(),sources=sources,
        state_sha256=hashlib.sha256(state_raw).hexdigest(),event_counts=dict(Counter(r['event'] for r in records)),
        predictions=len(checks),probability_matches=sum(r['probability_matches'] for r in checks),
        prior_count_matches=sum(r['prior_count_matches'] for r in checks),
        maximum_absolute_difference=max(r['absolute_difference'] for r in checks),
        state_samples=len(state['samples']),state_frozen_matches=state_matches,checks=checks,
        scope='Reproduction from archived processing order. Primary weather validity and exact-bucket calibration are not proved.',
        entry_authorized=False)
    (folder.parent/'calibration_journal_replay.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ('sources','checks')},indent=2))


if __name__=='__main__':
    main()
