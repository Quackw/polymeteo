#!/usr/bin/env python3
"""Replay a local diagnostic and independently reduce its station-day metrics.

This verifies reproducibility and recorded-time constraints, not predictive
advantage, historical market-rule availability, or execution.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.causal_weather_cases_v1 import fingerprint, stamp
from core.intraday_source_analog_v1 import FAMILIES,fit,left_cdf,select_analogs,summary,validate_model
from work.evaluate_causal_intraday_baseline_v1 import eligible


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def read_rows(path):
    with gzip.open(path,'rt') as handle:return [json.loads(line) for line in handle]


def close(a,b):
    if not math.isclose(a,b,rel_tol=1e-11,abs_tol=1e-11):raise ValueError(f'metric_mismatch:{a}:{b}')


def verify(dataset,model_dir,diagnostic,legacy_dataset,legacy_audit,output):
    if output.exists():raise ValueError('verification_output_must_be_new')
    policy=json.loads((model_dir/'policy.json').read_bytes())
    model=json.loads((model_dir/'model.json').read_bytes());validate_model(model,policy)
    report=json.loads((diagnostic/'report.json').read_bytes())
    for name,value in report['dependency_sha256'].items():
        if sha(ROOT/name)!=value:raise ValueError('diagnostic_dependency_changed:'+name)
    if sha(ROOT/'work/evaluate_intraday_source_analog_v1.py')!=report['code_sha256']:raise ValueError('evaluator_changed')
    dataset_sha=sha(dataset/'cases.jsonl.gz')
    if dataset_sha!=report['dataset_sha256'] or model['content_sha256']!=report['model_content_sha256']:raise ValueError('input_identity_mismatch')
    cases=read_rows(dataset/'cases.jsonl.gz');indexed={r['case_id']:r for r in cases}
    rebuilt=fit(cases,policy,dataset_sha,fitted_at=model['fitted_at_utc'])
    if rebuilt!=model:raise ValueError('frozen_fit_does_not_reproduce')
    predictions=[json.loads(line) for line in (diagnostic/'predictions.jsonl').read_text().splitlines()]
    if len(predictions)!=report['evaluated_cases'] or len({r['case_id'] for r in predictions})!=len(predictions):raise ValueError('prediction_count_or_duplicate')
    grouped=defaultdict(lambda:defaultdict(lambda:defaultdict(list)))
    checked_neighbors=0
    for row in predictions:
        case=indexed[row['case_id']];cutoff=stamp(row['cutoff_utc'])
        if case['outcome']['source_family']!=FAMILIES[row['primary_family']]:raise ValueError('label_family_changed')
        close(case['outcome']['final_tmax_c'],row['truth_c'])
        close(case['features']['wu_high_water_c'],row['proxy_high_c'])
        prefix=[r for r in model['training_rows'] if r['target_date']<case['target_date'] and stamp(r['label_known_by_utc'])<=cutoff]
        if len(prefix)!=row['past_training_rows'] or fingerprint([r['case_id'] for r in prefix])!=row['past_training_ids_sha256']:raise ValueError('past_training_changed')
        historical=dict(model,training_rows=prefix,training_available_by_utc=cutoff.isoformat(),fitted_at_utc=cutoff.isoformat())
        for name,value in row['metrics'].items():
            if name.startswith('analog_'):
                result=select_analogs(case,row['primary_family'],historical,policy,cutoff.isoformat(),name.removeprefix('analog_'))
                if fingerprint(result['neighbors'])!=value['neighbors_sha256']:raise ValueError('neighbors_changed')
                keys=set()
                for neighbor in result['neighbors']:
                    original=indexed[neighbor['case_id']];key=(original['station'],original['target_date'])
                    if key in keys or original['target_date']>=case['target_date']:raise ValueError('future_or_duplicate_neighbor')
                    if stamp(original['outcome']['known_by_utc'])>cutoff:raise ValueError('future_neighbor_label')
                    if original['outcome']['source_family']!=FAMILIES[row['primary_family']]:raise ValueError('neighbor_wrong_source')
                    keys.add(key);checked_neighbors+=1
                replay=summary(result['components'],result['support_floor_c'])
                close(replay['mean_c'],value['mean_c'])
                for q,predicted in replay['quantiles_c'].items():close(predicted,value['quantiles_c'][q])
                close(1-left_cdf(row['proxy_high_c']+1,result['components'],result['support_floor_c']),value['probability_gain_at_least_one_c'])
            else:
                expected={'legacy_raw_forecast':case['features']['forecast_mean_c'],
                    'observed_proxy_no_more_gain':case['features']['wu_high_water_c'],
                    'saved_legacy_model':case['reference_predictions']['saved_calibrated_mean_c']}[name]
                close(expected,value['mean_c'])
            metrics={'mae_c':abs(value['mean_c']-row['truth_c'])}
            if name.startswith('analog_'):
                metrics['coverage_80']=float(value['quantiles_c']['0.1']<=row['truth_c']<=value['quantiles_c']['0.9'])
                metrics['brier_gain_ge_one_c']=(value['probability_gain_at_least_one_c']-float(row['truth_c']>=row['proxy_high_c']+1))**2
            # Independent reduction: mean within each station-day, then mean
            # over station-days; the evaluator instead uses per-row weights.
            for group in ['ALL',row['primary_family'],'hour_'+str(int(row['local_hour']//6)*6)]:
                for metric,score in metrics.items():grouped[name,group][metric][row['station'],row['target_date']].append(score)
    for entry in report['metrics']:
        for metric,days in grouped[entry['model'],entry['group']].items():
            close(sum(sum(values)/len(values) for values in days.values())/len(days),entry[metric])
    oldrows=read_rows(legacy_dataset/'cases.jsonl.gz');oldpolicy=json.loads((legacy_dataset/'policy.json').read_bytes())
    splits={}
    for name,parts,clock,training in [('train',{'development'},'development_fit_cutoff_utc',True),
        ('validation',{'validation'},'development_fit_cutoff_utc',False),
        ('final_train',{'development','validation'},'final_fit_cutoff_utc',True),('holdout',{'holdout'},'final_fit_cutoff_utc',False)]:
        selected=eligible(oldrows,parts,stamp(oldpolicy[clock]),training)
        splits[name]={'rows':len(selected),'families':dict(Counter(r['outcome']['source_family'] for r in selected))}
    if splits!=json.loads(legacy_audit.read_bytes()):raise ValueError('legacy_source_split_mismatch')
    result=dict(schema_version='intraday_source_analog_verification_v1',verified_at_utc=datetime.now(timezone.utc).isoformat(),
        verdict='REPLAY_AND_RECORDED_CLOCK_CONSTRAINTS_VERIFIED',predictions=len(predictions),analog_variants_replayed=3*len(predictions),
        neighbor_occurrences_checked=checked_neighbors,metric_groups_independently_reduced=len(report['metrics']),
        frozen_model_rebuilt=True,legacy_source_split_reproduced=True,legacy_dataset_sha256=sha(legacy_dataset/'cases.jsonl.gz'),
        input_sha256={str(path.relative_to(ROOT)):sha(path) for path in [dataset/'cases.jsonl.gz',model_dir/'model.json',model_dir/'policy.json',diagnostic/'report.json',diagnostic/'predictions.jsonl',legacy_audit]},
        verifier_sha256=sha(Path(__file__)),economic_eligible=False,promotion_allowed=False,fresh_holdout=False,
        limitations=['replay_uses_same_prediction_core_not_independent_statistical_validation',
            'source_family_conditioning_not_historical_market_rule_receipt','recorded_label_time_not_first_publication_attestation'])
    output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for name in ['dataset','model-dir','diagnostic','legacy-dataset','legacy-audit','output']:parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args();print(json.dumps(verify(**{k:v.resolve() for k,v in vars(args).items()}),indent=2))
