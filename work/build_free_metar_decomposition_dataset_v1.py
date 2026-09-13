#!/usr/bin/env python3
"""Offline receipt-bound targets for remaining heating and settlement intervals.

Sampled METAR coverage is never labelled a continuous or settlement maximum.
This builder neither fits weights nor changes the prospective journals.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import gzip
import math
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.free_market_model_v2 import fingerprint, utc
from core.free_metar_calibration_v1 import inspect_prediction, policy_check
from core.free_metar_intraday_v1 import components
from core.free_metar_observations_v1 import decode, station_day
from core.free_metar_outcome_score_v1 import case_losses
from core.native_outcome_score_v1 import require, resolved_event
from work.run_native_outcome_score_v1 import encoded


def inspect_portable(row, policy, model_policy):
    """Permit only bounded libm roundoff; never rewrite the frozen source."""
    try:
        return inspect_prediction(row, policy, model_policy), 0.
    except ValueError as exc:
        if str(exc) != 'calibration_saved_components_changed': raise
    r = row['prediction']; variant = policy['base_variant']
    rebuilt = components(r['forecast_inputs'], r['observation'], model_policy, r['decision_at_utc'], variant)
    saved = r['distributions'][variant]['components']; maximum = 0.
    require(len(rebuilt)==len(saved), 'dataset_component_count_changed')
    for a,b in zip(rebuilt,saved):
        require(set(a)==set(b), 'dataset_component_fields_changed')
        for k in a:
            if a[k]==b[k]: continue
            require(type(a[k]) in (int,float) and type(b[k]) in (int,float), 'dataset_component_value_changed')
            delta=abs(a[k]-b[k])
            require(math.isfinite(delta) and delta<=1e-12,'dataset_component_numeric_drift')
            maximum=max(maximum,delta)
    check=deepcopy(row);check['prediction']['distributions'][variant]['components']=rebuilt
    result=inspect_prediction(check,policy,model_policy)
    result['components']=saved
    return result,maximum


def merge_observations(records):
    """Reconcile corrections across responses, without changing frozen features."""
    groups = defaultdict(list)
    for r in records:
        groups[r['station'], r['observed_at_utc']].append(r)
    accepted, conflicts = [], []
    for key, versions in sorted(groups.items()):
        versions.sort(key=lambda r: (utc(r['provider_received_at_utc']), r['row_sha256']))
        latest = versions[-1]
        changed = len({r['temperature_c'] for r in versions}) > 1
        tied = [r for r in versions if r['provider_received_at_utc'] == latest['provider_received_at_utc']]
        if changed and (not latest['correction'] or len({r['temperature_c'] for r in tied}) > 1):
            conflicts.append(key); continue
        same = [r for r in versions if r['row_sha256'] == latest['row_sha256']]
        selected = dict(min(same, key=lambda r: utc(r['available_at_utc'])))
        selected['evidence_response_sha256s'] = sorted({r['source_response_sha256'] for r in versions})
        accepted.append(selected)
    return accepted, conflicts


def day_target(records, station, day, zone, as_of, latest_receipt, conflicts=()):
    tz = ZoneInfo(zone); date = datetime.fromisoformat(day).date()
    start = datetime.combine(date, datetime.min.time(), tz).astimezone(timezone.utc)
    end = datetime.combine(date + timedelta(days=1), datetime.min.time(), tz).astimezone(timezone.utc)
    rows = sorted([r for r in records if r['station'] == station and start <= utc(r['observed_at_utc']) < end],
                  key=lambda r: utc(r['observed_at_utc']))
    reasons = []
    if utc(as_of) < end + timedelta(minutes=90): reasons.append('day_not_closed_with_90m_receipt_margin')
    if latest_receipt is None or utc(latest_receipt) < end + timedelta(minutes=90): reasons.append('post_day_receipt_missing')
    if any(s == station and start <= utc(t) < end for s, t in conflicts): reasons.append('conflicting_observation_versions')
    gaps = []
    if rows:
        times = [start] + [utc(r['observed_at_utc']) for r in rows] + [end]
        gaps = [(b-a).total_seconds()/60 for a,b in zip(times,times[1:])]
        if max(gaps) > 90: reasons.append('sample_gap_over_90_minutes')
    else: reasons.append('no_day_observations')
    return dict(status='SAMPLED_DAY_READY' if not reasons else 'PENDING_OR_INCOMPLETE', reasons=reasons,
        day_end_utc=end.isoformat(), sample_count=len(rows), max_gap_minutes=max(gaps) if gaps else None,
        sampled_day_high_c=max(r['temperature_c'] for r in rows) if rows else None,
        target_known_by_utc=max([latest_receipt]+[r['available_at_utc'] for r in rows], key=utc) if latest_receipt else None,
        continuous_day_coverage_proven=False, official_daily_max_proven=False,
        observation_rows=rows)


def support(rows, field):
    selected = [r for r in rows if r[field]]
    return dict(cases=len(selected), station_days=len({(r['station'],r['local_date']) for r in selected}),
        dates=len({r['local_date'] for r in selected}), stations=len({r['station'] for r in selected}))


def build(bundle, calibration_policy):
    p = calibration_policy; policy_check(p)
    require(bundle['schema']=='decomposition_source_bundle_v1','dataset_bundle_schema')
    require(bundle['runtime_identity']['status']=='PROVEN','dataset_runtime_unverified')
    at = bundle['captured_at_utc']; sm = bundle['score_meta']; pm = bundle['producer_meta']
    require(sm['identity']==p['source_score_identity'] and pm['identity']==p['source_collection_identity'], 'dataset_source_identity')
    require(pm['model_identity']==p['source_model_identity'], 'dataset_model_identity')
    require(bundle['verified_producer_rows']==len(bundle['cases'])<=1500,'dataset_case_count')
    for code in (json.loads(pm['code']), json.loads(sm['code']), bundle['code_hashes']):
        for name,digest in code.items():
            require(hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,'dataset_code_changed:'+name)
    inputs = bundle['inputs']
    for digest,raw in inputs.items():
        require(hashlib.sha256(raw.encode()).hexdigest()==digest,'dataset_raw_input_hash')
    plans = {r['row']['input_ids']['plan'] for r in bundle['cases']}
    stations = {}
    for digest in sorted(plans):
        for s in json.loads(inputs[digest])['stations']:
            require(stations.setdefault(s['icao'],s)==s,'dataset_station_metadata_changed')
    products, observations, latest = {}, [], {}
    for entry in bundle['metar_entries']:
        key = fingerprint(entry)
        if key in products: continue
        receipt = entry['receipt']
        product = decode(inputs[receipt['sha256']].encode(), receipt, stations, at, entry['station_ids'],entry['hours'])
        products[key] = product; observations.extend(product['records'])
        # A failed/missing station response cannot attest post-day coverage.
        for s in {r['station'] for r in product['records']}:
            latest[s] = max(latest.get(s,receipt['received_at_utc']),receipt['received_at_utc'],key=utc)
    records, conflicts = merge_observations(observations)
    finals = {}
    for f in bundle['finals']:
        rebuilt = resolved_event(inputs[f['raw_gamma_sha256']].encode(), f['receipt'], f['event_slug'],at,f['local_date'])
        require(rebuilt==f,'dataset_final_replay_mismatch')
        require(f['event_slug'] not in finals,'dataset_duplicate_final')
        finals[f['event_slug']] = f
    rows, days, excluded = [], {}, Counter(); seen = set(); roundoff = []
    embargo = (utc(at).date()-timedelta(days=p['local_date_embargo_days'])).isoformat()
    for wrapped in sorted(bundle['cases'],key=lambda w:w['row']['id']):
        row=wrapped['row']; r=row['prediction']; key=row['id']
        require(key not in seen,'dataset_duplicate_case');seen.add(key)
        require(row['code_ids']==json.loads(pm['code']),'dataset_case_code_identity')
        inspected,delta=inspect_portable(row,p,json.loads(inputs[row['input_ids']['model_policy']]))
        if delta:roundoff.append(dict(case_id=key,max_absolute_difference=delta))
        require(utc(row['cutoff_utc'])<=utc(at),'dataset_future_predictor')
        product=products[fingerprint(row['metar_entry'])]
        obs=station_day(product,stations[row['station']],row['local_date'],row['cutoff_utc'])
        require(obs==r['observation'],'dataset_frozen_observation_replay')
        daykey=(row['station'],row['local_date'])
        if daykey not in days:
            days[daykey]=day_target(records,*daykey,r['timezone'],at,latest.get(row['station']),conflicts)
        target=days[daykey]; reasons=[]
        if key in bundle['conflicts'] or r['event_slug'] in bundle['quarantines']:reasons.append('source_quarantined')
        if inspected is None: reasons.append('base_variant_unavailable')
        final=finals.get(r['event_slug']); interval=None
        if final:
            case_losses(row,final,at,json.loads(sm['policy']))
            winner=next(c for c in r['contracts'] if c['token_id']==final['winning_yes_token'])
            interval=winner['interval_c']
        rest=[v for v in target['observation_rows'] if utc(v['observed_at_utc'])>utc(row['cutoff_utc'])]
        ready=target['status']=='SAMPLED_DAY_READY' and bool(rest)
        remain=max(v['temperature_c'] for v in rest) if ready else None
        if target['status']!='SAMPLED_DAY_READY':reasons.extend(target['reasons'])
        elif not rest:reasons.append('remaining_window_has_no_samples')
        if not final:reasons.append('market_final_missing')
        date_eligible=row['local_date']<=embargo
        if not date_eligible:reasons.append('two_day_training_embargo')
        eligible=not ('source_quarantined' in reasons or inspected is None)
        gap={edge:(None if v is None else v-target['sampled_day_high_c']) for edge,v in interval.items()} if interval and target['status']=='SAMPLED_DAY_READY' else None
        features=dict(sampled_high_at_prediction_c=obs['sampled_high_water_c'],current_c=obs['current_c'],
            components=[dict(model=c['model'],family=c['family'],weight=c['weight'],remaining_mean_c=c['raw_remaining_peak_c']+c['applied_bias_c'],sigma_c=c['sigma_c'],forecast_row_sha256=c['forecast_row_sha256']) for c in inspected['components']] if inspected else [],
            forecast_products=[{k:f[k] for k in ['model','product','cycle_utc','available_at_utc','sampling_hours','row_sha256']} for f in r['forecast_inputs']])
        value=dict(case_id=key,station=row['station'],local_date=row['local_date'],local_hour=row['local_hour'],timezone=r['timezone'],event_slug=r['event_slug'],
            prediction_at_utc=row['cutoff_utc'],declared_primary_family=r['source_role']['primary_source_family'],actual_settlement_source='UNATTESTED',
            features=features,remaining_sampled_peak_c=remain,remaining_gain_over_frozen_high_c=max(0.,remain-obs['sampled_high_water_c']) if ready else None,
            new_sampled_record_after_prediction=(remain>obs['sampled_high_water_c']) if ready else None,
            sampled_day_high_c=target['sampled_day_high_c'] if target['status']=='SAMPLED_DAY_READY' else None,
            coverage={k:v for k,v in target.items() if k!='observation_rows'},
            market_winning_interval_c=interval,market_minus_sampled_metar_interval_c=gap,
            market_label_known_by_utc=final['label_known_by_utc'] if final else None,
            heating_target_ready=ready and eligible,market_target_ready=bool(final) and eligible,
            joint_target_ready=ready and bool(final) and eligible,
            heating_training_eligible=ready and eligible and date_eligible,
            joint_training_eligible=ready and bool(final) and eligible and date_eligible,
            source_specific_gap_training_eligible=False,source_specific_gap_exclusion='actual_settlement_source_unattested',
            split_group=row['local_date'],split_assignment='UNASSIGNED_INSUFFICIENT_DATES',
            exclusion_reasons=sorted(set(reasons)),
            provenance=dict(source_case_signature=wrapped['source_signature'],source_case_blob_sha256=wrapped['blob_sha256'],input_ids=row['input_ids'],
                observation_target_rows_sha256=fingerprint(target['observation_rows']),outcome_signature=final['outcome_signature'] if final else None))
        value['row_sha256']=fingerprint(value);rows.append(value);excluded.update(value['exclusion_reasons'])
    groups=defaultdict(list)
    for row in rows:groups[row['declared_primary_family']+'/'+str(row['local_hour']//6)].append(row)
    report=dict(schema_version='free_metar_decomposition_dataset_v1',captured_at_utc=at,
        source_bundle_sha256=fingerprint(bundle),source_identities={'score':sm['identity'],'producer':pm['identity'],'model':pm['model_identity']},
        numeric_replay_tolerance=1e-12,roundoff_cases=roundoff,source_cases=len(rows),raw_final_events_replayed=len(finals),metar_responses_replayed=len(products),metar_unique_observations=len(records),metar_conflicts=len(conflicts),
        support={field:support(rows,field) for field in ['heating_target_ready','market_target_ready','joint_target_ready','heating_training_eligible','joint_training_eligible']},
        by_group={k:{field:support(v,field) for field in ['heating_target_ready','joint_target_ready','joint_training_eligible']} for k,v in sorted(groups.items())},
        exclusions=dict(excluded),last_training_date=embargo,
        min_support_per_group={k:p[k] for k in ['min_station_days','min_distinct_dates','min_stations']},
        status='DATASET_BUILT_FIT_NOT_RUN',weights_fitted=False,weights_deployed=False,decision_influence=False,network_requests=0,profit_verified=False,
        source_specific_gap_fit_allowed=False,source_specific_gap_reason='actual_settlement_source_unattested',
        verification_scope='producer bytes compared on server; raw METAR and Gamma replay; frozen observations and predictor geometry replay; full forecast grid reconstruction not repeated',
        rows_sha256=fingerprint(rows))
    return report,rows,records


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--bundle',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();require(not args.output.exists(),'dataset_output_exists')
    require(args.bundle.stat().st_size<16000000,'dataset_compressed_limit')
    with gzip.open(args.bundle,'rb') as f: raw=f.read(64000001)
    require(len(raw)<=64000000,'dataset_uncompressed_limit')
    bundle=json.loads(raw);report,rows,records=build(bundle,json.loads((ROOT/'config/free_metar_calibration_v1.json').read_bytes()))
    report['builder_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    report['bundle_file_sha256']=hashlib.sha256(args.bundle.read_bytes()).hexdigest()
    args.output.mkdir(parents=True)
    for name,data in [('rows.jsonl',rows),('observations.jsonl',records)]:
        (args.output/name).write_bytes(b''.join(encoded(r)+b'\n' for r in data))
    (args.output/'report.json').write_bytes(encoded(report)+b'\n')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
