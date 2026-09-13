#!/usr/bin/env python3
"""Chronological source-group comparison on the archived weather dataset.

Fits small transparent ridge corrections, never an execution policy. JSON model
artifacts are portable and carry their older forecast-product cohort explicitly.
"""
from __future__ import annotations

import argparse
from collections import Counter,defaultdict
from datetime import datetime,timezone
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.causal_weather_cases_v1 import FEATURE_GROUPS,stamp


def weights(rows):
    import numpy as np
    counts=Counter((r['station'],r['target_date']) for r in rows)
    return np.array([1/counts[r['station'],r['target_date']] for r in rows])


def eligible(rows,parts,cutoff,training):
    result=[]
    for row in rows:
        if not row['weather_fit_eligible'] or row['split'] not in parts:continue
        available=stamp(row['feature_cutoff_utc'])
        if training:
            if available>=cutoff or stamp(row['outcome']['known_by_utc'])>=cutoff:continue
        elif available<cutoff:continue
        result.append(row)
    return result


def matrix(rows,model):
    import numpy as np
    names=model['feature_names'];numeric=np.array([[r['features'][n] if r['features'][n] is not None else np.nan for n in names] for r in rows],dtype=float)
    missing=~np.isfinite(numeric)
    filled=np.where(missing,np.array(model['medians']),numeric)
    standardized=(filled-np.array(model['means']))/np.array(model['scales'])
    station=np.array([[float(r['station']==s) for s in model['stations']] for r in rows])
    return np.column_stack([np.ones(len(rows)),standardized,missing.astype(float),station])


def fit(rows,names,alpha,cohort):
    import numpy as np
    if not rows or any(r['feature_product_cohort']!=cohort for r in rows):raise ValueError('training_cohort_mismatch')
    numeric=np.array([[r['features'][n] if r['features'][n] is not None else np.nan for n in names] for r in rows],dtype=float)
    medians=np.array([np.median(c[np.isfinite(c)]) if np.isfinite(c).any() else 0. for c in numeric.T])
    filled=np.where(np.isfinite(numeric),numeric,medians)
    w=weights(rows);means=np.average(filled,axis=0,weights=w)
    scales=np.sqrt(np.average((filled-means)**2,axis=0,weights=w));scales[scales<1e-8]=1
    model=dict(schema_version='causal_intraday_ridge_v1',feature_product_cohort=cohort,feature_names=names,
        stations=sorted({r['station'] for r in rows}),medians=medians.tolist(),means=means.tolist(),scales=scales.tolist(),alpha=alpha,
        economic_eligible=False,decision_influence=False,promotion_allowed=False)
    x=matrix(rows,model);y=np.array([r['outcome']['final_tmax_c']-r['features']['forecast_mean_c'] for r in rows])
    penalty=np.eye(x.shape[1])*alpha;penalty[0,0]=0
    coefficient=np.linalg.solve(x.T@(w[:,None]*x)+penalty,x.T@(w*y))
    if not np.isfinite(coefficient).all():raise ValueError('nonfinite_model')
    model['coefficients']=coefficient.tolist()
    model['training_rows']=len(rows);model['training_station_days']=len({(r['station'],r['target_date']) for r in rows})
    return model


def predict(rows,model):
    import numpy as np
    if any(r['feature_product_cohort']!=model['feature_product_cohort'] for r in rows):raise ValueError('prediction_cohort_mismatch')
    if not rows:return np.array([])
    return np.array([r['features']['forecast_mean_c'] for r in rows])+matrix(rows,model)@np.array(model['coefficients'])


def metrics(rows,predictions):
    import numpy as np
    if not rows:raise ValueError('empty_evaluation')
    truth=np.array([r['outcome']['final_tmax_c'] for r in rows]);base=np.array([r['features']['forecast_mean_c'] for r in rows]);w=weights(rows)
    delta=predictions-truth;raw=base-truth
    result=dict(rows=len(rows),station_days=len({(r['station'],r['target_date']) for r in rows}),dates=len({r['target_date'] for r in rows}),
        mae_c=float(np.average(abs(delta),weights=w)),rmse_c=float(np.sqrt(np.average(delta**2,weights=w))),bias_c=float(np.average(delta,weights=w)),
        baseline_mae_c=float(np.average(abs(raw),weights=w)),mae_delta_vs_baseline_c=float(np.average(abs(delta)-abs(raw),weights=w)))
    result['by_phase']=[];result['by_date']=[]
    for field,key in [('phase','by_phase'),('target_date','by_date')]:
        for value in sorted({r[field] for r in rows}):
            ids=[i for i,r in enumerate(rows) if r[field]==value];group=[rows[i] for i in ids];gw=weights(group)
            result[key].append(dict(value=value,rows=len(ids),station_days=len({(r['station'],r['target_date']) for r in group}),
                mae_c=float(np.average(abs(delta[ids]),weights=gw)),baseline_mae_c=float(np.average(abs(raw[ids]),weights=gw))))
    return result


def evaluate(dataset,experiment_path,output):
    import numpy as np
    experiment=json.loads(experiment_path.read_text());summary=json.loads((dataset/'summary.json').read_text());policy=json.loads((dataset/'policy.json').read_text())
    if experiment.get('decision_influence') is not False or experiment.get('shadow_only') is not True or experiment.get('paid_api_allowed') is not False:raise ValueError('research_experiment_required')
    if output.exists() and any(output.iterdir()):raise ValueError('experiment_output_must_be_new')
    if hashlib.sha256((dataset/'cases.jsonl.gz').read_bytes()).hexdigest()!=summary['cases_sha256']:raise ValueError('dataset_hash_mismatch')
    with gzip.open(dataset/'cases.jsonl.gz','rt') as handle:rows=[json.loads(line) for line in handle]
    development_cutoff=stamp(policy['development_fit_cutoff_utc']);final_cutoff=stamp(policy['final_fit_cutoff_utc'])
    train=eligible(rows,{'development'},development_cutoff,True);valid=eligible(rows,{'validation'},development_cutoff,False)
    final_train=eligible(rows,{'development','validation'},final_cutoff,True);holdout=eligible(rows,{'holdout'},final_cutoff,False)
    if min(len({(r['station'],r['target_date']) for r in rs}) for rs in [train,final_train])<experiment['minimum_train_station_days']:raise ValueError('training_sample_too_small')
    validations=[];candidates=[]
    for name,groups in experiment['candidate_groups'].items():
        names=[n for group in groups for n in FEATURE_GROUPS[group]]
        for alpha in experiment['alphas']:
            model=fit(train,names,alpha,experiment['feature_product_cohort']);report=metrics(valid,predict(valid,model))
            report.update(candidate=name,alpha=alpha,feature_count=len(names));validations.append(report);candidates.append((report,model))
    chosen,selected_model=min(candidates,key=lambda item:(item[0]['mae_c'],item[0]['feature_count'],item[0]['candidate'],item[0]['alpha']))
    final_model=fit(final_train,selected_model['feature_names'],chosen['alpha'],experiment['feature_product_cohort'])
    predictions=predict(holdout,final_model);held=metrics(holdout,predictions)
    final_model.update(chosen_candidate=chosen['candidate'],historical_fit_cutoff_utc=final_cutoff.isoformat(),
        dataset_id=summary['identity']['dataset_id'],experiment_sha256=hashlib.sha256(experiment_path.read_bytes()).hexdigest())
    result=dict(schema_version='causal_intraday_experiment_result_v1',generated_at_utc=datetime.now(timezone.utc).isoformat(),
        dataset_id=summary['identity']['dataset_id'],dataset_sha256=summary['cases_sha256'],
        experiment_sha256=final_model['experiment_sha256'],code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),numpy_version=np.__version__,
        training_rows=len(train),validation_rows=len(valid),final_training_rows=len(final_train),holdout_rows=len(holdout),
        validation=validations,selected_recipe={k:chosen[k] for k in ['candidate','alpha','feature_count','mae_c','baseline_mae_c']},holdout=held,
        minimum_independent_dates=experiment['minimum_independent_dates_for_advantage_claim'],
        sufficient_dates_for_advantage_claim=held['dates']>=experiment['minimum_independent_dates_for_advantage_claim'],
        promotion_allowed=False,economic_eligible=False,decision_influence=False,
        limitations=['historical_archives_with_as_recorded_availability','older_operational_forecast_product_cohort_only',
        'station_day_weights_do_not_make_weather_days_independent','no_calibrated_token_probabilities','no_execution_or_profit_evidence'])
    output.mkdir(parents=True)
    for name,payload in [('report.json',result),('model.json',final_model),('experiment.json',experiment)]:
        (output/name).write_text(json.dumps(payload,indent=2,sort_keys=True,allow_nan=False)+'\n')
    with (output/'holdout_predictions.jsonl').open('w') as handle:
        for row,value in zip(holdout,predictions):
            handle.write(json.dumps(dict(case_id=row['case_id'],station=row['station'],target_date=row['target_date'],phase=row['phase'],
                feature_cutoff_utc=row['feature_cutoff_utc'],model_fit_cutoff_utc=final_cutoff.isoformat(),
                forecast_mean_c=row['features']['forecast_mean_c'],prediction_c=float(value),final_tmax_c=row['outcome']['final_tmax_c'],
                label_known_by_utc=row['outcome']['known_by_utc']),sort_keys=True)+'\n')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--dataset',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--experiment',type=Path,default=ROOT/'config/causal_intraday_experiment_v1.json');a=parser.parse_args()
    result=evaluate(a.dataset,a.experiment,a.output)
    print(json.dumps({k:v for k,v in result.items() if k not in {'validation','holdout'}},indent=2));print(json.dumps(result['holdout'],indent=2))
