#!/usr/bin/env python3
"""Replay a frozen weather experiment without training or choosing a model.

Checks preserved datasets, clocks, evidence hashes and all holdout predictions.
The result is a reproducibility receipt, never trading or profitability proof.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.active_station_scope_v1 import PAUSED_STATIONS
from core.causal_weather_cases_v1 import FEATURE_NAMES, fingerprint, stamp
from work.evaluate_causal_intraday_baseline_v1 import eligible, metrics, predict, weights


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text())


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def dataset(path):
    summary = read(path/'summary.json')
    check(summary['status'] == 'COMPLETE' and not summary['archive_failures'], 'incomplete_dataset')
    check(sha(path/'cases.jsonl.gz') == summary['cases_sha256'], 'dataset_content_mismatch')
    with gzip.open(path/'cases.jsonl.gz', 'rt') as handle:
        rows = [json.loads(line) for line in handle]
    indexed = {r['case_id']: r for r in rows}
    check(len(indexed) == len(rows) == summary['rows'], 'duplicate_case_or_wrong_count')
    return summary, rows, indexed


def verify(root):
    import numpy as np
    original, original_rows, old = dataset(root/'final_build')
    reference, rows, new = dataset(root/'final_with_reference')
    replay, _, _ = dataset(root/'replay_frozen_dataset')
    repaired, repaired_rows, fixed = dataset(root/'hko_adapter_repaired')
    check(reference['cases_sha256'] == replay['cases_sha256'], 'frozen_full_archive_replay_mismatch')
    check(reference['identity'] == replay['identity'], 'frozen_replay_identity_mismatch')
    check(set(old) == set(new) == set(fixed), 'case_selection_changed')
    for key in old:
        for field in ['features', 'outcome', 'feature_cutoff_utc', 'label_status', 'weather_fit_eligible', 'split']:
            check(old[key].get(field) == new[key].get(field), 'reference_changed_'+field)
        for field in ['features', 'feature_cutoff_utc', 'split', 'feature_quality', 'evidence']:
            check(new[key][field] == fixed[key][field], 'hko_fix_changed_'+field)
        if new[key]['station'] != 'HKO':
            check(new[key] == fixed[key], 'hko_fix_changed_other_station')

    receipt_by_sha = {}
    for receipt in read(root/'final_with_reference/archive_receipts.json'):
        check(sha(ROOT/receipt['archive_path']) == receipt['archive_sha256'], 'source_archive_hash_mismatch')
        receipt_by_sha[receipt['archive_sha256']] = receipt
    for row in repaired_rows:
        check(set(row['features']) == set(FEATURE_NAMES), 'feature_whitelist_mismatch')
        check(fingerprint(row['features']) == row['feature_sha256'], 'feature_hash_mismatch')
        check(row['station'] not in PAUSED_STATIONS, 'paused_station_present')
        check(row['economic_eligible'] is False and row['decision_influence'] is False, 'research_scope_changed')
        cutoff = stamp(row['feature_cutoff_utc'])
        receipt = receipt_by_sha[row['evidence']['archive_sha256']]
        check(stamp(receipt['generated_at_utc']) == cutoff <= stamp(receipt['retrieved_at_utc']), 'archive_clock_mismatch')
        for quality in row['feature_quality'].values():
            if quality['status'] != 'AVAILABLE_AS_RECORDED':
                continue
            received = stamp(quality['available_at_utc'])
            check(received <= cutoff, 'source_received_after_cutoff')
            for field in ['observed_at_utc', 'cycle_utc']:
                if field in quality:
                    check(stamp(quality[field]) <= received, 'source_clock_after_receipt')
        if row['weather_fit_eligible']:
            check(stamp(row['outcome']['known_by_utc']) > cutoff, 'label_known_before_feature_cutoff')
            check(row['label_status'] == 'WEATHER_LABEL_AVAILABLE', 'ineligible_label_used')

    experiment = root/'intraday_experiment_v1'
    model, report = read(experiment/'model.json'), read(experiment/'report.json')
    saved = read(experiment/'saved_reference_comparison.json')
    policy = read(root/'final_build/policy.json')
    protocol = read(experiment/'experiment.json')
    frozen_code = root/'frozen_code_before_hko_adapter_fix'
    check(report['code_sha256'] == sha(frozen_code/'work/evaluate_causal_intraday_baseline_v1.py'), 'trainer_code_mismatch')
    check(model['experiment_sha256'] == sha(frozen_code/'config/causal_intraday_experiment_v1.json'), 'protocol_hash_mismatch')
    check(protocol == read(frozen_code/'config/causal_intraday_experiment_v1.json'), 'protocol_changed')
    check(model['dataset_id'] == report['dataset_id'] == original['identity']['dataset_id'], 'model_dataset_identity_mismatch')
    check(saved['original_model_sha256'] == sha(experiment/'model.json'), 'model_modified_after_comparison')
    check(saved['original_experiment_sha256'] == sha(experiment/'report.json'), 'report_modified_after_comparison')
    for item in [model, report]:
        check(all(item[k] is False for k in ['economic_eligible', 'promotion_allowed', 'decision_influence']), 'promotion_scope_changed')
    first_cutoff, final_cutoff = stamp(policy['development_fit_cutoff_utc']), stamp(policy['final_fit_cutoff_utc'])
    training = eligible(original_rows, {'development'}, first_cutoff, True)
    validation = eligible(original_rows, {'validation'}, first_cutoff, False)
    final_training = eligible(original_rows, {'development', 'validation'}, final_cutoff, True)
    holdout = eligible(original_rows, {'holdout'}, final_cutoff, False)
    for count, field in [(len(training), 'training_rows'), (len(validation), 'validation_rows'),
                         (len(final_training), 'final_training_rows'), (len(holdout), 'holdout_rows')]:
        check(count == report[field], 'split_count_mismatch_'+field)
    check(not {(r['station'], r['target_date']) for r in final_training} &
              {(r['station'], r['target_date']) for r in holdout}, 'train_holdout_station_day_overlap')
    predictions = predict(holdout, model)
    recorded = [json.loads(line) for line in (experiment/'holdout_predictions.jsonl').read_text().splitlines()]
    check(len(recorded) == len(holdout), 'prediction_count_mismatch')
    for row, value, record in zip(holdout, predictions, recorded):
        check(row['case_id'] == record['case_id'], 'holdout_order_mismatch')
        check(abs(float(value)-record['prediction_c']) < 1e-10, 'prediction_replay_mismatch')
        check(record['final_tmax_c'] == row['outcome']['final_tmax_c'], 'prediction_label_mismatch')
    held = metrics(holdout, predictions)
    for field in ['mae_c', 'rmse_c', 'bias_c', 'baseline_mae_c']:
        check(abs(held[field]-report['holdout'][field]) < 1e-10, 'metric_replay_mismatch_'+field)
    w = weights(holdout)
    saved_means = np.array([new[r['case_id']]['reference_predictions']['saved_calibrated_mean_c'] for r in holdout])
    truth = np.array([r['outcome']['final_tmax_c'] for r in holdout])
    saved_mae = float(np.average(abs(saved_means-truth), weights=w))
    check(abs(saved_mae-saved['paired']['saved_calibrated_mean_mae_c']) < 1e-10, 'saved_reference_metric_mismatch')
    below = [(r, float(value)) for r, value in zip(holdout, predictions)
             if r['features']['wu_high_water_c'] is not None and value < r['features']['wu_high_water_c']-1e-6]
    changed_labels = [key for key in fixed if fixed[key].get('outcome') != new[key].get('outcome')]
    return dict(schema_version='causal_intraday_reproducibility_receipt_v1', verified_at_utc=datetime.now(timezone.utc).isoformat(),
        status='PASS', original_model_sha256=sha(experiment/'model.json'), source_archives_verified=len(receipt_by_sha),
        frozen_dataset_replay_sha256=replay['cases_sha256'], corrected_dataset_sha256=repaired['cases_sha256'],
        all_case_features_clocks_and_research_flags_checked=len(repaired_rows),
        hko_changed_label_cases=len(changed_labels), hko_changed_station_days=len({fixed[k]['target_date'] for k in changed_labels}),
        hko_fix_refitted_or_rescored_model=False,
        replayed_predictions=len(holdout), holdout_stations=sorted({r['station'] for r in holdout}),
        holdout_station_days=held['station_days'], holdout_dates=sorted({r['target_date'] for r in holdout}),
        candidate_mae_c=held['mae_c'], saved_mean_mae_c=saved_mae, raw_mean_mae_c=held['baseline_mae_c'],
        candidate_mean_below_observed_high_water_cases=len(below),
        maximum_candidate_mean_below_high_water_c=max((r['features']['wu_high_water_c']-v for r,v in below), default=0),
        label_rejections_after_hko_schema_fix=repaired['label_rejections'],
        economic_eligible=False, promotion_allowed=False,
        limitations=['reproducibility_is_not_external_timestamp_attestation', 'only_five_holdout_dates',
                     'candidate_is_an_unconstrained_weather_mean_not_a_validated_probability_surface',
                     'no_executed_trades_or_pnl_evaluated', 'legacy_forecast_product_cohort_only'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence-root', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    result = verify(args.evidence_root)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True)+'\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))
