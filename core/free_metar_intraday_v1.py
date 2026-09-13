"""Uncalibrated intraday forecast hypotheses using free METAR and NWP.

No WU values, past learned coefficients, market prices or outcomes enter the
prediction. METAR sampled maxima are soft predictors, not settlement floors.
"""
from collections import Counter
import hashlib
import json
import math

from core.active_station_scope_v1 import PAUSED_STATIONS
from core.free_forecast_pair_v1 import unpack
from core.free_market_model_v2 import distribution_summary,fingerprint,interval_probability,number,utc
from core.free_metar_observations_v1 import require,station_day
from core.native_intraday_inputs_v1 import current_events,forecast_fields,market_view
from core.free_paper_strategies_v2 import finite_ladder
from core.weather_primary_rule_v3 import source_role

VARIANTS=('observed_max_plus_remaining','decayed_current_bias','noaa_only','dwd_only')
FAMILIES={'gfs':'noaa','icon':'dwd','icon_eu':'dwd'}


def policy_check(p):
    require(p.get('schema_version')=='free_metar_intraday_policy_v1','intraday_policy_schema')
    require(p.get('shadow_only') is True and all(p.get(k) is False for k in ['decision_influence','live_trading_allowed','paid_api_allowed']),'intraday_not_research_only')
    require(tuple(p['variants'])==VARIANTS and p['component_sigma_c']==1.5 and p['bias_decay_hours']==6.,'intraday_hypothesis_changed')


def prepare(native_raw,passport_raw,pair_raw,plan_raw,p,as_of):
    policy_check(p);native=json.loads(native_raw);passport=json.loads(passport_raw);plan=json.loads(plan_raw)
    require(native['model_identity']==p['source_model_identity'],'intraday_native_model_identity')
    require(native['evaluation_mode']=='prospective_shadow' and native['shadow_only'] is True
        and native['decision_influence'] is False and native['live_trading_allowed'] is False,'intraday_native_not_shadow')
    require(0< len(native['events'])<=200 and 0<len(passport['events'])<=200,'intraday_event_count')
    require(0<=(utc(as_of)-utc(native['generated_at_utc'])).total_seconds()<=p['max_native_age_seconds'],'intraday_native_age')
    for key,raw in [('passport',passport_raw),('forecast_pair',pair_raw),('plan',plan_raw)]:
        require(hashlib.sha256(raw).hexdigest()==native['input_sha256'][key],'intraday_exact_input:'+key)
    require(native['capture_generation_id']==passport['capture_generation_id'],'intraday_generation_mismatch')
    require(utc(passport['generated_at_utc'])<=utc(native['generated_at_utc']),'intraday_passport_after_native')
    pair,envelope=unpack(pair_raw,as_of);products={k:json.loads(v) for k,v in pair.items()}
    stations={s['icao']:s for s in plan['stations'] if s['icao'] not in PAUSED_STATIONS}
    require(envelope['scope_sha256']==fingerprint(list(stations.values())),'intraday_scope_identity')
    require((utc(as_of)-utc(envelope['cycle_utc'])).total_seconds()<=p['max_forecast_cycle_age_hours']*3600,'intraday_forecast_age')
    events={}
    for e in passport['events']:
        key=e['icao'],e['local_date'],e['event_slug'];require(key not in events,'intraday_duplicate_passport_event');events[key]=e
    return dict(native=native,passport=passport,passport_events=events,products=products,stations=stations,envelope=envelope)


def components(forecasts,obs,p,as_of,variant):
    require(variant in VARIANTS,'intraday_unknown_variant')
    require(obs['current_fresh'] and obs['current_age_minutes']<=p['max_observation_age_minutes'],'intraday_current_observation_stale')
    require(obs['day_sampling_span_adequate'],'intraday_day_sampling_span_inadequate')
    high,current=number(obs['sampled_high_water_c']),number(obs['current_c'])
    require(high>=current,'intraday_sampled_max_below_current');values=[]
    for r in forecasts:
        family=FAMILIES[r['model']]
        if variant in {'noaa_only','dwd_only'} and family!=variant.removesuffix('_only'):continue
        require(r['status']=='REMAINING_GRID_AVAILABLE' and r['sampling_hours']==1 and r['product']=='direct','intraday_remaining_grid_required')
        require(r['temperature_at_observation_c'] is not None,'intraday_observation_not_bracketed_by_forecast')
        bias=current-number(r['temperature_at_observation_c'])
        require(abs(bias)<=p['max_absolute_bias_c'],'intraday_large_observation_model_disagreement')
        lead=(utc(r['remaining_sampled_peak_at_utc'])-utc(obs['current_observed_at_utc'])).total_seconds()/3600
        require(lead>=0 and utc(r['remaining_sampled_peak_at_utc'])>=utc(as_of),'intraday_peak_before_cutoff')
        applied=0. if variant=='observed_max_plus_remaining' else bias*math.exp(-lead/p['bias_decay_hours'])
        future=number(r['remaining_sampled_max_c'])+applied
        values.append(dict(model=r['model'],family=family,mean_c=max(high,future),sigma_c=p['component_sigma_c'],
            sampled_observation_max_c=high,raw_remaining_peak_c=r['remaining_sampled_max_c'],
            modeled_temperature_at_observation_c=r['temperature_at_observation_c'],observed_current_bias_c=bias,
            applied_bias_c=applied,hours_from_observation_to_peak=lead,forecast_row_sha256=r['row_sha256']))
    counts=Counter(c['family'] for c in values)
    expected={variant.removesuffix('_only')} if variant in {'noaa_only','dwd_only'} else {'noaa','dwd'}
    require(set(counts)==expected,'intraday_required_forecast_family_missing')
    for component in values:component['weight']=1/len(counts)/counts[component['family']]
    return values


def predict(prepared,event,metar_product,rule,p,as_of):
    policy_check(p);require(event in current_events(prepared['native'],as_of),'intraday_not_current_day')
    station=prepared['stations'][event['station']];require(station['icao']!='HKO','intraday_hko_requires_own_observatory')
    require(event['timezone']==station['tz'],'intraday_station_timezone')
    original=prepared['passport_events'][event['station'],event['local_date'],event['event_slug']]
    view=market_view(original,station);raw=rule['body_utf8'].encode();receipt=rule['receipt']
    require(hashlib.sha256(raw).hexdigest()==receipt['sha256'],'intraday_rule_hash')
    require(receipt['url']=='https://gamma-api.polymarket.com/events/slug/'+event['event_slug'] and receipt['http_status']==200,'intraday_rule_endpoint')
    require(utc(receipt['request_started_at_utc'])<=utc(receipt['received_at_utc'])<=utc(as_of),'intraday_rule_clock')
    require((utc(as_of)-utc(receipt['received_at_utc'])).total_seconds()<=p['max_rule_age_seconds'],'intraday_rule_age')
    gamma=json.loads(raw);role=source_role(gamma,view);finite_ladder(view,gamma)
    require(role['primary_source_family'] in {'noaa_wrh_primary','wu_history_primary'},'intraday_primary_source_not_supported')
    obs=station_day(metar_product,station,event['local_date'],as_of)
    forecasts=[];seen=set()
    for row in prepared['products']['direct']['rows']:
        if (row['station'],row['local_date'])!=(event['station'],event['local_date']):continue
        require(row['model'] in FAMILIES and row['model'] not in seen,'intraday_duplicate_or_unknown_hourly_model');seen.add(row['model'])
        forecasts.append(forecast_fields(row,prepared['products']['direct'],'direct',station,event['local_date'],as_of,obs['current_observed_at_utc']))
    distributions={};errors={}
    for variant in VARIANTS:
        try:distributions[variant]=distribution_summary(components(forecasts,obs,p,as_of,variant))
        except (ValueError,KeyError,TypeError) as exc:errors[variant]=str(exc)
    require(distributions,'intraday_all_variants_unavailable:'+json.dumps(errors,sort_keys=True))
    native={c['token_id']:c for c in event.get('contracts',[]) if c['side']=='YES'}
    baseline={(r.get('bucket_label'),fingerprint(r.get('interval_c'))):r.get('probability')
        for r in (original.get('probability_surface') or {}).get('rows',[])}
    contracts=[]
    for contract in view['contracts']:
        prior=native.get(contract['token_id'])
        if prior:
            require(prior['condition_id']==contract['condition_id'] and prior['interval_c']==contract['interval_c'],'intraday_native_contract_identity')
        old=prior.get('baseline_probability') if prior else baseline.get((contract['bucket_label'],fingerprint(contract['quote']['bucket_interval_c'])))
        if old is not None:old=number(old);require(0<=old<=1,'intraday_current_probability_invalid')
        contracts.append(dict(token_id=contract['token_id'],condition_id=contract['condition_id'],side='YES',bucket_label=contract['bucket_label'],
            interval_c=contract['interval_c'],market_slug=contract['quote']['market_slug'],
            probabilities={v:interval_probability(contract['interval_c'],d['components']) for v,d in distributions.items()},
            native_full_probability=None if prior is None else prior['probabilities']['full'],saved_current_probability=old))
    masses={v:sum(c['probabilities'][v] for c in contracts) for v in distributions}
    require(all(abs(m-1)<1e-6 for m in masses.values()),'intraday_probability_mass_mismatch')
    return dict(schema_version='free_metar_intraday_prediction_v1',station=event['station'],local_date=event['local_date'],
        event_slug=event['event_slug'],timezone=station['tz'],decision_at_utc=as_of,
        capture_generation_id=prepared['native']['capture_generation_id'],forecast_pair_id=prepared['envelope']['pair_id'],
        forecast_cycle_utc=prepared['envelope']['cycle_utc'],native_generated_at_utc=prepared['native']['generated_at_utc'],
        native_full_day_status=event['status'],native_unavailable_reason=event.get('reason'),
        source_role=role,observation=obs,primary_rule_receipt=receipt,forecast_inputs=forecasts,
        distributions=distributions,variant_rejections=errors,contracts=contracts,probability_mass=masses,
        prediction_inputs_include_wu=False,learned_legacy_coefficients_used=False,settlement_floor_applied=False,
        sigma_calibration_status='UNVALIDATED',source_measurement_gap_calibration='UNVALIDATED',
        baseline_comparison='saved_native_generation_probabilities_available_before_decision_not_refit_with_new_METAR',
        shadow_only=True,decision_influence=False,economic_eligible=False,actual_orders_sent=False,
        paid_api_used=False,outcome=None)
