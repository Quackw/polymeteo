#!/usr/bin/env python3
"""Freeze an observation-only source-specific model from the recovered dataset."""
from datetime import datetime, timezone
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.intraday_source_analog_v1 import fit, validate_model


def build(dataset, policy_path, output):
    if output.exists() and any(output.iterdir()):raise ValueError('model_output_must_be_new')
    policy=json.loads(policy_path.read_bytes());path=dataset/'cases.jsonl.gz'
    if path.stat().st_size>16000000:raise ValueError('compressed_dataset_too_large')
    sha=hashlib.sha256(path.read_bytes()).hexdigest()
    if sha!=policy['source_dataset_sha256']:raise ValueError('dataset_hash_mismatch')
    rows=[];expanded=0
    with gzip.open(path,'rt') as stream:
        for line in stream:
            expanded+=len(line.encode())
            if len(rows)>=policy['max_training_rows'] or expanded>150000000:raise ValueError('expanded_dataset_limit')
            rows.append(json.loads(line))
    model=fit(rows,policy,sha);validate_model(model,policy)
    raw=json.dumps(model,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n'
    if len(raw)>policy['max_model_bytes']:raise ValueError('model_size_limit')
    report=dict(schema_version='intraday_source_analog_build_receipt_v1',built_at_utc=datetime.now(timezone.utc).isoformat(),
        model_sha256=hashlib.sha256(raw).hexdigest(),content_sha256=model['content_sha256'],model_bytes=len(raw),
        dataset_sha256=sha,source_rows=len(rows),training_rows=len(model['training_rows']),
        policy_sha256=hashlib.sha256(policy_path.read_bytes()).hexdigest(),groups=model['groups'],rejected=model['rejected_rows'],
        code_sha256={n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in
            ['core/intraday_source_analog_v1.py','core/causal_weather_cases_v1.py','work/build_intraday_source_analog_v1.py']},
        old_forecast_values_used=False,heldout_advantage_tested=False,economic_eligible=False,promotion_allowed=False)
    output.mkdir(parents=True)
    (output/'model.json').write_bytes(raw);(output/'policy.json').write_bytes(policy_path.read_bytes())
    (output/'build_receipt.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--dataset',type=Path,required=True)
    parser.add_argument('--policy',type=Path,default=ROOT/'config/intraday_source_analog_v1.json')
    parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    print(json.dumps(build(args.dataset,args.policy,args.output),indent=2))
