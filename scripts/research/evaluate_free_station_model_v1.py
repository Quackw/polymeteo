#!/usr/bin/env python3
"""Freeze and evaluate a causal IFS/AIFS station baseline. No runtime mutation."""
import argparse
from collections import Counter
from datetime import datetime,timezone
import hashlib,json,math,statistics,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from core.free_station_model_v1 import fit,predict,celsius_bins,timestamp
from scripts.research.measure_forecast_source_value_v2 import load_truth, paired


def run(rows_path, frozen_root, output, as_of):
    truth,manifest=load_truth(frozen_root)
    rows=[]
    for line in rows_path.open():
        r=json.loads(line);t=truth.get((r['station'],r['day']))
        if not t or not {'ifs','aifs'}<=r['forecasts'].keys():continue
        r['truth_family']=t['family'];rows.append(r)
    evaluated=[]
    for r in rows:
        calibration=fit(rows,r['station'],r['local_hour'],r['truth_family'],r['cutoff_utc'],r['day'])
        p=predict({m:r['forecasts'][m] for m in ['ifs','aifs']},calibration)
        evaluated.append({**r,'candidate':p['corrected_mean_c'],'calibration':calibration})
    result={'schema_version':'free_station_baseline_v1','as_of_utc':as_of,'shadow_only':True,'decision_influence':False,'evaluation':'retrospective_causal_replay_not_unseen_holdout','forward_boundary_utc':as_of,'training_window_days':45,'station_shrinkage_pseudo_days':10,'input_rows_sha256':hashlib.sha256(rows_path.read_bytes()).hexdigest(),'truth_manifest':manifest,'rows':len(rows),'truth_families':dict(Counter(r['truth_family'] for r in rows)),'comparisons':{},'limits':['not_current_atomic_model_replay','IFS_AIFS_diagnostic_baseline','no_new_direct_GFS_ICON_history_yet','mixed_truth_families_kept_separate','distribution_not_market_calibrated','no_PnL_claim']}
    for hour in [0,6,12]:
        subset=[r for r in evaluated if r['local_hour']==hour and r['calibration']['status']=='fitted_shadow']
        result['comparisons'][str(hour)]=paired(subset,'baseline','candidate')
    # Reproduce the prior audit's station-only bias reference, not just raw models.
    # This remains an audited diagnostic reference, never a claim of atomic replay.
    result['comparison_to_prior_audit_station_bias']={}
    for hour in [0,6,12]:
        matched=[]
        for r in evaluated:
            if r['local_hour']!=hour or r['calibration']['status']!='fitted_shadow':continue
            prior=[p for p in rows if p['station']==r['station'] and p['local_hour']==hour
                   and p['day']<r['day'] and p.get('truth_available')
                   and timestamp(p['truth_available'])<timestamp(r['cutoff_utc'])]
            if len(prior)<5:continue
            matched.append({**r,'baseline':r['baseline']+statistics.mean(p['actual']-p['baseline'] for p in prior)})
        result['comparison_to_prior_audit_station_bias'][str(hour)]=paired(matched,'baseline','candidate')
    keys=sorted({(r['station'],r['local_hour'],r['truth_family']) for r in rows})
    calibration={f'{s}|{h}|{family}':fit(rows,s,h,family,as_of,'2026-09-08') for s,h,family in keys}
    output.mkdir(parents=True,exist_ok=True)
    (output/'baseline_evaluation.json').write_text(json.dumps(result,indent=2)+'\n')
    (output/'calibration.json').write_text(json.dumps({'schema_version':'free_station_calibration_v1','as_of_utc':as_of,'shadow_only':True,'decision_influence':False,'input_rows_sha256':result['input_rows_sha256'],'cells':calibration},indent=2)+'\n')
    with (output/'baseline_predictions.jsonl').open('w') as f:
        for r in evaluated:f.write(json.dumps(r,sort_keys=True)+'\n')
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--rows',type=Path,required=True);p.add_argument('--frozen-root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--as-of',required=True);a=p.parse_args();r=run(a.rows,a.frozen_root,a.output,a.as_of)
    print(json.dumps({'rows':r['rows'],'comparisons':{h:{k:v[k] for k in ['delta_mae_c_candidate_minus_baseline','date_cluster_bootstrap_95pct']} for h,v in r['comparisons'].items()}}))
