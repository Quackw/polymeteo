#!/usr/bin/env python3
"""Evaluate a bounded local export; never write production state."""
import argparse,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.ten_city_context_validation_v1 import evaluate

def run(source,output):
    raw=source.read_bytes();result=evaluate(json.loads(raw))
    result['input_sha256']=hashlib.sha256(raw).hexdigest()
    result['code_sha256']={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in
        ['core/ten_city_context_validation_v1.py','work/run_ten_city_context_validation_v1.py',
         'core/heating_weather_inputs_v1.py','core/five_city_error_score_v1.py','core/free_metar_final_max_v2.py']}
    output.mkdir(parents=True,exist_ok=True)
    (output/'cases.jsonl').write_text(''.join(json.dumps(r,sort_keys=True,allow_nan=False)+'\n' for r in result.pop('cases')))
    (output/'latest.json').write_text(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False)+'\n')
    print(json.dumps({k:result[k] for k in ['status_counts','cities','day_scores','context_candidate_evaluated']},ensure_ascii=False))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--input',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();run(a.input,a.output)
