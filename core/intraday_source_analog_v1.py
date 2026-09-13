"""Source-matched observational analog distributions, independent of NWP products.

WU can be a proxy for NOAA's target; its value is never a NOAA support bound.
No fitting, network or execution occurs during prediction.
"""
from collections import Counter
from datetime import datetime, timezone
import math

from core.active_station_scope_v1 import PAUSED_STATIONS
from core.causal_weather_cases_v1 import fingerprint, number, stamp


FEATURE_SCALES = {
    'local_hour': 3., 'latitude': 25., 'longitude': 60.,
    'day_of_year_sin': 1., 'day_of_year_cos': 1., 'wu_high_water_c': 8.,
    'wu_cooling_from_high_water_c': 2., 'wu_hours_since_high_water': 4.,
    'wu_change_30m_c': 1., 'wu_change_60m_c': 1.5,
    'metar_dewpoint_depression_c': 8., 'metar_wind_knots': 10., 'metar_cloud_fraction': .5,
}
REQUIRED = tuple(list(FEATURE_SCALES)[:8])
FAMILIES = {'wu_history_primary': 'wu_web_history_station_observations',
            'noaa_wrh_primary': 'archived_wrh_timeseries'}


def require(ok, reason):
    if not ok: raise ValueError(reason)


def policy_check(p):
    require(p.get('schema_version') == 'intraday_source_analog_policy_v1', 'analog_policy_schema')
    require(p.get('shadow_only') is True and all(p.get(k) is False for k in
        ['decision_influence','live_trading_allowed','paid_api_allowed']), 'analog_research_only')
    require(5 <= p['minimum_neighbor_station_days'] <= p['neighbors'] <= 100, 'analog_neighbor_policy')
    require(.1 <= p['kernel_sigma_c'] <= 2 and 0 < p['observation_blend_weight'] < 1, 'analog_kernel_or_blend_policy')


def observation_vector(case, p):
    require(case['station'] not in PAUSED_STATIONS, 'analog_paused_station')
    features = case['features']; quality = case['feature_quality'].get('wu') or {}
    require(fingerprint(features) == case['feature_sha256'], 'analog_feature_hash_mismatch')
    require(features['lead_days'] == 0, 'analog_target_day_not_started')
    require(quality.get('status') == 'AVAILABLE_AS_RECORDED'
        and quality.get('current_within_research_age_limit') is True, 'analog_current_observation_unavailable')
    cutoff = stamp(case['feature_cutoff_utc'])
    require(stamp(quality['observed_at_utc']) <= stamp(quality['available_at_utc']) <= cutoff, 'analog_observation_clock')
    require(0 <= (cutoff-stamp(quality['observed_at_utc'])).total_seconds()/60 <= p['max_current_observation_age_minutes'], 'analog_observation_stale')
    for name in REQUIRED: number(features[name])
    require(0 <= number(features['local_hour']) < 24 and -90 <= number(features['latitude']) <= 90
        and -180 <= number(features['longitude']) <= 180, 'analog_calendar_or_coordinates_invalid')
    require(-90 <= number(features['wu_high_water_c']) <= 65 and number(features['wu_cooling_from_high_water_c']) >= -1e-8, 'analog_invalid_high_water')
    # Ignore optional METAR values when their provenance is unavailable.
    metar = case['feature_quality'].get('metar') or {}
    use_metar = metar.get('status') == 'AVAILABLE_AS_RECORDED'
    if use_metar:
        require(stamp(metar['observed_at_utc']) <= stamp(metar['available_at_utc']) <= cutoff, 'analog_metar_clock')
    return {name: (number(features[name]) if features.get(name) is not None
        and (not name.startswith('metar_') or use_metar) else None) for name in FEATURE_SCALES}


def training_record(case, p):
    vector = observation_vector(case, p)
    outcome = case.get('outcome') or {}; family = outcome.get('source_family')
    require(family in FAMILIES.values() and outcome.get('status') == 'FINAL_STATION_DAY_AS_RECORDED', 'analog_label_family_or_status')
    require(case['label_status'] in {'WEATHER_LABEL_AVAILABLE','LABEL_BELOW_OBSERVED_HIGH_WATER'}, 'analog_label_unusable')
    cutoff, known = stamp(case['feature_cutoff_utc']), stamp(outcome['known_by_utc'])
    require(cutoff < known <= stamp(p['training_available_by_utc'])
        and case['target_date'] <= p['training_last_target_date'], 'analog_label_or_case_after_training_cutoff')
    target = number(outcome['final_tmax_c'])
    require(-90 <= target <= 65, 'analog_label_temperature_range')
    delta = target-vector['wu_high_water_c']
    if family == FAMILIES['wu_history_primary']:
        require(delta >= -1e-8 and case['label_status'] == 'WEATHER_LABEL_AVAILABLE', 'analog_same_source_negative_gain')
    return dict(case_id=case['case_id'], station=case['station'], target_date=case['target_date'],
        feature_cutoff_utc=case['feature_cutoff_utc'], label_known_by_utc=outcome['known_by_utc'],
        family=family, vector=vector, target_minus_wu_high_c=delta,
        target_c=target, feature_sha256=case['feature_sha256'],
        label_row_sha256=outcome['label_row_sha256'], source_payload_sha256=outcome['source_payload_sha256'],
        archive_sha256=case['evidence']['archive_sha256'],
        signed_proxy_disagreement=delta < 0,
        initial_publication_status=outcome.get('reported_initial_publication_status'))


def fit(rows, p, dataset_sha256, fitted_at=None):
    policy_check(p);require(len(rows) <= p['max_training_rows'], 'analog_training_row_limit')
    require(dataset_sha256 == p['source_dataset_sha256'], 'analog_dataset_identity_mismatch')
    records, rejected = [], Counter()
    seen = set()
    for case in rows:
        require(case['case_id'] not in seen, 'analog_duplicate_training_case');seen.add(case['case_id'])
        try: records.append(training_record(case, p))
        except (ValueError, TypeError, KeyError) as exc: rejected[str(exc)] += 1
    require(records, 'analog_empty_training')
    targets = {}
    for row in records:
        key = row['station'], row['target_date'], row['family']
        require(key not in targets or targets[key] == row['target_c'], 'analog_conflicting_station_day_labels')
        targets[key] = row['target_c']
    model = dict(schema_version='intraday_source_analog_model_v1',
        fitted_at_utc=fitted_at or datetime.now(timezone.utc).isoformat(),
        training_available_by_utc=p['training_available_by_utc'], source_dataset_sha256=dataset_sha256,
        policy_sha256=fingerprint(p), feature_scales=FEATURE_SCALES,
        training_rows=records, rejected_rows=dict(rejected),
        groups={family:dict(rows=len(rs),station_days=len({(r['station'],r['target_date']) for r in rs}),
            dates=len({r['target_date'] for r in rs}),negative_proxy_residuals=sum(r['signed_proxy_disagreement'] for r in rs))
            for family in sorted(FAMILIES.values()) for rs in [[r for r in records if r['family']==family]]},
        old_forecast_values_used=False, economic_eligible=False, decision_influence=False, promotion_allowed=False)
    require(stamp(model['training_available_by_utc']) <= stamp(model['fitted_at_utc']), 'analog_fit_before_label_cutoff')
    model['content_sha256'] = fingerprint(model)
    return model


def validate_model(model, p):
    policy_check(p)
    require(model.get('schema_version') == 'intraday_source_analog_model_v1', 'analog_model_schema')
    require(fingerprint({k:v for k,v in model.items() if k!='content_sha256'}) == model['content_sha256'], 'analog_model_content_changed')
    require(model['policy_sha256'] == fingerprint(p) and model['feature_scales'] == FEATURE_SCALES, 'analog_recipe_changed')
    require(model['source_dataset_sha256'] == p['source_dataset_sha256'], 'analog_model_dataset_mismatch')
    require(0 < len(model['training_rows']) <= p['max_training_rows'], 'analog_model_row_limit')


def distance(a, b, variant='full'):
    values = []
    for name, scale in FEATURE_SCALES.items():
        if variant == 'without_metar' and name.startswith('metar_'): continue
        if variant == 'without_trends' and name in {'wu_change_30m_c','wu_change_60m_c'}: continue
        x, y = a[name], b[name]
        if x is None or y is None:
            if x is not None or y is not None: values.append(1.)
            continue
        delta = abs(x-y)
        # The remaining horizon is not periodic: 23:30 and 00:30 target
        # different amounts of the current day's still-unobserved weather.
        if name == 'longitude': delta = min(delta, 360-delta)
        values.append((delta/scale)**2)
    require(values, 'analog_no_shared_features')
    return sum(values)/len(values)


def select_analogs(case, primary_family, model, p, as_of, variant='full'):
    require(primary_family in FAMILIES, 'analog_target_source_unsupported')
    require(variant in {'full','without_metar','without_trends'}, 'analog_variant_unknown')
    now = stamp(as_of); fitted = stamp(model['fitted_at_utc'])
    require(fitted <= now and 0 <= (now-fitted).total_seconds()/86400 <= p['max_model_age_days'], 'analog_model_age_or_future')
    require(stamp(case['feature_cutoff_utc']) <= now, 'analog_feature_after_decision')
    vector = observation_vector(case, p); candidates = {}
    require(0 <= (now-stamp(case['feature_quality']['wu']['observed_at_utc'])).total_seconds()/60
        <= p['max_current_observation_age_minutes'], 'analog_observation_aged_before_prediction')
    for row in model['training_rows']:
        if row['family'] != FAMILIES[primary_family]: continue
        require(stamp(row['label_known_by_utc']) <= stamp(model['training_available_by_utc']) <= fitted, 'analog_training_clock_violation')
        require(row['target_date'] < case['target_date'], 'analog_training_target_not_past')
        d = distance(vector, row['vector'], variant)
        if d > p['maximum_mean_scaled_distance_squared']: continue
        key = row['station'], row['target_date']; value=(d,row['case_id'],row)
        if key not in candidates or value[:2] < candidates[key][:2]: candidates[key]=value
    chosen = sorted(candidates.values(),key=lambda x:x[:2])[:p['neighbors']]
    require(len(chosen) >= p['minimum_neighbor_station_days'], 'analog_too_few_station_days')
    require(len({r['target_date'] for _,_,r in chosen}) >= p['minimum_neighbor_dates'], 'analog_too_few_dates')
    weights = [math.exp(-d/2) for d,_,_ in chosen];total=sum(weights)
    components=[];neighbors=[]
    for (d,_,row),weight in zip(chosen,weights):
        weight /= total
        components.append(dict(mean_c=vector['wu_high_water_c']+row['target_minus_wu_high_c'],
            sigma_c=p['kernel_sigma_c'],weight=weight))
        neighbors.append(dict(case_id=row['case_id'],station=row['station'],target_date=row['target_date'],
            weight=weight,distance_squared=d,target_minus_wu_high_c=row['target_minus_wu_high_c'],
            feature_sha256=row['feature_sha256'],label_row_sha256=row['label_row_sha256']))
    return dict(components=components,neighbors=neighbors,neighbor_station_days=len(chosen),
        neighbor_dates=len({r['target_date'] for _,_,r in chosen}),
        same_station_neighbors=sum(r['station']==case['station'] for _,_,r in chosen),
        effective_weighted_neighbors=1/sum(n['weight']**2 for n in neighbors),
        support_floor_c=vector['wu_high_water_c'] if primary_family=='wu_history_primary' else None,
        proxy_reference_c=vector['wu_high_water_c'],primary_source_family=primary_family,
        variant=variant,calibration_status='FROZEN_OBSERVATION_ANALOG_UNVALIDATED',economic_eligible=False)


def left_cdf(value, components, floor=None):
    """P(T < value); the atom at a censored floor belongs to its right-hand bin."""
    if value == -math.inf or (floor is not None and value <= floor): return 0.
    if value == math.inf: return 1.
    return sum(c['weight']*.5*math.erfc(-(value-c['mean_c'])/(c['sigma_c']*math.sqrt(2))) for c in components)


def probabilities(intervals, components, floor=None):
    require(components and all(c['sigma_c'] > 0 and c['weight'] > 0 for c in components)
        and abs(sum(c['weight'] for c in components)-1)<1e-8, 'analog_mixture_invalid')
    require(intervals and intervals[0]['low'] is None and intervals[-1]['high'] is None, 'analog_ladder_tails_missing')
    result=[]
    for i,interval in enumerate(intervals):
        low=-math.inf if interval['low'] is None else number(interval['low'])
        high=math.inf if interval['high'] is None else number(interval['high'])
        require(low<high, 'analog_interval_invalid')
        if i:
            prior=intervals[i-1]['high']
            require(prior is not None and low != -math.inf and abs(number(prior)-low)<1e-8,'analog_ladder_gap_or_overlap')
        result.append(max(0.,left_cdf(high,components,floor)-left_cdf(low,components,floor)))
    require(abs(sum(result)-1)<1e-8,'analog_probability_mass')
    return result


def blend(analog, prior_components, p):
    weight=p['observation_blend_weight']
    return [dict(c,weight=c['weight']*weight) for c in analog['components']] + [
        dict(mean_c=c['mean_c'],sigma_c=c['sigma_c'],weight=c['weight']*(1-weight)) for c in prior_components]


def summary(components, floor=None):
    mean=0.
    for c in components:
        mu,sigma=c['mean_c'],c['sigma_c']
        if floor is None:value=mu
        else:
            a=(floor-mu)/sigma;prob=.5*math.erfc(-a/math.sqrt(2))
            value=floor*prob+mu*(1-prob)+sigma*math.exp(-a*a/2)/math.sqrt(2*math.pi)
        mean+=c['weight']*value
    quantiles={}
    # Censoring creates an atom at the floor. Solve that mass exactly: a
    # numerical quantile just above the floor would falsely exclude an
    # observed value equal to the floor from a prediction interval.
    floor_mass=left_cdf(floor,components) if floor is not None else 0.
    for q in [.1,.5,.9]:
        if floor is not None and q <= floor_mass:
            quantiles[str(q)]=floor
            continue
        low=min(c['mean_c']-10*c['sigma_c'] for c in components)
        high=max(c['mean_c']+10*c['sigma_c'] for c in components)
        if floor is not None:low=min(low,floor);high=max(high,floor)
        for _ in range(48):
            mid=(low+high)/2
            if left_cdf(mid,components,floor)<q:low=mid
            else:high=mid
        value=(low+high)/2
        quantiles[str(q)]=max(floor,value) if floor is not None else value
    return dict(mean_c=mean,quantiles_c=quantiles)
