#!/usr/bin/env python3
"""Offline calibration from immutable hourly predictions and raw final receipts."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.free_market_model_v2 import fingerprint, utc
from core.free_metar_calibration_v1 import fit, inspect_prediction, policy_check, prepare_example
from work.replay_free_metar_outcome_score_v1 import replay as replay_source
from work.run_free_metar_outcome_score_v1 import CODE as SCORE_CODE, signature
from work.run_native_outcome_score_v1 import bounded, encoded, expand, load_finals, require, sha

CODE = tuple(sorted(set(SCORE_CODE) | {
    'core/causal_weather_cases_v1.py', 'core/free_forecast_pair_v1.py', 'core/free_metar_intraday_v1.py',
    'core/free_metar_observations_v1.py', 'core/native_intraday_inputs_v1.py',
    'core/free_paper_strategies_v2.py', 'core/weather_primary_rule_v3.py',
    'core/free_metar_calibration_v1.py', 'work/replay_free_metar_outcome_score_v1.py',
    'work/fit_free_metar_calibration_v1.py'}))


def build(database, latest, policy_path, fit_at, created_at):
    started = time.monotonic()
    policy_raw = bounded(policy_path, 100000); p = json.loads(policy_raw); policy_check(p)
    def guard():
        require(time.monotonic() - started <= p['max_wall_seconds'], 'calibration_wall_budget')
    for suffix in ('-wal', '-shm', '-journal'):
        require(not Path(str(database) + suffix).exists(), 'calibration_requires_quiescent_snapshot')
    before = sha(bounded(database, p['max_source_bytes']))
    report_raw = bounded(latest, 8000000); source_report = json.loads(report_raw)
    require(source_report['identity'] == p['source_score_identity'] and source_report['status'] == 'OK',
        'calibration_source_report_identity')
    require(utc(fit_at) <= utc(source_report['generated_at_utc']) <= utc(created_at), 'calibration_snapshot_clock')
    require(source_report['evaluation_mode'] == 'prospective_hourly_score_collection', 'calibration_source_mode')
    with sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True) as db:
        require(db.execute('SELECT COUNT(*) FROM cases').fetchone()[0] <= p['max_cases'], 'calibration_case_cap')
    verification = replay_source(database, latest); guard()
    examples = []; exclusions = Counter(); rejected = []; source_refs = []; input_groups = Counter()
    with sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON'); db.execute('BEGIN')
        meta = dict(db.execute('SELECT key,value FROM meta')); sp = json.loads(meta['policy'])
        require(meta['identity'] == p['source_score_identity'], 'calibration_source_database_identity')
        require(fingerprint(dict(code=json.loads(meta['code']), policy_sha256=meta['policy_sha256'],
            mode=meta['evaluation_mode'])) == meta['identity'], 'calibration_source_recipe_identity')
        require(sp['source_collection_identity'] == p['source_collection_identity'] and
            sp['source_model_identity'] == p['source_model_identity'], 'calibration_source_policy_identity')
        finals = load_finals(db, sp, source_report['generated_at_utc']); model_policies = {}
        conflicts = {r[0] for r in db.execute('SELECT id FROM case_conflicts')}
        quarantines = {r[0] for r in db.execute('SELECT slug FROM quarantines')}
        for key, slug, day, cutoff, index, blob, sig in db.execute(
                'SELECT id,slug,day,decision,input_ids,body,source_signature FROM cases ORDER BY id'):
            guard()
            require(signature(key, day, cutoff, index, blob) == sig, 'calibration_source_case_signature')
            source_refs.append(dict(id=key, source_signature=sig))
            if key in conflicts:
                exclusions['source_case_conflict'] += 1; continue
            if slug in quarantines:
                exclusions['outcome_quarantined'] += 1; continue
            row = json.loads(expand(blob, sp['max_case_bytes']))
            idx = json.loads(index)
            require((row['id'], row['station'], row['local_date'], row['local_hour'], row['cutoff_utc']) ==
                (key, idx['station'], day, idx['hour'], cutoff), 'calibration_source_row_index')
            require(row['prediction']['event_slug'] == slug and idx['cutoff'] == cutoff and idx['day'] == day,
                'calibration_source_event_index')
            digest = row['input_ids']['model_policy']
            if digest not in model_policies:
                value = db.execute('SELECT body FROM inputs WHERE sha=?', (digest,)).fetchone()
                require(value is not None, 'calibration_model_policy_missing')
                raw = expand(value[0], 1000000); require(sha(raw) == digest, 'calibration_model_policy_hash')
                model_policies[digest] = json.loads(raw)
            try:
                inspected = inspect_prediction(row, p, model_policies[digest])
                input_groups[inspected['group'] if inspected else 'base_variant_unavailable'] += 1
                example, reason = prepare_example(row, finals.get(slug), fit_at, p, model_policies[digest], sp)
            except (ValueError, KeyError, TypeError, StopIteration) as exc:
                # Invalid model rows remain explicit in the audit and never enter fitting.
                rejected.append(dict(case_id=key, reason=str(exc))); exclusions['invalid_model_or_outcome'] += 1
                continue
            if example is None:
                exclusions[reason] += 1
            else:
                examples.append(example)
    result = fit(examples, fit_at, p, guard); guard()
    code = {name: sha((ROOT / name).read_bytes()) for name in CODE}
    require(sha(bounded(database, p['max_source_bytes'])) == before and latest.read_bytes() == report_raw,
        'calibration_source_changed_during_read')
    artifact = dict(schema_version='free_metar_calibration_artifact_v1', created_at_utc=created_at,
        mode='offline_training_candidate', policy=p, policy_file_sha256=sha(policy_raw),
        code_identity=code, recipe_identity=fingerprint(dict(code=code, policy_sha256=sha(policy_raw))),
        inputs=dict(source_database_sha256=before, source_report_sha256=sha(report_raw),
            source_report_at_utc=source_report['generated_at_utc'], source_identity=meta['identity'],
            source_reference_sha256=fingerprint(source_refs)), source_verification=verification,
        data_audit=dict(source_cases=len(source_refs), training_cases=len(examples), exclusions=dict(exclusions),
            rejected_cases=rejected, accepted_final_events=len(finals), predictor_input_groups=dict(input_groups)),
        fit=result, network_requests=0, source_journal_changed=False, weights_deployed=False,
        runtime_changed=False, profit_verified=False)
    artifact['artifact_sha256'] = fingerprint(artifact)
    return artifact, examples


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--database', required=True, type=Path)
    parser.add_argument('--latest', required=True, type=Path)
    parser.add_argument('--policy', type=Path, default=ROOT / 'config/free_metar_calibration_v1.json')
    parser.add_argument('--fit-at')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--output', type=Path)
    group.add_argument('--replay-artifact', type=Path)
    args = parser.parse_args()
    if args.replay_artifact:
        saved = json.loads(args.replay_artifact.read_bytes())
        result, _ = build(args.database, args.latest, args.policy, saved['fit']['fit_as_of_utc'], saved['created_at_utc'])
        require(encoded(result) == encoded(saved), 'calibration_artifact_replay_mismatch')
        print(json.dumps(dict(status='CALIBRATION_ARTIFACT_REPRODUCED', artifact_sha256=result['artifact_sha256'],
            training_cases=result['fit']['training_cases'], network_requests=0, profit_verified=False), indent=2))
        return
    require(not args.output.exists(), 'calibration_output_already_exists')
    fit_at = args.fit_at or json.loads(args.latest.read_bytes())['generated_at_utc']
    created = datetime.now(timezone.utc).isoformat()
    result, examples = build(args.database, args.latest, args.policy, fit_at, created)
    # Actual publication is after fitting; never backdate availability to fit start.
    result['created_at_utc'] = datetime.now(timezone.utc).isoformat()
    result['artifact_sha256'] = fingerprint({k: v for k, v in result.items() if k != 'artifact_sha256'})
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / 'artifact.json').write_bytes(encoded(result) + b'\n')
    (args.output / 'training_examples.jsonl').write_bytes(b''.join(encoded(r) + b'\n' for r in examples))
    print(json.dumps(dict(status=result['fit']['status'], artifact_sha256=result['artifact_sha256'],
        data_audit=result['data_audit'], fitted_groups=sum(g['status'] == 'TRAINING_FIT_UNVALIDATED' for g in result['fit']['groups']),
        weights_deployed=False, profit_verified=False), indent=2))


if __name__ == '__main__':
    main()
