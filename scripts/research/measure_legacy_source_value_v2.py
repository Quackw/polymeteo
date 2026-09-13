#!/usr/bin/env python3
"""Delivered legacy forecasts, paired on official truth and fixed local cutoffs.

Delivery is evidenced by collector timestamps; model run timestamps were not
recorded in this legacy journal. Results cannot establish cycle-matched skill.
"""
import json, hashlib
from pathlib import Path
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from collections import defaultdict,Counter
from measure_forecast_source_value_v2 import load_truth, utc, number, paired, causal_bias_adjusted

ROOT=Path('outputs/source_value_stage2_2026-09-07')
path=ROOT/'frozen174/data/parallel_consensus_forecast_history.jsonl'
expected='3b1db99c5a78e70a0cd9403aa4153106998428ee0d066af101db2315a15c49b2'
assert path.stat().st_size==246961681 and hashlib.file_digest(path.open('rb'),'sha256').hexdigest()==expected
truth,_=load_truth(ROOT/'frozen68'); selected={}; counts=Counter()
for raw in path.open('rb'):
 try:r=json.loads(raw)
 except ValueError:counts['invalid_lines']+=1;continue
 key=r.get('station'),r.get('local_date');at=utc(r.get('forecast_timestamp_utc'))
 if key not in truth or at is None:continue
 values={m:number(v) for m,v in r.get('supporting_models',{}).items()}
 if not all(values.get(m) is not None for m in ['ecmwf_ifs025','gfs_seamless','icon_seamless']):continue
 start=datetime.combine(datetime.fromisoformat(key[1]).date(),time.min,ZoneInfo(truth[key]['timezone']))
 for hour in [0,6,12]:
  cutoff=(start+timedelta(hours=hour)).astimezone(timezone.utc)
  if not (timedelta(0)<=cutoff-at<=timedelta(hours=24)):continue
  idx=(*key,hour)
  if idx not in selected or at>selected[idx]['at']:
   selected[idx]={'at':at,'values':values,'cutoff':cutoff}
sets=defaultdict(list)
for (station,day,hour),row in selected.items():
 values=row['values'];base=sum(values.values())/len(values);t=truth[station,day]
 common={'station':station,'day':day,'baseline':base,'actual':t['actual'],'truth_available':t['available'],'cutoff_utc':row['cutoff'].isoformat()}
 for model,value in values.items():
  sets[f'{hour}h:{model}_alone'].append(dict(common,candidate=value))
  others=[v for k,v in values.items() if k!=model]
  sets[f'{hour}h:without_{model}'].append(dict(common,candidate=sum(others)/len(others)))
result={'schema_version':'legacy_source_value_v2','input_prefix_sha256':expected,'input_prefix_verified_against_running_server':True,'counts':dict(counts),
 'raw':{k:paired(v,'baseline','candidate') for k,v in sets.items()},
 'causal_bias_adjusted':{k:paired(causal_bias_adjusted(v),'baseline','candidate') for k,v in sets.items()},
 'limits':['collector_delivery_timestamp_not_model_cycle','same_station_day_before_fixed_local_cutoff','diagnostic_equal_mean_not_production_formula','no_profit_claim']}
(ROOT/'legacy_source_value.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({k:{f:v[f] for f in ['baseline','candidate','delta_mae_c_candidate_minus_baseline','date_cluster_bootstrap_95pct']} for k,v in result['causal_bias_adjusted'].items() if k.startswith('0h')}))
