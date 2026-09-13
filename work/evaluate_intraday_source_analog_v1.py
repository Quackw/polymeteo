#!/usr/bin/env python3
"""Development-only chronological replay; this is not a new held-out test.

The target measurement family is a conditioning variable for this weather
diagnostic, not a claim of historically captured market-rule availability.
"""
from collections import Counter,defaultdict
from datetime import datetime,timezone
import argparse,gzip,hashlib,json,math
from pathlib import Path
import sys,time

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from core.causal_weather_cases_v1 import stamp,fingerprint
from core.intraday_source_analog_v1 import (FAMILIES,observation_vector,select_analogs,summary,left_cdf,validate_model)


def evaluate(dataset,model_dir,output):
    if output.exists() and any(output.iterdir()):raise ValueError('diagnostic_output_must_be_new')
    started=time.monotonic();p=json.loads((model_dir/'policy.json').read_bytes());m=json.loads((model_dir/'model.json').read_bytes());validate_model(m,p)
    raw=(dataset/'cases.jsonl.gz').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=p['source_dataset_sha256']:raise ValueError('dataset_hash_mismatch')
    with gzip.open(dataset/'cases.jsonl.gz','rt') as stream:rows=[json.loads(l) for l in stream]
    by_phase={};excluded=Counter()
    inverse={v:k for k,v in FAMILIES.items()}
    for case in sorted(rows,key=lambda r:(r['feature_cutoff_utc'],r['case_id'])):
        if not '2026-09-01'<=case['target_date']<='2026-09-06':continue
        if (case.get('outcome') or {}).get('source_family') not in inverse:continue
        if case['label_status'] not in {'WEATHER_LABEL_AVAILABLE','LABEL_BELOW_OBSERVED_HIGH_WATER'}:continue
        try:observation_vector(case,p)
        except (ValueError,TypeError,KeyError) as exc:excluded[str(exc)]+=1;continue
        key=case['station'],case['target_date'],int(case['features']['local_hour']//6)
        by_phase.setdefault(key,case)
    # Bounded, outcome-independent deterministic subsampling after input eligibility.
    selected=sorted(sorted(by_phase.values(),key=lambda r:r['case_id'])[:500],key=lambda r:r['feature_cutoff_utc'])
    predictions=[]
    for case in selected:
        if time.monotonic()-started>180:raise ValueError('diagnostic_wall_limit')
        cutoff=stamp(case['feature_cutoff_utc']);family=inverse[case['outcome']['source_family']]
        prefix=[r for r in m['training_rows'] if r['target_date']<case['target_date'] and stamp(r['label_known_by_utc'])<=cutoff]
        # An explicitly retrospective reconstruction; never saved as a model
        # allegedly available in the past or admitted to the forward journal.
        historical=dict(m,training_rows=prefix,training_available_by_utc=cutoff.isoformat(),fitted_at_utc=cutoff.isoformat())
        base=dict(case_id=case['case_id'],station=case['station'],target_date=case['target_date'],
            local_hour=case['features']['local_hour'],cutoff_utc=cutoff.isoformat(),primary_family=family,
            truth_c=case['outcome']['final_tmax_c'],proxy_high_c=case['features']['wu_high_water_c'],
            past_training_rows=len(prefix),past_training_ids_sha256=fingerprint([r['case_id'] for r in prefix]),metrics={})
        for variant in ['full','without_metar','without_trends']:
            try:
                analog=select_analogs(case,family,historical,p,cutoff.isoformat(),variant)
                result=summary(analog['components'],analog['support_floor_c']);truth=base['truth_c'];high=base['proxy_high_c']
                result.update(neighbor_dates=analog['neighbor_dates'],neighbor_station_days=analog['neighbor_station_days'],
                    neighbors_sha256=fingerprint(analog['neighbors']),
                    probability_gain_at_least_one_c=1-left_cdf(high+1,analog['components'],analog['support_floor_c']))
                base['metrics']['analog_'+variant]=result
            except (ValueError,TypeError,KeyError) as exc:excluded[variant+':'+str(exc)]+=1
        for name,key in [('legacy_raw_forecast','forecast_mean_c'),('observed_proxy_no_more_gain','wu_high_water_c')]:
            value=case['features'].get(key)
            if value is not None:base['metrics'][name]=dict(mean_c=value)
        value=(case.get('reference_predictions') or {}).get('saved_calibrated_mean_c')
        if value is not None:base['metrics']['saved_legacy_model']=dict(mean_c=value)
        predictions.append(base)
    groups=defaultdict(list)
    for row in predictions:
        for name,value in row['metrics'].items():
            for group in ['ALL',row['primary_family'],'hour_'+str(int(row['local_hour']//6)*6)]:groups[name,group].append((row,value))
    metrics=[]
    for (name,group),values in sorted(groups.items()):
        sd=Counter((r['station'],r['target_date']) for r,_ in values)
        weights=[1/sd[r['station'],r['target_date']] for r,_ in values];total=sum(weights)
        mae=sum(w*abs(v['mean_c']-r['truth_c']) for w,(r,v) in zip(weights,values))/total
        entry=dict(model=name,group=group,rows=len(values),station_days=len(sd),mae_c=mae)
        if name.startswith('analog_'):
            entry['coverage_80']=sum(w*(v['quantiles_c']['0.1']<=r['truth_c']<=v['quantiles_c']['0.9']) for w,(r,v) in zip(weights,values))/total
            entry['brier_gain_ge_one_c']=sum(w*(v['probability_gain_at_least_one_c']-float(r['truth_c']>=r['proxy_high_c']+1))**2 for w,(r,v) in zip(weights,values))/total
        paired=[(r,v) for r,v in values if 'legacy_raw_forecast' in r['metrics']]
        if paired:
            counts=Counter((r['station'],r['target_date']) for r,_ in paired);ws=[1/counts[r['station'],r['target_date']] for r,_ in paired]
            entry['paired_delta_mae_vs_legacy_raw_c']=sum(w*(abs(v['mean_c']-r['truth_c'])-abs(r['metrics']['legacy_raw_forecast']['mean_c']-r['truth_c'])) for w,(r,v) in zip(ws,paired))/sum(ws)
            entry['paired_rows']=len(paired)
        metrics.append(entry)
    report=dict(schema_version='intraday_source_analog_development_replay_v1',generated_at_utc=datetime.now(timezone.utc).isoformat(),
        selected_cases=len(selected),eligible_station_day_phase_cases=len(by_phase),evaluated_cases=len(predictions),
        exclusions=dict(excluded),metrics=metrics,wall_seconds=time.monotonic()-started,
        code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),model_content_sha256=m['content_sha256'],
        dependency_sha256={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in
            ['core/intraday_source_analog_v1.py','core/causal_weather_cases_v1.py','core/active_station_scope_v1.py']},
        dataset_sha256=hashlib.sha256(raw).hexdigest(),
        fresh_holdout=False,promotion_allowed=False,economic_eligible=False,
        limitations=['previously_inspected_dates_development_diagnostic_only','historical_rule_family_availability_not_attested',
            'raw_forecast_is_legacy_ifs_aifs_not_the_native_free_core','no_native_blend_skill_or_pnl_measured',
            'diagnostic_summaries_are_descriptive_no_significance_claim'])
    output.mkdir(parents=True)
    (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    (output/'predictions.jsonl').write_text(''.join(json.dumps(r,sort_keys=True)+'\n' for r in predictions))
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--dataset',type=Path,required=True)
    parser.add_argument('--model-dir',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    r=evaluate(args.dataset,args.model_dir,args.output);print(json.dumps(r,indent=2))
