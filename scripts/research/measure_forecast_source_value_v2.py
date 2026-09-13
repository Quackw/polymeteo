#!/usr/bin/env python3
"""Causal paired forecast comparisons on frozen station-day truth.

No fitted weights, live state, or claimed trading PnL. Errors are raw Celsius.
Reports date-cluster bootstrap uncertainty; repeated cities on a date are not
treated as independent dates. Optional means are diagnostic candidates only.
"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, time, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import statistics
from zoneinfo import ZoneInfo

PAUSED = {'ZSJN', 'ZHCC'}


def utc(value):
    try:
        d = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (ValueError, TypeError):
        return None


def number(value):
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None


def load_truth(root):
    truth = {}; sources = []; quarantined=set()
    for path in sorted((root / 'config/station_model_calibration_v2').glob('*.csv')):
        raw = path.read_bytes()
        sources.append({'path': str(path.relative_to(root)), 'sha256': hashlib.sha256(raw).hexdigest()})
        for row in csv.DictReader(raw.decode().splitlines()):
            station = row['icao']; actual = number(row['actual_official_tmax_c'])
            if station in PAUSED or actual is None:
                continue
            if not row.get('official_source_payload_sha256') or not row.get('official_observation_ids'):
                continue
            key = station, row['local_date']
            if key in truth and truth[key]['actual'] != actual:
                raise ValueError('conflicting truth')
            truth[key] = dict(actual=actual, timezone=row['station_timezone'], family=row['official_source_family'],
                              available=row.get('official_available_at_utc'))
    zones={station:row['timezone'] for (station,_),row in truth.items()}
    path=root/'outputs/official_weather_closeouts/latest.json'
    if path.exists():
        raw=path.read_bytes();sources.append({'path':str(path.relative_to(root)),'sha256':hashlib.sha256(raw).hexdigest()})
        for row in json.loads(raw).get('passports',{}).values():
            station=row.get('station');day=row.get('market_date','');key=station,day
            actual=number(row.get('official_daily_max_c'))
            if station in PAUSED or station not in zones or actual is None or day>='2026-09-07':continue
            if row.get('status')!='PROVEN' or row.get('settlement_source_identity_status')!='PROVEN':continue
            if not all(row.get(k) is True for k in ['source_finalized','station_aligned','date_aligned']):continue
            if not row.get('source_payload_sha256'):continue
            if key in truth and abs(truth[key]['actual']-actual)>0.051:
                quarantined.add(key);continue
            if key in truth:continue
            truth[key]=dict(actual=actual,timezone=zones[station],family=row.get('official_source_family') or row.get('source_kind'),
                            available=row.get('collected_at_utc'))
    for key in quarantined:truth.pop(key,None)
    sources.append({'conflicting_truth_station_days_quarantined':len(quarantined), 'keys':[list(k) for k in sorted(quarantined)]})
    return truth, sources


def normalized(row):
    if 'model_id' in row:
        return dict(station=row.get('station'), day=row.get('local_date'), model=row.get('model_id'),
            value=number(row.get('ensemble_mean_tmax_c')), available=utc(row.get('source_first_seen_at_utc')),
            cycle=utc(row.get('source_forecast_cycle_utc')), full=row.get('local_day_complete') is True)
    model = row.get('model'); full = row.get('full_day_coverage') is True or row.get('coverage_status') == 'full_day'
    if model in {'hrrr', 'nbm'}:
        full = row.get('coverage_start_local') == '00:00' and row.get('coverage_end_local') in {'23:00', '23:59'}
    return dict(station=row.get('icao', row.get('station')), day=row.get('local_date'), model=model,
        value=number(row.get('tmax_c')), available=utc(row.get('generated_at_utc')),
        cycle=utc(row.get('cycle_utc')), full=full)


def select_forecasts(root, truth, *, allow_missing_cycle=False):
    paths = [root / 'outputs/models/ifs_tmax_shadow_history.jsonl', root / 'outputs/models/aifs_tmax_shadow_history.jsonl',
             root / 'outputs/us_hrrr_shadow_history.jsonl', root / 'outputs/us_nbm_shadow_history.jsonl',
             root / 'outputs/new_tech_ensemble_shadow_v1/evidence_unified_v2.jsonl']
    selected = {}; counts = defaultdict(Counter); manifests = []
    for path in paths:
        digest = hashlib.sha256()
        with path.open('rb') as stream:
            for raw in stream:
                digest.update(raw)
                try:
                    row = normalized(json.loads(raw))
                except (ValueError, TypeError):
                    continue
                model = row['model']; counts[model]['raw_rows'] += 1
                key = row['station'], row['day']
                if row['station'] in PAUSED:
                    continue
                if key not in truth:
                    counts[model]['no_frozen_truth'] += 1; continue
                if row['value'] is None or row['available'] is None or (row['cycle'] is None and not allow_missing_cycle):
                    counts[model]['invalid_value_or_time'] += 1; continue
                if not row['full']:
                    counts[model]['partial_day_excluded'] += 1; continue
                if row['cycle'] is not None and row['cycle'] > row['available']:
                    counts[model]['future_cycle_excluded'] += 1; continue
                day_start = datetime.combine(datetime.fromisoformat(row['day']).date(), time.min, ZoneInfo(truth[key]['timezone']))
                for hour in [0, 6, 12]:
                    cutoff = (day_start + timedelta(hours=hour)).astimezone(timezone.utc)
                    age_anchor = row['cycle'] if row['cycle'] is not None else row['available']
                    if row['available'] > cutoff or cutoff - age_anchor > timedelta(hours=48):
                        continue
                    index = (*key, hour, model)
                    if index not in selected or row['available'] > selected[index]['available']:
                        selected[index] = row
        manifests.append({'path': str(path.relative_to(root)), 'sha256': digest.hexdigest()})
    return selected, counts, manifests


def stats(rows):
    if not rows:
        return {'n': 0}
    errors = [r['prediction'] - r['actual'] for r in rows]
    return {'n': len(rows), 'station_days': len({(r['station'], r['day']) for r in rows}),
            'dates': len({r['day'] for r in rows}), 'stations': len({r['station'] for r in rows}),
            'mae_c': round(statistics.mean(map(abs, errors)), 4),
            'bias_c': round(statistics.mean(errors), 4),
            'rmse_c': round(math.sqrt(statistics.mean(e*e for e in errors)), 4),
            'within_1c_rate': round(statistics.mean(abs(e) <= 1 for e in errors), 4)}


def paired(rows, baseline, candidate):
    base = [dict(r, prediction=r[baseline]) for r in rows]
    cand = [dict(r, prediction=r[candidate]) for r in rows]
    dates = defaultdict(list)
    for r in rows:
        dates[r['day']].append(abs(r[candidate]-r['actual']) - abs(r[baseline]-r['actual']))
    ci = None
    if len(dates) >= 5:
        rng = random.Random(20260907); keys = sorted(dates); draws = []
        for _ in range(2000):
            sample = [x for key in rng.choices(keys, k=len(keys)) for x in dates[key]]
            draws.append(statistics.mean(sample))
        draws.sort(); ci = [round(draws[49], 4), round(draws[1949], 4)]
    return {'baseline': stats(base), 'candidate': stats(cand),
            'delta_mae_c_candidate_minus_baseline': round(statistics.mean(x for xs in dates.values() for x in xs), 4) if rows else None,
            'date_cluster_bootstrap_95pct': ci,
            'by_station': {s: {'n': len(rs), 'delta_mae_c': round(statistics.mean(abs(r[candidate]-r['actual'])-abs(r[baseline]-r['actual']) for r in rs), 4)}
                           for s in sorted({r['station'] for r in rows}) if (rs := [r for r in rows if r['station'] == s])}}


def causal_bias_adjusted(rows):
    history = defaultdict(list); result = []
    for row in sorted(rows, key=lambda r:(r['day'], r['station'])):
        prior = [p for p in history[row['station']] if utc(p['truth_available']) is not None
                 and utc(p['truth_available']) < utc(row['cutoff_utc'])]
        if len(prior) >= 5:
            corrected = dict(row)
            for key in ['baseline', 'candidate']:
                corrected[key] += statistics.mean(p['actual']-p[key] for p in prior)
            result.append(corrected)
        history[row['station']].append(row)
    return result


def run(root, output, *, allow_missing_cycle=False):
    truth, truth_manifest = load_truth(root)
    selected, counts, histories = select_forecasts(root, truth, allow_missing_cycle=allow_missing_cycle)
    paired_sets = defaultdict(list); audit_rows = []
    models = sorted({key[3] for key in selected})
    for (station, day), target in sorted(truth.items()):
        for hour in [0, 6, 12]:
            forecasts = {model: selected.get((station, day, hour, model)) for model in models}
            if not forecasts.get('ifs') or not forecasts.get('aifs'):
                continue
            values = {model: row['value'] for model, row in forecasts.items() if row}
            baseline = (values['ifs'] + values['aifs']) / 2
            cutoff = datetime.combine(datetime.fromisoformat(day).date(), time.min, ZoneInfo(target['timezone'])) + timedelta(hours=hour)
            common = dict(station=station, day=day, local_hour=hour, actual=target['actual'], baseline=baseline,
                          cutoff_utc=cutoff.astimezone(timezone.utc).isoformat(), truth_available=target['available'])
            for model, value in values.items():
                row = dict(common, candidate=value)
                paired_sets[(hour, model+'_alone')].append(row)
                if model not in {'ifs', 'aifs'}:
                    paired_sets[(hour, model+'_equal_third')].append(dict(common, candidate=(values['ifs']+values['aifs']+value)/3))
            audit_rows.append({**common, 'forecasts': values, 'available': {m:r['available'].isoformat() for m,r in forecasts.items() if r}})
    result = {'schema_version': 'forecast_source_value_v2', 'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'truth_station_days': len(truth), 'truth_dates': [min(k[1] for k in truth), max(k[1] for k in truth)],
        'truth_families': dict(Counter(t['family'] for t in truth.values())),
        'comparisons': {str(hour)+'h:'+model: paired(rows, 'baseline', 'candidate') for (hour, model), rows in sorted(paired_sets.items())},
        'comparisons_causal_bias_adjusted': {str(hour)+'h:'+model: paired(causal_bias_adjusted(rows), 'baseline', 'candidate')
                                           for (hour, model), rows in sorted(paired_sets.items())},
        'input_counts': {k:dict(v) for k,v in counts.items()}, 'input_manifest': truth_manifest+histories,
        'allow_missing_cycle': allow_missing_cycle,
        'limits': ['raw_unfitted_tmax_errors_not_pnl', 'full_local_day_coverage_only', '48h_max_cycle_age',
                   'latest_known_delivery_before_fixed_local_cutoff', 'date_cluster_ci_not_weather_regime_proof',
                   'equal_third_is_diagnostic_not_current_production_fusion', 'frozen_truth_may_end_before_new_ensembles_start']}
    if allow_missing_cycle:
        result['limits'].append('missing_cycle_rows_use_delivery_age_only_model_run_identity_and_age_unproven')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2)+'\n')
    output.with_suffix('.rows.jsonl').write_text(''.join(json.dumps(r,sort_keys=True)+'\n' for r in audit_rows))
    return result


if __name__ == '__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--allow-missing-cycle', action='store_true')
    args=parser.parse_args();r=run(args.root,args.output,allow_missing_cycle=args.allow_missing_cycle)
    print(json.dumps({'truth_station_days':r['truth_station_days'],'comparisons':{k:{f:v[f] for f in ['delta_mae_c_candidate_minus_baseline','date_cluster_bootstrap_95pct']} for k,v in r['comparisons'].items()}}))
