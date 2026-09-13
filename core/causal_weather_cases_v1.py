"""Causal-as-recorded weather features, separated from later station-day labels.

No trade selection, probability recalibration, network, order or account imports.
Unavailable groups stay missing; arbitrary fields in a passport never become
features. Explicit receipt clocks are preferred to archived-generation bounds.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, time, timezone
import hashlib
import json
import math
import re
from zoneinfo import ZoneInfo

from core.active_station_scope_v1 import PAUSED_STATIONS

FEATURE_GROUPS = {
    'calendar': ['local_hour', 'hours_to_day_end', 'lead_days', 'day_of_year_sin', 'day_of_year_cos', 'latitude', 'longitude'],
    'ifs': ['ifs_tmax_c', 'ifs_cycle_age_hours', 'ifs_full_day', 'ifs_first_local_hour', 'ifs_last_local_hour'],
    'aifs': ['aifs_tmax_c', 'aifs_cycle_age_hours', 'aifs_full_day', 'aifs_first_local_hour', 'aifs_last_local_hour'],
    'forecast': ['forecast_mean_c', 'forecast_spread_c'],
    'metar': ['metar_temp_c', 'metar_dewpoint_c', 'metar_dewpoint_depression_c', 'metar_wind_knots', 'metar_gust_knots', 'metar_wind_sin', 'metar_wind_cos', 'metar_cloud_fraction', 'metar_age_minutes'],
    'wu': ['wu_current_c', 'wu_observation_age_minutes', 'wu_high_water_c', 'wu_hours_since_high_water', 'wu_observation_count', 'wu_change_30m_c', 'wu_change_60m_c', 'wu_60m_span_minutes'],
    'interaction': ['forecast_minus_wu_high_water_c', 'forecast_minus_wu_current_c', 'wu_cooling_from_high_water_c', 'wu_minus_metar_current_c'],
}
FEATURE_NAMES = tuple(name for values in FEATURE_GROUPS.values() for name in values)


def stamp(value):
    result = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('clock_timezone_missing')
    return result.astimezone(timezone.utc)


def number(value):
    if value is None or isinstance(value, bool):
        raise ValueError('number_missing_or_boolean')
    result = float(value)
    if not math.isfinite(result):
        raise ValueError('number_not_finite')
    return result


def bounded(value, low, high):
    result = number(value)
    if not low <= result <= high:
        raise ValueError('number_out_of_range')
    return result


def optional_number(value, low, high):
    try:
        return bounded(value, low, high)
    except (ValueError, TypeError):
        return None


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def source_hash(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('source_hash_missing')
    return value


def to_c(value, unit):
    value = number(value)
    if unit == 'F': value = (value-32)*5/9
    elif unit != 'C': raise ValueError('unknown_temperature_unit')
    return bounded(value, -90, 65)


def policy_check(policy):
    if (policy.get('schema_version') != 'causal_weather_dataset_policy_v1'
            or policy.get('shadow_only') is not True or policy.get('decision_influence') is not False
            or policy.get('paid_api_allowed') is not False):
        raise ValueError('research_policy_required')
    if policy.get('phase_hours') not in {1, 2, 3, 6}:
        raise ValueError('invalid_phase_hours')


def clocks(observed, received, cutoff, day, zone):
    observed, received = stamp(observed), stamp(received)
    if not observed <= received <= cutoff:
        raise ValueError('observation_receipt_cutoff_order')
    if observed.astimezone(zone).date().isoformat() != day:
        raise ValueError('observation_local_day_mismatch')
    return observed, received


def forecast_features(model, name, cutoff, policy):
    names, values = model.get('forecast_models') or [], model.get('values_c') or []
    if len(names) != len(values) or len(set(names)) != len(names) or name not in names:
        raise ValueError('forecast_model_value_binding_missing')
    provenance = (model.get('forecast_run_provenance') or {}).get(name) or {}
    cycle, received = stamp(provenance['cycle_utc']), stamp(provenance['generated_at_utc'])
    age = (cutoff-cycle).total_seconds()/3600
    if not cycle <= received <= cutoff or not 0 <= age <= policy['max_forecast_cycle_age_hours']:
        raise ValueError('forecast_cycle_receipt_or_age_invalid')
    coverage = provenance.get('full_day_coverage')
    features = {name+'_tmax_c': to_c(values[names.index(name)], 'C'), name+'_cycle_age_hours': age,
        name+'_full_day': float(coverage) if isinstance(coverage, bool) else None,
        name+'_first_local_hour': optional_number(provenance.get('first_local_hour'), 0, 23),
        name+'_last_local_hour': optional_number(provenance.get('last_local_hour'), 0, 23)}
    evidence = dict(status='AVAILABLE_AS_RECORDED', available_at_utc=received.isoformat(),
        clock_basis='export_generated_at_utc', cycle_utc=cycle.isoformat(),
        cohort='legacy_ecmwf_operational_exports', coverage_status=provenance.get('coverage_status'))
    return features, evidence


def metar_features(aviation, station, day, zone, cutoff, policy):
    if aviation.get('station') != station:
        raise ValueError('metar_station_mismatch')
    # A value already present in an archived generation was available by that
    # generation; do not pretend this bounds its earlier actual first receipt.
    explicit = aviation.get('source_first_seen_status') == 'PROVEN'
    receipt = aviation.get('source_first_seen_at_utc') if explicit else cutoff.isoformat()
    observed, received = clocks(aviation.get('observation_utc'), receipt, cutoff, day, zone)
    age = (cutoff-observed).total_seconds()/60
    if age > policy['max_current_observation_age_minutes']:
        raise ValueError('metar_current_stale')
    temp = to_c(aviation.get('current_temp_c'), 'C')
    dew = optional_number(aviation.get('dewpoint_c'), -100, 65)
    direction = optional_number(aviation.get('wind_direction_deg'), 0, 360)
    clouds = {'CLR':0., 'SKC':0., 'NSC':0., 'NCD':0., 'FEW':.1875, 'SCT':.4375, 'BKN':.75, 'OVC':1.}
    features = dict(metar_temp_c=temp, metar_dewpoint_c=dew,
        metar_dewpoint_depression_c=None if dew is None else temp-dew,
        metar_wind_knots=optional_number(aviation.get('wind_speed_knots'), 0, 180),
        metar_gust_knots=optional_number(aviation.get('wind_gust_knots'), 0, 220),
        metar_wind_sin=None if direction is None else math.sin(math.radians(direction)),
        metar_wind_cos=None if direction is None else math.cos(math.radians(direction)),
        metar_cloud_fraction=clouds.get(aviation.get('cloud_cover_category')), metar_age_minutes=age)
    return features, dict(status='AVAILABLE_AS_RECORDED', provider=aviation.get('source'),
        observed_at_utc=observed.isoformat(), available_at_utc=received.isoformat(),
        clock_basis='explicit_first_seen' if explicit else 'archived_generation_upper_bound',
        settlement_authority=False)


def wu_features(wu, station, day, zone, cutoff, generation, policy):
    if (wu.get('station') != station or wu.get('local_date') != day
            or wu.get('timezone') != str(zone) or wu.get('query_role') != 'settlement'
            or wu.get('settlement_source_identity_status') != 'PROVEN'
            or wu.get('settlement_query_matches_registry') is not True
            or wu.get('capture_generation_id') != generation):
        raise ValueError('wu_identity_day_or_generation_mismatch')
    if (wu.get('artifact_rejection_reasons') or wu.get('row_rejection_reasons')
            or wu.get('quarantined_row_count', 0) or wu.get('prior_high_water_quarantined')):
        raise ValueError('wu_quarantined_payload')
    receipt = stamp(wu['fetched_at_utc']); payload_sha = source_hash(wu.get('source_payload_sha256'))
    if receipt > cutoff:
        raise ValueError('wu_receipt_after_cutoff')
    rows = wu.get('normalized_observations') or []
    if not rows or len(rows) > 2000:
        raise ValueError('wu_normalized_rows_missing_or_unbounded')
    points = {}
    for row in rows:
        observed, _ = clocks(row.get('observed_at_utc'), receipt, cutoff, day, zone)
        expected_id = wu.get('expected_observation_id')
        if (row.get('station') != station or row.get('local_date') != day
                or row.get('timezone') != str(zone) or row.get('query_role') != 'settlement'
                or row.get('source_payload_sha256') != payload_sha
                or not expected_id or row.get('observation_id') != expected_id
                or (wu.get('expected_observation_name') and row.get('observation_name') != wu['expected_observation_name'])):
            raise ValueError('wu_row_identity_or_hash_mismatch')
        value = to_c(row.get('temp_native'), row.get('native_unit'))
        if observed in points and points[observed] != value:
            raise ValueError('wu_conflicting_duplicate_observation')
        points[observed] = value
    latest = max(points); high = max(points.values())
    peak = min(t for t,v in points.items() if v == high)
    age = (cutoff-latest).total_seconds()/60
    features = dict(wu_high_water_c=high, wu_hours_since_high_water=(cutoff-peak).total_seconds()/3600,
        wu_observation_count=float(len(points)), wu_observation_age_minutes=age)
    if age <= policy['max_current_observation_age_minutes']:
        features['wu_current_c'] = points[latest]
        for span, low, upper in [(30, 20, 40), (60, 45, 90)]:
            candidates = [(abs((latest-t).total_seconds()/60-span), t) for t in points
                          if low <= (latest-t).total_seconds()/60 <= upper]
            if candidates:
                prior = min(candidates)[1]
                features[f'wu_change_{span}m_c'] = points[latest]-points[prior]
                if span == 60: features['wu_60m_span_minutes'] = (latest-prior).total_seconds()/60
    return features, dict(status='AVAILABLE_AS_RECORDED', source_payload_sha256=payload_sha,
        available_at_utc=receipt.isoformat(), observed_at_utc=latest.isoformat(),
        clock_basis='explicit_payload_receipt', current_within_research_age_limit=age <= policy['max_current_observation_age_minutes'],
        original_capture_status=wu.get('status'), original_rejection_reasons=wu.get('rejection_reasons') or [],
        trading_authority=False)


def extract_cases(snapshot, plan, policy, receipt):
    policy_check(policy)
    cutoff, captured = stamp(snapshot['generated_at_utc']), stamp(snapshot['captured_at_utc'])
    if snapshot.get('schema_version') != 'atomic_probability_passport_v1':
        raise ValueError('snapshot_schema_unsupported')
    if not 0 <= (cutoff-captured).total_seconds() <= policy['max_snapshot_build_lag_seconds']:
        raise ValueError('snapshot_build_clock_invalid')
    if snapshot.get('row_generation_mismatches', 0) or snapshot.get('intraday_row_evidence_mismatches', 0):
        raise ValueError('snapshot_generation_mismatch')
    generation = snapshot.get('capture_generation_id')
    if not generation: raise ValueError('snapshot_generation_missing')
    registry = {s['icao']:s for s in plan['stations'] if s['icao'] not in PAUSED_STATIONS}
    rows, rejected = [], Counter()
    for event in snapshot.get('events') or []:
        try:
            station, day = event['icao'], event['local_date']
            if station not in registry:
                raise ValueError('station_outside_active_scope')
            zone = ZoneInfo(registry[station]['tz']); local = cutoff.astimezone(zone)
            lead = (datetime.fromisoformat(day).date()-local.date()).days
            if not 0 <= lead <= policy['max_forecast_lead_days']:
                raise ValueError('event_outside_target_window')
            if event.get('capture_generation_id') != generation or stamp(event['captured_at_utc']) > cutoff:
                raise ValueError('event_generation_or_clock_mismatch')
            start = datetime.combine(datetime.fromisoformat(day).date(), time.min, zone)
            end = datetime.combine(start.date()+timedelta(days=1), time.min, zone)
            features = dict.fromkeys(FEATURE_NAMES)
            phase = 'day_ahead_'+str(lead) if lead else f'same_day_{local.hour//policy["phase_hours"]*policy["phase_hours"]:02d}'
            features.update(local_hour=local.hour+local.minute/60+local.second/3600,
                hours_to_day_end=(end.astimezone(timezone.utc)-cutoff).total_seconds()/3600,
                lead_days=float(lead), day_of_year_sin=math.sin(2*math.pi*start.timetuple().tm_yday/366),
                day_of_year_cos=math.cos(2*math.pi*start.timetuple().tm_yday/366),
                latitude=number(registry[station]['lat']), longitude=number(registry[station]['lon']))
            quality = {}; model = event.get('model') or {}; weather = event.get('weather') or {}
            for name in ['ifs', 'aifs']:
                try:
                    values, quality[name] = forecast_features(model, name, cutoff, policy); features.update(values)
                except (ValueError, KeyError, TypeError) as exc:
                    quality[name] = dict(status='UNAVAILABLE', reason=str(exc))
            forecast_values = [features[n+'_tmax_c'] for n in ['ifs','aifs'] if features[n+'_tmax_c'] is not None]
            if forecast_values:
                features['forecast_mean_c'] = sum(forecast_values)/len(forecast_values)
                features['forecast_spread_c'] = max(forecast_values)-min(forecast_values)
            for name, source in [('metar', weather.get('aviation_context') or {}), ('wu', weather.get('wu_intraday_settlement_station_observation') or {})]:
                try:
                    if lead: raise ValueError('target_day_not_started')
                    if name == 'wu': values, quality[name] = wu_features(source, station, day, zone, cutoff, generation, policy)
                    else: values, quality[name] = metar_features(source, station, day, zone, cutoff, policy)
                    features.update(values)
                except (ValueError, KeyError, TypeError) as exc:
                    quality[name] = dict(status='UNAVAILABLE', reason=str(exc))
            for target, a, b in [('forecast_minus_wu_high_water_c','forecast_mean_c','wu_high_water_c'),
                                 ('forecast_minus_wu_current_c','forecast_mean_c','wu_current_c'),
                                 ('wu_cooling_from_high_water_c','wu_high_water_c','wu_current_c'),
                                 ('wu_minus_metar_current_c','wu_current_c','metar_temp_c')]:
                if features[a] is not None and features[b] is not None: features[target] = features[a]-features[b]
            key = [station, day, phase]
            row = dict(schema_version='causal_weather_case_v1', case_id=fingerprint(key), station=station,
                target_date=day, timezone=str(zone), phase=phase, feature_cutoff_utc=cutoff.isoformat(),
                event_slug=event.get('event_slug'), capture_generation_id=generation,
                feature_product_cohort='legacy_ecmwf_operational_exports',
                reference_predictions=dict(
                    saved_calibrated_mean_c=optional_number(model.get('mean_true_tmax_c'),-90,65),
                    saved_calibrated_sigma_c=optional_number(model.get('std_true_tmax_c'),.001,30),
                    calibration_method=model.get('calibration_method'),
                    calibration_source_sha256=model.get('calibration_source_sha256'),
                    calibration_training_causality='NOT_REAUDITED',
                    use='comparison_only_never_training_feature'),
                features=features, feature_quality=quality, evidence=dict(receipt, builder_identity=snapshot.get('builder_identity'),
                snapshot_captured_at_utc=captured.isoformat(), availability_claim='historical_as_recorded_not_independent_timestamp_attestation'),
                feature_sha256=fingerprint(features), outcome=None, economic_eligible=False, decision_influence=False)
            rows.append(row)
        except (ValueError, KeyError, TypeError) as exc:
            rejected[str(exc)] += 1
    return rows, dict(rejected)


def build_labels(payload, plan, as_of):
    """Latest available official measurement; revisions and contradictions fail closed."""
    stations = {s['icao']:s for s in plan['stations'] if s['icao'] not in PAUSED_STATIONS}
    source = payload.get('passports') or []; source = source.values() if isinstance(source, dict) else source
    rows, rejected, invalidated = defaultdict(list), Counter(), set()
    for item in source:
        try:
            station, day = item['station'], item['market_date']
            if station not in stations: raise ValueError('label_station_outside_scope')
            if item.get('status') != 'PROVEN' or item.get('source_finalized') is not True or item.get('date_aligned') is not True:
                raise ValueError('label_not_finalized')
            detail = item.get('source_detail') or {}; kind = item.get('source_kind')
            if kind == 'wu_daily_history':
                if item.get('official_source_family') != 'wu_web_history_station_observations' or item.get('settlement_source_identity_status') != 'PROVEN':
                    raise ValueError('label_wu_identity_not_proven')
                family = item['official_source_family']
            elif kind == 'noaa_wrh_timeseries':
                if item.get('station_aligned') is not True or detail.get('reported_station') != station:
                    raise ValueError('label_wrh_station_mismatch')
                family = 'archived_wrh_timeseries'
            elif kind == 'hko_daily_extract':
                # The direct daily-extract writer puts station/finalization on
                # the outer passport; the monthly fallback also repeats them
                # inside source_detail. Support both without accepting VHHH or
                # treating missing settlement identity as proven.
                declared_station = detail.get('station')
                direct_extract = (
                    detail.get('final_source_status') == 'published_from_target_date_daily_extract'
                    and item.get('source_url') == 'https://www.weather.gov.hk/cis/dailyExtract/dailyExtract_'+day[:7].replace('-', '')+'.xml')
                explicit_extract = declared_station == station and detail.get('source_finalized') is True
                if (station != 'HKO' or declared_station not in {None, station} or detail.get('date') != day
                        or detail.get('final_published') is not True or detail.get('source_finalized') is False
                        or not (direct_extract or explicit_extract)
                        or item.get('station_aligned') is not True or item.get('settlement_source_identity_status') != 'PROVEN'):
                    raise ValueError('label_hko_identity_not_proven')
                family = 'hko_official_final_extract'
            else: raise ValueError('label_source_family_unsupported')
            zone = ZoneInfo(stations[station]['tz'])
            end = datetime.combine(datetime.fromisoformat(day).date()+timedelta(days=1), time.min, zone).astimezone(timezone.utc)
            clocks_seen = [stamp(item['collected_at_utc'])]
            if detail.get('fetched_at_utc'): clocks_seen.append(stamp(detail['fetched_at_utc']))
            known = max(clocks_seen)
            if not end <= known <= as_of: raise ValueError('label_clock_before_day_end_or_after_asof')
            value = to_c(item['official_daily_max_native'], item['official_source_unit'])
            if abs(value-number(item['official_daily_max_c'])) > .0001: raise ValueError('label_unit_conversion_mismatch')
            frozen = item.get('market_contract_frozen_official_daily_max_c')
            if frozen is not None and abs(value-number(frozen)) > .0001: raise ValueError('label_revision_detected')
            rows[station, day].append(dict(status='FINAL_STATION_DAY_AS_RECORDED', final_tmax_c=value,
                native_value=number(item['official_daily_max_native']), native_unit=item['official_source_unit'],
                known_by_utc=known.isoformat(), source_family=family, source_payload_sha256=source_hash(item['source_payload_sha256']),
                label_row_sha256=fingerprint(item), reported_initial_publication_status=item.get('market_contract_initial_publication_status'),
                token_payout_proven=False))
        except (ValueError, KeyError, TypeError) as exc:
            rejected[str(exc)] += 1
            if str(exc) in {'label_revision_detected', 'label_unit_conversion_mismatch'}:
                invalidated.add((item.get('station'), item.get('market_date')))
    labels = {}
    for key, candidates in rows.items():
        if key in invalidated:
            rejected['label_key_quarantined_by_contradiction'] += 1
            continue
        if len({(r['final_tmax_c'], r['source_family']) for r in candidates}) != 1:
            rejected['conflicting_labels'] += 1
        else:
            labels[key] = max(candidates, key=lambda r: stamp(r['known_by_utc']))
    return labels, dict(rejected)


def join_label(case, labels, policy):
    result = dict(case)
    label = labels.get((case['station'], case['target_date']))
    status = 'PENDING_OR_REJECTED_LABEL'
    if label:
        if stamp(label['known_by_utc']) <= stamp(case['feature_cutoff_utc']): status = 'LABEL_ALREADY_KNOWN_AT_CUTOFF'
        else: status = 'WEATHER_LABEL_AVAILABLE'
        result['outcome'] = dict(label)
        high = case['features']['wu_high_water_c']
        if high is not None:
            result['outcome']['remaining_gain_from_wu_c'] = label['final_tmax_c']-high
            if label['final_tmax_c']+1e-6 < high:
                status = 'LABEL_BELOW_OBSERVED_HIGH_WATER'
    day = case['target_date']
    split = ('development' if day <= policy['development_last_target_date'] else
             'validation' if day <= policy['validation_last_target_date'] else
             'holdout' if day <= policy['holdout_last_target_date'] else 'forward_pending')
    result.update(label_status=status, split=split,
        weather_fit_eligible=status == 'WEATHER_LABEL_AVAILABLE' and case['features']['forecast_mean_c'] is not None,
        label_available_for_development_fit=bool(label and stamp(label['known_by_utc']) < stamp(policy['development_fit_cutoff_utc'])),
        label_available_for_final_fit=bool(label and stamp(label['known_by_utc']) < stamp(policy['final_fit_cutoff_utc'])))
    return result
