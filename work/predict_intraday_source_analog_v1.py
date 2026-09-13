#!/usr/bin/env python3
"""Reproducible local prediction from an already captured, exact input bundle."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.intraday_source_analog_snapshot_v1 import build


def read(path,limit):
    if path.stat().st_size>limit:raise ValueError('input_size_limit:'+path.name)
    with path.open('rb') as f:raw=f.read(limit+1)
    if len(raw)>limit:raise ValueError('input_size_limit:'+path.name)
    return raw


def predict(inputs,model_dir,output,as_of=None):
    if output.exists():raise ValueError('prediction_output_must_be_new')
    started=time.monotonic()
    policy_raw=read(model_dir/'policy.json',100000);p=json.loads(policy_raw)
    model_raw=read(model_dir/'model.json',p['max_model_bytes']);model=json.loads(model_raw)
    raw={name:read(inputs/name,16000000) for name in ['native.json','passport.json','plan.json','rules.json']}
    extraction_raw=read(ROOT/'config/causal_weather_dataset_v1.json',100000)
    actual=datetime.now(timezone.utc).isoformat()
    result=build(json.loads(raw['native.json']),raw['passport.json'],json.loads(raw['plan.json']),json.loads(raw['rules.json']),
        model,p,json.loads(extraction_raw),as_of or actual,evaluation_mode='offline_replay' if as_of else 'prospective_shadow')
    result['input_sha256']={name:hashlib.sha256(value).hexdigest() for name,value in raw.items()}
    result['input_sha256'].update(model=hashlib.sha256(model_raw).hexdigest(),policy=hashlib.sha256(policy_raw).hexdigest(),extraction_policy=hashlib.sha256(extraction_raw).hexdigest())
    result['code_sha256']={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in [
        'core/intraday_source_analog_v1.py','core/intraday_source_analog_snapshot_v1.py','core/causal_weather_cases_v1.py',
        'core/free_market_model_v2.py','core/free_paper_strategies_v2.py','core/active_station_scope_v1.py',
        'work/predict_intraday_source_analog_v1.py']}
    result.update(computed_at_utc=actual,wall_seconds=time.monotonic()-started,
        output_role='LOCAL_ONE_SHOT_PREDICTION_NO_REGULAR_JOURNAL')
    output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(result,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--inputs',required=True,type=Path)
    parser.add_argument('--model-dir',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--as-of');args=parser.parse_args()
    result=predict(args.inputs,args.model_dir,args.output,args.as_of)
    print(json.dumps({k:v for k,v in result.items() if k not in {'events','observation_projection','code_sha256'}},indent=2))
