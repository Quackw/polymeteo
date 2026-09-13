"""Fit bounded interval-probability adjustments without future labels.

This module never updates a producer, original probability or trading ledger.
Training loss is explicitly not a validation or promotion result.
"""
from collections import defaultdict
from copy import deepcopy
from datetime import timedelta
import math
from zoneinfo import ZoneInfo

from core.active_station_scope_v1 import PAUSED_STATIONS
from core.free_market_model_v2 import fingerprint, interval_probability, number, utc
from core.free_metar_intraday_v1 import components, policy_check as model_policy_check
from core.free_metar_outcome_score_v1 import case_losses, validate_prediction
from core.native_outcome_score_v1 import require


def policy_check(p):
    require(p['schema_version'] == 'free_metar_calibration_policy_v1', 'calibration_policy_schema')
    require(p['shadow_only'] is True and all(p[k] is False for k in
        ('decision_influence', 'live_trading_allowed', 'paid_api_allowed')), 'calibration_not_shadow')
    require(p['base_variant'] == 'decayed_current_bias' and p['phase_hours'] == 6, 'calibration_recipe')
    require(p['primary_families'] == ['noaa_wrh_primary', 'wu_history_primary'], 'calibration_sources')
    require(p['mean_bias_grid_c'] == [-1., -.5, 0., .5, 1.] and
        p['sigma_scale_grid'] == [.5, .75, 1., 1.5, 2.], 'calibration_grid')
    require(p['fit_metric'] == 'multiclass_brier', 'calibration_objective')
    require((p['training_window_days'], p['local_date_embargo_days'], p['min_station_days'],
        p['min_distinct_dates'], p['min_stations']) == (90, 2, 50, 14, 3), 'calibration_support_recipe')
    require(0 < p['max_source_bytes'] <= 67108864 and 0 < p['max_cases'] <= 10000
        and 0 < p['max_wall_seconds'] <= 120, 'calibration_bounds')


def group_key(prediction):
    local = utc(prediction['decision_at_utc']).astimezone(ZoneInfo(prediction['timezone']))
    require(local.date().isoformat() == prediction['local_date'], 'calibration_local_date')
    return prediction['source_role']['primary_source_family'] + '/' + str(local.hour // 6)


def probabilities(intervals, original_components, bias_c=0., sigma_scale=1.):
    ordered = sorted(intervals, key=lambda i: -math.inf if i['low'] is None else number(i['low']))
    require(len(ordered) >= 2 and ordered[0]['low'] is None and ordered[-1]['high'] is None,
        'calibration_incomplete_partition')
    for i, interval in enumerate(ordered):
        low, high = interval['low'], interval['high']
        require(low is None or high is None or number(low) < number(high), 'calibration_empty_interval')
        if i:
            previous = ordered[i-1]['high']
            require(previous is not None and low is not None and abs(number(previous)-number(low)) < 1e-8,
                'calibration_interval_gap_or_overlap')
    adjusted = [dict(c, mean_c=number(c['mean_c']) + number(bias_c),
        sigma_c=number(c['sigma_c']) * number(sigma_scale)) for c in original_components]
    require(adjusted and all(c['sigma_c'] > 0 and 0 < number(c['weight']) <= 1 for c in adjusted),
        'calibration_invalid_components')
    require(abs(sum(c['weight'] for c in adjusted) - 1) < 1e-12, 'calibration_component_mass')
    values = [interval_probability(interval, adjusted) for interval in intervals]
    require(abs(sum(values) - 1) < 1e-10, 'calibration_incomplete_partition')
    return values


def inspect_prediction(row, p, model_policy):
    """Check predictor geometry even when no outcome is available yet."""
    r = validate_prediction(row['prediction'])
    require(row['identity'] == p['source_collection_identity'] and
        row['model_identity'] == r['model_identity'] == p['source_model_identity'], 'calibration_model_identity')
    require(row['evaluation_mode'] == 'prospective_hourly_shadow', 'calibration_nonprospective_input')
    require((row['station'], row['local_date'], row['cutoff_utc']) ==
        (r['station'], r['local_date'], r['decision_at_utc']), 'calibration_index_binding')
    require(r['station'] not in PAUSED_STATIONS and r['station'] != 'HKO', 'calibration_station_scope')
    require(r['source_role']['primary_source_family'] in p['primary_families'], 'calibration_primary_scope')
    local = utc(r['decision_at_utc']).astimezone(ZoneInfo(r['timezone']))
    require((local.date().isoformat(), local.hour) == (row['local_date'], row['local_hour']), 'calibration_hour_index')
    model_policy_check(model_policy)
    variant = p['base_variant']
    if variant not in r['distributions']:
        return None
    rebuilt = components(r['forecast_inputs'], r['observation'], model_policy, r['decision_at_utc'], variant)
    require(rebuilt == r['distributions'][variant]['components'], 'calibration_saved_components_changed')
    contracts = sorted(r['contracts'], key=lambda c: -math.inf if c['interval_c']['low'] is None else number(c['interval_c']['low']))
    intervals = [c['interval_c'] for c in contracts]
    original = probabilities(intervals, rebuilt)
    require(all(abs(a - number(c['probabilities'][variant])) <= 1e-12 for a, c in zip(original, contracts)),
        'calibration_saved_probabilities_changed')
    return dict(components=rebuilt, intervals=intervals, contracts=contracts, probabilities=original,
        group=group_key(r))


def prepare_example(row, final, fit_at, p, model_policy, score_policy):
    """Caller supplies a freshly replayed source journal and raw verified final."""
    inspected = inspect_prediction(row, p, model_policy)
    r = row['prediction']; local = utc(r['decision_at_utc']).astimezone(ZoneInfo(r['timezone']))
    if utc(r['decision_at_utc']) > utc(fit_at):
        return None, 'forecast_after_fit'
    # Exclusion is before any use of an outcome in candidate selection.
    last_date = utc(fit_at).date() - timedelta(days=p['local_date_embargo_days'])
    first_date = last_date - timedelta(days=p['training_window_days'] - 1)
    if local.date() > last_date:
        return None, 'local_date_embargo'
    if local.date() < first_date:
        return None, 'outside_training_window'
    if final is None:
        return None, 'confirmed_outcome_missing'
    if utc(final['label_known_by_utc']) > utc(fit_at):
        return None, 'outcome_received_after_fit'
    metric = case_losses(row, final, fit_at, score_policy)
    variant = p['base_variant']
    if inspected is None or variant not in metric['losses']:
        return None, 'base_variant_unavailable'
    rebuilt, contracts = inspected['components'], inspected['contracts']
    intervals, original = inspected['intervals'], inspected['probabilities']
    winner = next(i for i, c in enumerate(contracts) if c['token_id'] == final['winning_yes_token'])
    value = dict(case_id=row['id'], prediction_id=r['id'], station=r['station'], local_date=r['local_date'],
        timezone=r['timezone'], primary_family=r['source_role']['primary_source_family'],
        source_collection_identity=row['identity'], source_model_identity=r['model_identity'],
        local_hour=local.hour, event_slug=r['event_slug'], group=group_key(r), decision_at_utc=r['decision_at_utc'],
        label_known_by_utc=final['label_known_by_utc'], outcome_signature=final['outcome_signature'],
        raw_gamma_sha256=final['raw_gamma_sha256'], components=rebuilt, intervals=intervals, winner=winner,
        original_probabilities=original, original_multiclass_brier=metric['losses'][variant]['multiclass_brier'])
    value['example_sha256'] = fingerprint(value)
    return value, None


def score(values, winner):
    require(isinstance(winner, int) and not isinstance(winner, bool) and 0 <= winner < len(values),
        'calibration_winner_index')
    return dict(multiclass_brier=sum((v - int(i == winner)) ** 2 for i, v in enumerate(values)),
        log_loss=-math.log(max(1e-12, values[winner])))


def summary(rows, bias, scale, guard=lambda: None):
    days = defaultdict(list)
    for r in rows:
        guard()
        days[r['station'], r['local_date']].append(score(probabilities(r['intervals'], r['components'], bias, scale), r['winner']))
    return {name: sum(sum(v[name] for v in values) / len(values) for values in days.values()) / len(days)
        if days else None for name in ('multiclass_brier', 'log_loss')}


def fit(examples, fit_at, p, guard=lambda: None):
    policy_check(p)
    seen = set(); phases = set(); station_events = {}; station_families = {}; groups = defaultdict(list)
    cutoff_date = utc(fit_at).date() - timedelta(days=p['local_date_embargo_days'])
    for r in examples:
        guard()
        require(r['example_sha256'] == fingerprint({k: v for k, v in r.items() if k != 'example_sha256'}),
            'calibration_example_changed')
        require(r['case_id'] not in seen, 'calibration_duplicate_case'); seen.add(r['case_id'])
        require(len(seen) <= p['max_cases'], 'calibration_case_cap')
        require(r['source_collection_identity'] == p['source_collection_identity'] and
            r['source_model_identity'] == p['source_model_identity'], 'calibration_training_model_identity')
        local = utc(r['decision_at_utc']).astimezone(ZoneInfo(r['timezone']))
        require((local.date().isoformat(), local.hour) == (r['local_date'], r['local_hour']), 'calibration_training_local_clock')
        require(r['primary_family'] in p['primary_families'] and
            r['group'] == r['primary_family'] + '/' + str(local.hour // p['phase_hours']), 'calibration_training_group')
        key = r['station'], r['local_date']
        phase = key + (r['local_hour'],)
        require(phase not in phases, 'calibration_duplicate_station_hour'); phases.add(phase)
        require(station_events.setdefault(key, r['event_slug']) == r['event_slug'], 'calibration_multiple_station_day_events')
        require(station_families.setdefault(key, r['primary_family']) == r['primary_family'], 'calibration_primary_changed_within_day')
        require(utc(r['decision_at_utc']) < utc(r['label_known_by_utc']) <= utc(fit_at), 'calibration_training_clock')
        require((cutoff_date - timedelta(days=p['training_window_days']-1)).isoformat() <= r['local_date'] <= cutoff_date.isoformat(),
            'calibration_training_date')
        require(r['station'] not in PAUSED_STATIONS and r['station'] != 'HKO', 'calibration_training_scope')
        require(r['group'] in {f + '/' + str(h) for f in p['primary_families'] for h in range(4)}, 'calibration_group')
        groups[r['group']].append(r)
    require(len(seen) <= p['max_cases'], 'calibration_case_cap')
    results = []
    for family in p['primary_families']:
        for phase in range(4):
            key = family + '/' + str(phase); rows = sorted(groups[key], key=lambda r: r['case_id'])
            counts = dict(cases=len(rows), station_days=len({(r['station'], r['local_date']) for r in rows}),
                dates=len({r['local_date'] for r in rows}), stations=len({r['station'] for r in rows}))
            missing = [name for name, threshold in [('station_days', p['min_station_days']),
                ('dates', p['min_distinct_dates']), ('stations', p['min_stations'])] if counts[name] < threshold]
            result = dict(group=key, support=counts, support_shortfalls=missing,
                status='INSUFFICIENT_TRAINING_SUPPORT', mean_bias_c=0., sigma_scale=1.,
                selected_training_metrics=None, identity_training_metrics=None, grid_training_metrics=[])
            if not missing:
                grid = [dict(mean_bias_c=bias, sigma_scale=scale, **summary(rows, bias, scale, guard))
                    for bias in p['mean_bias_grid_c'] for scale in p['sigma_scale_grid']]
                # Keep a deterministic preference for the identity when losses tie.
                selected = min(grid, key=lambda g: (g['multiclass_brier'], abs(g['mean_bias_c'])+abs(math.log(g['sigma_scale'])),
                    g['mean_bias_c'], g['sigma_scale']))
                baseline = next(g for g in grid if g['mean_bias_c'] == 0 and g['sigma_scale'] == 1)
                result.update(status='TRAINING_FIT_UNVALIDATED', mean_bias_c=selected['mean_bias_c'],
                    sigma_scale=selected['sigma_scale'], selected_training_metrics=selected,
                    identity_training_metrics=baseline, grid_training_metrics=grid)
            results.append(result)
    references = sorted([dict(case_id=r['case_id'], prediction_id=r['prediction_id'], example_sha256=r['example_sha256'], outcome_signature=r['outcome_signature'])
        for r in examples], key=lambda r: r['case_id'])
    return dict(schema_version='free_metar_calibration_fit_v1', fit_as_of_utc=fit_at,
        status='TRAINING_FIT_UNVALIDATED' if any(g['status'] == 'TRAINING_FIT_UNVALIDATED' for g in results)
        else 'INSUFFICIENT_TRAINING_SUPPORT', policy_sha256=fingerprint(p), source_model_identity=p['source_model_identity'],
        base_variant=p['base_variant'], groups=results, training_references=references,
        training_reference_sha256=fingerprint(references), training_cases=len(examples),
        max_training_label_known_by_utc=max((r['label_known_by_utc'] for r in examples), key=utc, default=None),
        weighting='equal_station_days_after_equal_available_hours', outcome_target='original_complete_market_intervals',
        validation_results=None, promotion_allowed=False, decision_influence=False, actual_orders_sent=False,
        economic_eligible=False, profit_verified=False)


def apply(prediction, artifact, available_at):
    """Produce a new shadow distribution only after the fitted artifact exists."""
    require(artifact['artifact_sha256'] == fingerprint({k: v for k, v in artifact.items() if k != 'artifact_sha256'}),
        'calibration_artifact_changed')
    f = artifact['fit']; r = validate_prediction(prediction)
    p = artifact['policy']; policy_check(p)
    require(f['policy_sha256'] == fingerprint(p) and f['source_model_identity'] == p['source_model_identity']
        and f['base_variant'] == p['base_variant'], 'calibration_apply_recipe')
    require(all(f[k] is False for k in ('promotion_allowed', 'decision_influence', 'actual_orders_sent',
        'economic_eligible', 'profit_verified')), 'calibration_apply_not_shadow')
    require(utc(f['fit_as_of_utc']) <= utc(artifact['created_at_utc']) <= utc(available_at) <= utc(r['decision_at_utc']),
        'calibration_artifact_unavailable_at_decision')
    require(r['model_identity'] == f['source_model_identity'], 'calibration_apply_model_identity')
    require(r['station'] not in PAUSED_STATIONS and r['station'] != 'HKO', 'calibration_apply_station_scope')
    selected = next((g for g in f['groups'] if g['group'] == group_key(r)), None)
    require(selected is not None and selected['status'] == 'TRAINING_FIT_UNVALIDATED', 'calibration_no_trained_group')
    require(selected['mean_bias_c'] in p['mean_bias_grid_c'] and selected['sigma_scale'] in p['sigma_scale_grid'],
        'calibration_apply_parameter_bounds')
    require(not any(t['prediction_id'] == r['id']
        for t in f['training_references']), 'calibration_training_case_reuse')
    variant = f['base_variant']; original = r['distributions'][variant]['components']
    intervals = [c['interval_c'] for c in r['contracts']]
    original_values = probabilities(intervals, original)
    require(all(abs(v-number(c['probabilities'][variant])) <= 1e-12 for v, c in zip(original_values, r['contracts'])),
        'calibration_apply_original_distribution')
    values = probabilities(intervals, original, selected['mean_bias_c'], selected['sigma_scale'])
    return dict(schema_version='free_metar_calibrated_shadow_prediction_v1', original_prediction_id=r['id'],
        artifact_sha256=artifact['artifact_sha256'], artifact_available_at_utc=available_at,
        station=r['station'], local_date=r['local_date'], event_slug=r['event_slug'], decision_at_utc=r['decision_at_utc'],
        group=selected['group'], mean_bias_c=selected['mean_bias_c'], sigma_scale=selected['sigma_scale'],
        contracts=[dict(token_id=c['token_id'], condition_id=c['condition_id'], interval_c=deepcopy(c['interval_c']),
            probability=v) for c, v in zip(r['contracts'], values)],
        shadow_only=True, promotion_allowed=False, economic_eligible=False, decision_influence=False,
        actual_orders_sent=False, paid_api_used=False, outcome=None)
