#!/usr/bin/env python3
"""Bounded offline weather dataset from preserved atomic passport generations."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.causal_weather_cases_v1 import (FEATURE_GROUPS, FEATURE_NAMES, build_labels,
    extract_cases, fingerprint, join_label, policy_check, stamp)


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix+'.incoming')
    tmp.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)+'\n')
    tmp.replace(path)


def read_archive(path, policy):
    if path.stat().st_size > policy['max_archive_compressed_bytes']:
        raise ValueError('compressed_size_limit')
    raw = path.read_bytes()
    with gzip.open(path, 'rb') as handle:
        expanded = handle.read(policy['max_archive_expanded_bytes']+1)
    if len(expanded) > policy['max_archive_expanded_bytes']:
        raise ValueError('expanded_size_limit')
    receipt_path = path.with_suffix(path.suffix+'.receipt.json')
    receipt = json.loads(receipt_path.read_text())
    if receipt['sha256'] != hashlib.sha256(raw).hexdigest() or receipt['bytes'] != len(raw):
        raise ValueError('archive_download_receipt_mismatch')
    payload = json.loads(expanded)
    if stamp(payload['generated_at_utc']) > stamp(receipt['fetched_at_utc']):
        raise ValueError('archive_generation_after_fetch')
    return payload, dict(archive_path=str(path), archive_sha256=receipt['sha256'],
        payload_sha256=hashlib.sha256(expanded).hexdigest(), source_archive_path=receipt['path'],
        retrieved_at_utc=receipt['fetched_at_utc'])


def assemble(archive_dir, sampling_plan_path, labels_path, plan_path, policy_path, output, as_of=None):
    started = time.monotonic()
    plan, policy = json.loads(plan_path.read_text()), json.loads(policy_path.read_text())
    policy_check(policy)
    sampling = json.loads(sampling_plan_path.read_text())
    paths = [archive_dir/Path(row['path']).name for row in sampling['selected']]
    if len(paths) != len(set(paths)) or len(paths) > policy['max_files']:
        raise ValueError('duplicate_archive_or_file_count_limit')
    if sum(p.stat().st_size for p in paths) > policy['max_total_compressed_bytes']:
        raise ValueError('total_archive_size_limit')
    as_of = stamp(as_of or datetime.now(timezone.utc).isoformat())
    selected, receipts, failures, rejected, candidates = {}, [], [], Counter(), 0
    for path in paths:
        if time.monotonic()-started > policy['max_wall_seconds']:
            raise ValueError('wall_limit_incomplete_run_not_published')
        try:
            snapshot, receipt = read_archive(path, policy)
            if stamp(snapshot['generated_at_utc']) > as_of: raise ValueError('snapshot_after_dataset_asof')
            rows, reasons = extract_cases(snapshot, plan, policy, receipt)
            receipts.append(dict(receipt, generated_at_utc=snapshot['generated_at_utc'], rows=len(rows), rejected=reasons))
            rejected.update(reasons); candidates += len(rows)
            for row in rows:
                previous = selected.get(row['case_id'])
                order = lambda r: (stamp(r['feature_cutoff_utc']), r['evidence']['archive_sha256'], r['event_slug'] or '')
                if previous is None or order(row) < order(previous): selected[row['case_id']] = row
        except (OSError, ValueError, KeyError, TypeError) as exc:
            failures.append(dict(path=str(path), error=type(exc).__name__+': '+str(exc)))
    # Label joining happens only after the earliest independent sample is fixed.
    labels_raw = labels_path.read_bytes()
    if len(labels_raw) > 24_000_000: raise ValueError('label_board_size_limit')
    labels, label_rejections = build_labels(json.loads(labels_raw), plan, as_of)
    cases = [join_label(row, labels, policy) for row in sorted(selected.values(), key=lambda r:(r['target_date'],r['station'],r['feature_cutoff_utc']))]
    identity = dict(policy_sha256=fingerprint(policy), coordinate_plan_sha256=hashlib.sha256(plan_path.read_bytes()).hexdigest(),
        sampling_plan_sha256=hashlib.sha256(sampling_plan_path.read_bytes()).hexdigest(),
        labels_board_sha256=hashlib.sha256(labels_raw).hexdigest(),
        code={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in ['core/causal_weather_cases_v1.py','core/active_station_scope_v1.py','work/build_causal_weather_dataset_v1.py']})
    identity['dataset_id'] = fingerprint(dict(identity, archives=[r['archive_sha256'] for r in receipts]))
    group_reasons = defaultdict(Counter)
    for row in cases:
        for name, quality in row['feature_quality'].items():
            group_reasons[name][quality.get('reason') or quality['status']] += 1
    summary = dict(schema_version='causal_weather_dataset_v1', status='COMPLETE' if not failures else 'PARTIAL_ARCHIVE_REJECTIONS',
        built_at_utc=datetime.now(timezone.utc).isoformat(), labels_as_of_utc=as_of.isoformat(), identity=identity,
        files_selected=len(paths), files_processed=len(receipts), archive_failures=failures,
        candidate_events=candidates, rows=len(cases), station_days=len({(r['station'],r['target_date']) for r in cases}),
        stations=len({r['station'] for r in cases}), target_dates=sorted({r['target_date'] for r in cases}),
        rejected_events=dict(rejected), label_rejections=label_rejections,
        label_status=dict(Counter(r['label_status'] for r in cases)),
        eligible_weather_fit_rows=sum(r['weather_fit_eligible'] for r in cases),
        split_counts=dict(Counter(r['split'] for r in cases)),
        eligible_fit_by_split=dict(Counter(r['split'] for r in cases if r['weather_fit_eligible'])),
        development_fit_available_rows=sum(r['weather_fit_eligible'] and r['split']=='development' and r['label_available_for_development_fit'] for r in cases),
        final_fit_available_rows=sum(r['weather_fit_eligible'] and r['split'] in {'development','validation'} and r['label_available_for_final_fit'] for r in cases),
        feature_count=len(FEATURE_NAMES), feature_coverage={name:sum(r['features'][name] is not None for r in cases) for name in FEATURE_NAMES},
        feature_group_quality={k:dict(v) for k,v in group_reasons.items()},
        max_observed_receipt_scope='historical_as_recorded', economic_eligible=False, decision_influence=False,
        source_ablation_ready=False, calibration_ready=False,
        wall_seconds=round(time.monotonic()-started,3),
        limitations=['sampled_archive_not_every_record','no_imputed_values','old_export_forecasts_are_not_new_direct_v2_forecasts',
                    'labels_are_official_temperature_not_token_payouts','no_fit_or_trade_execution_in_this_builder',
                    'archived_generation_times_not_independently_attested','outcome_selection_and_missing_labels_reported'])
    output.mkdir(parents=True, exist_ok=True)
    # A dataset directory is version-frozen; a rerun must reproduce its identity.
    if (output/'summary.json').exists():
        old=json.loads((output/'summary.json').read_text())
        if old['identity']['dataset_id'] != identity['dataset_id']: raise ValueError('dataset_changed_use_new_output_directory')
    temporary=output/'cases.jsonl.gz.incoming'
    with temporary.open('wb') as raw:
        with gzip.GzipFile(filename='',mode='wb',fileobj=raw,mtime=0) as handle:
            for row in cases:handle.write(json.dumps(row,sort_keys=True,allow_nan=False,separators=(',',':')).encode()+b'\n')
    temporary.replace(output/'cases.jsonl.gz')
    summary['cases_sha256']=hashlib.sha256((output/'cases.jsonl.gz').read_bytes()).hexdigest()
    dump(output/'summary.json',summary);dump(output/'archive_receipts.json',receipts)
    dump(output/'feature_groups.json',FEATURE_GROUPS)
    dump(output/'policy.json',policy);dump(output/'station_plan.json',plan);dump(output/'sampling_plan.json',sampling)
    (output/'labels_board.json').write_bytes(labels_raw)
    return summary


def main():
    p=argparse.ArgumentParser();p.add_argument('--archive-dir',required=True,type=Path);p.add_argument('--sampling-plan',required=True,type=Path)
    p.add_argument('--labels',required=True,type=Path);p.add_argument('--plan',type=Path,default=ROOT/'config/free_forecast_plan_v1.json')
    p.add_argument('--policy',type=Path,default=ROOT/'config/causal_weather_dataset_v1.json');p.add_argument('--output',required=True,type=Path);p.add_argument('--as-of')
    a=p.parse_args();r=assemble(a.archive_dir,a.sampling_plan,a.labels,a.plan,a.policy,a.output,a.as_of)
    print(json.dumps({k:v for k,v in r.items() if k not in {'identity','feature_coverage','feature_group_quality','archive_failures','target_dates'}},indent=2))


if __name__=='__main__':main()
