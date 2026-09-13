"""Separate the sampled record, possible further heating and settlement gap.

M = max(H, R), Y = M + E. R has the old remaining-peak Gaussian error;
E is an independent signed source-gap sensitivity scenario, NOT a fitted error.
The atom at H prevents re-normalizing a daily Gaussian into an upper-tail bet.
"""
import math
from statistics import NormalDist
from zoneinfo import ZoneInfo

from core.free_market_model_v2 import fingerprint, number, utc
from core.free_metar_calibration_v1 import inspect_prediction
from core.native_outcome_score_v1 import require

NORMAL = NormalDist()


def policy_check(p):
    require(p['schema_version'] == 'free_metar_final_max_policy_v2', 'final_max_policy')
    require(p['shadow_only'] is True and all(p[k] is False for k in
        ['decision_influence', 'live_trading_allowed', 'paid_api_allowed']), 'final_max_shadow_only')
    require(p['source_gap_sigma_c'] == [.5, 1., 1.5] and p['source_gap_mean_c'] == 0., 'final_max_gap_recipe')
    require(p['quadrature_nodes'] == 256, 'final_max_quadrature_recipe')
    require(0 < p['max_source_age_seconds'] <= 900 and 0 < p['max_cases_per_run'] <= 60
        and 0 < p['max_stored_cases'] <= 6000 and 0 < p['max_database_mib'] <= 256
        and 0 < p['max_wall_seconds'] <= 35, 'final_max_bounds')


def maximum_nodes(high, future_mean, future_sigma, nodes=256):
    """Exact record atom plus midpoint quadrature of the conditional upper tail."""
    high, mu, sigma = map(number, (high, future_mean, future_sigma))
    require(sigma > 0 and isinstance(nodes, int) and 16 <= nodes <= 4096, 'final_max_bad_quadrature')
    atom = NORMAL.cdf((high - mu) / sigma)
    values = [(high, atom)]
    mass = 1 - atom
    if mass > 1e-14:
        for i in range(nodes):
            q = min(math.nextafter(1., 0.), atom + mass * (i + .5) / nodes)
            values.append((max(high, mu + sigma * NORMAL.inv_cdf(q)), mass / nodes))
    else:
        values = [(high, 1.)]
    return values, atom


def cdf_at(edge, nodes, gap_sigma, gap_mean=0.):
    require(number(gap_sigma) > 0, 'final_max_positive_gap_sigma')
    return sum(w * NORMAL.cdf((number(edge) - m - gap_mean) / gap_sigma) for m, w in nodes)


def vector(intervals, nodes, gap_sigma, gap_mean=0.):
    values = []
    for interval in intervals:
        low, high = interval['low'], interval['high']
        a = 0. if low is None else cdf_at(low, nodes, gap_sigma, gap_mean)
        b = 1. if high is None else cdf_at(high, nodes, gap_sigma, gap_mean)
        require(b >= a - 1e-12, 'final_max_nonmonotonic_cdf')
        values.append(max(0., b - a))
    require(abs(sum(values) - 1.) < 1e-9, 'final_max_interval_mass')
    return values


def predict(row, p, source_policy, model_policy, at):
    policy_check(p)
    inspected = inspect_prediction(row, source_policy, model_policy)
    require(inspected is not None, 'final_max_base_unavailable')
    r = row['prediction']; local = utc(at).astimezone(ZoneInfo(r['timezone']))
    require(0 <= (utc(at) - utc(r['decision_at_utc'])).total_seconds() <= p['max_source_age_seconds'], 'final_max_source_clock')
    require(local.date().isoformat() == r['local_date'], 'final_max_local_day_ended')
    obs = r['observation']
    require(all(utc(f['remaining_sampled_peak_at_utc']) >= utc(at) for f in r['forecast_inputs']), 'final_max_remaining_peak_before_prediction')
    require(0 <= (utc(at)-utc(obs['current_observed_at_utc'])).total_seconds()/60 <= model_policy['max_observation_age_minutes'], 'final_max_observation_stale')
    high = number(obs['sampled_high_water_c']); all_nodes = []; components = []
    for c in inspected['components']:
        future = c['raw_remaining_peak_c'] + c['applied_bias_c']
        nodes, atom = maximum_nodes(high, future, c['sigma_c'], p['quadrature_nodes'])
        all_nodes.extend((m, w*c['weight']) for m, w in nodes)
        components.append(dict(model=c['model'], family=c['family'], weight=c['weight'],
            sampled_record_c=high, remaining_peak_mean_c=future, remaining_peak_sigma_c=c['sigma_c'],
            probability_no_new_metar_record=atom, forecast_row_sha256=c['forecast_row_sha256']))
    intervals = inspected['intervals']
    vectors = {f'source_gap_{sigma:g}c': vector(intervals, all_nodes, sigma, p['source_gap_mean_c'])
        for sigma in p['source_gap_sigma_c']}
    vectors['original_decayed_current_bias'] = inspected['probabilities']
    baseline = [c['saved_current_probability'] for c in inspected['contracts']]
    if all(v is not None for v in baseline) and abs(sum(baseline)-1) < 1e-5:
        vectors['saved_current_model'] = baseline
    out = dict(schema_version='free_metar_final_max_prediction_v2', source_case_id=row['id'],
        source_prediction_id=r['id'], station=r['station'], local_date=r['local_date'], timezone=r['timezone'],
        local_hour=local.hour, source_local_hour=row['local_hour'], event_slug=r['event_slug'],
        primary_family=r['source_role']['primary_source_family'], source_rule_sha256=r['source_role']['full_event_rule_sha256'],
        source_prediction_at_utc=r['decision_at_utc'], generated_at_utc=at,
        sampled_record_c=high, current_c=obs['current_c'], components=components,
        probability_no_new_metar_record=sum(c['weight']*c['probability_no_new_metar_record'] for c in components),
        contracts=[{k:c[k] for k in ['token_id','condition_id','market_slug','interval_c','bucket_label']} for c in inspected['contracts']],
        vectors=vectors, source_gap_mean_c=p['source_gap_mean_c'], source_gap_status='UNVALIDATED_SENSITIVITY_SCENARIOS',
        source_gap_independent_of_remaining_peak_assumed=True, settlement_floor_applied=False,
        selected_scenario=None, includes_unfilled_and_no_entry_cases=True,
        shadow_only=True, decision_influence=False, economic_eligible=False, actual_orders_sent=False,
        promotion_allowed=False, profit_verified=False)
    out['prediction_sha256'] = fingerprint(out)
    return out
