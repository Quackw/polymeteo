"""Join the exact free-model passport with already captured primary-source rules."""
from collections import Counter
import hashlib
import json
import math

from core.causal_weather_cases_v1 import extract_cases, fingerprint, stamp
from core.free_market_model_v2 import canonical_interval
from core.free_paper_strategies_v2 import source_role, finite_ladder
from core.intraday_source_analog_v1 import (FAMILIES,blend,probabilities,require,
    select_analogs,validate_model)


def observation_projection(passport):
    projected = {k:passport.get(k) for k in ['schema_version','capture_generation_id','generated_at_utc',
        'captured_at_utc','builder_identity','row_generation_mismatches','intraday_row_evidence_mismatches']}
    projected['events'] = []
    for event in passport.get('events', []):
        row = {k:event.get(k) for k in ['icao','local_date','event_slug','capture_generation_id','captured_at_utc']}
        weather = event.get('weather') or {}
        row['weather'] = {k:weather.get(k) for k in ['aviation_context','wu_intraday_settlement_station_observation']}
        projected['events'].append(row)
    return projected


def contracts(event, native_event, zone):
    result=[]
    for quote in event.get('market_ladder') or []:
        if quote.get('side') != 'YES': continue
        require(quote.get('capture_generation_id') == event['capture_generation_id'], 'analog_quote_generation_mismatch')
        result.append(dict(side='YES',token_id=quote['token_id'],condition_id=quote['condition_id'],
            bucket_label=quote.get('bucket_label'),interval_c=canonical_interval(quote['bucket_interval_c'],event),quote=quote))
    result.sort(key=lambda r:-math.inf if r['interval_c']['low'] is None else r['interval_c']['low'])
    view=dict(station=event['icao'],local_date=event['local_date'],timezone=zone,event_slug=event['event_slug'],
        contract_context=dict(market_unit=event.get('market_unit')),contracts=result)
    if native_event.get('status') == 'forecast_probability_available':
        existing={c['token_id']:c for c in native_event['contracts'] if c['side']=='YES'}
        require(set(existing)=={c['token_id'] for c in result}, 'analog_native_token_set_mismatch')
        for contract in result:
            old=existing[contract['token_id']]
            require(old['condition_id']==contract['condition_id'] and old['interval_c']==contract['interval_c'], 'analog_native_contract_mismatch')
    return view


def captured_rule(slug, rules, as_of, p):
    require(slug in rules, 'analog_primary_rule_not_captured')
    entry=rules[slug];raw=entry['body_utf8'].encode();receipt=entry['receipt']
    require(hashlib.sha256(raw).hexdigest()==receipt.get('sha256'), 'analog_rule_hash_mismatch')
    require(stamp(receipt['request_started_at_utc']) <= stamp(receipt['received_at_utc']) <= as_of,
        'analog_rule_receipt_clock')
    require((as_of-stamp(receipt['received_at_utc'])).total_seconds() <= p['max_rule_cache_age_seconds'], 'analog_rule_metadata_stale')
    return json.loads(raw),receipt


def build(native, passport_raw, plan, rules, model, policy, extraction_policy, as_of, *, evaluation_mode):
    validate_model(model,policy);now=stamp(as_of)
    require(evaluation_mode in {'offline_replay','prospective_shadow'},'analog_evaluation_mode')
    require(native.get('model_identity')==policy['source_model_identity'], 'analog_native_model_identity_changed')
    require(native.get('evaluation_mode')=='prospective_shadow' and native.get('shadow_only') is True
        and native.get('decision_influence') is False and native.get('live_trading_allowed') is False, 'analog_native_not_research')
    require(0 <= (now-stamp(native['generated_at_utc'])).total_seconds() <= policy['max_source_model_age_seconds'], 'analog_native_packet_stale_or_future')
    passport_sha=hashlib.sha256(passport_raw).hexdigest()
    require(passport_sha==native['input_sha256']['passport'], 'analog_exact_passport_hash_mismatch')
    passport=json.loads(passport_raw)
    require(passport['capture_generation_id']==native['capture_generation_id'], 'analog_capture_generation_mismatch')
    require(stamp(passport['generated_at_utc']) <= stamp(native['generated_at_utc']), 'analog_passport_after_native')
    projection=observation_projection(passport)
    feature_rows,rejected=extract_cases(projection,plan,extraction_policy,
        dict(source_passport_sha256=passport_sha,observation_projection_sha256=fingerprint(projection)))
    features={}
    for row in feature_rows:
        key=(row['station'],row['target_date'],row['event_slug'])
        require(key not in features,'analog_duplicate_feature_event')
        row['feature_product_cohort']='observations_only_v1'
        features[key]=row
    native_events={}
    for event in native['events']:
        key=(event['station'],event['local_date'],event['event_slug'])
        require(key not in native_events,'analog_duplicate_native_event')
        native_events[key]=event
    outputs=[];counts=Counter();seen=set()
    for event in passport.get('events', []):
        key=(event.get('icao'),event.get('local_date'),event.get('event_slug'))
        if key not in features or key not in native_events:continue
        require(key not in seen,'analog_duplicate_source_event');seen.add(key)
        feature_case=features[key];prior=native_events[key]
        output=dict(station=key[0],local_date=key[1],event_slug=key[2],phase=feature_case['phase'],
            prediction_at_utc=now.isoformat(),feature_case=feature_case,
            native_status=prior['status'],native_unavailable_reason=prior.get('reason'),
            variants={},status='UNAVAILABLE',economic_eligible=False,decision_influence=False)
        try:
            view=contracts(event,prior,feature_case['timezone'])
            gamma,receipt=captured_rule(key[2],rules,now,policy)
            role=source_role(gamma,view);finite_ladder(view,gamma)
            output.update(source_role=role,primary_rule_receipt=receipt,
                contracts=[{k:c[k] for k in ['token_id','condition_id','bucket_label','interval_c']} for c in view['contracts']])
            intervals=[c['interval_c'] for c in view['contracts']]
            components=(prior.get('variants',{}).get('full') or {}).get('components')
            if components:
                raw_probs=probabilities(intervals,components)
                expected={c['token_id']:c['probabilities']['full'] for c in prior['contracts'] if c['side']=='YES'}
                require(all(abs(p-expected[c['token_id']])<1e-9 for p,c in zip(raw_probs,view['contracts'])), 'analog_native_prior_replay_mismatch')
                output['variants']['native_free_prior']=dict(yes_probabilities=raw_probs,components=components,support_floor_c=None)
                current={c['token_id']:c.get('baseline_probability') for c in prior['contracts'] if c['side']=='YES'}
                values=[current[c['token_id']] for c in view['contracts']]
                if all(v is not None and 0<=v<=1 for v in values) and abs(sum(values)-1)<.0001:
                    output['variants']['current_model']=dict(yes_probabilities=values)
            output['analog_rejections']={}
            for variant in ['full','without_metar','without_trends']:
                try:
                    analog=select_analogs(feature_case,role['primary_source_family'],model,policy,now.isoformat(),variant)
                    floor=analog['support_floor_c']
                    output['variants']['analog_'+variant]=dict(analog,yes_probabilities=probabilities(intervals,analog['components'],floor))
                    if components:
                        mixture=blend(analog,components,policy)
                        output['variants']['blend_'+variant]=dict(components=mixture,support_floor_c=floor,
                            yes_probabilities=probabilities(intervals,mixture,floor),
                            observation_weight=policy['observation_blend_weight'],analog_variant='analog_'+variant)
                except (ValueError,TypeError,KeyError) as exc:output['analog_rejections'][variant]=str(exc)
            if 'analog_full' in output['variants']:
                output['status']='INTRADAY_BLEND_AVAILABLE' if components else 'OBSERVATION_ONLY_NATIVE_PRIOR_UNAVAILABLE'
            elif components:output['status']='PRIOR_ONLY_OBSERVATIONS_UNAVAILABLE'
        except (ValueError,TypeError,KeyError) as exc:output['reason']=str(exc)
        counts[output['status']]+=1;outputs.append(output)
    return dict(schema_version='intraday_source_analog_snapshot_v1',evaluation_mode=evaluation_mode,
        generated_at_utc=now.isoformat(),model_content_sha256=model['content_sha256'],model_fitted_at_utc=model['fitted_at_utc'],
        policy_sha256=fingerprint(policy),native_model_identity=native['model_identity'],
        capture_generation_id=native['capture_generation_id'],source_passport_sha256=passport_sha,
        observation_projection=projection,counts=dict(counts),feature_extraction_rejections=rejected,events=outputs,
        shadow_only=True,live_trading_allowed=False,decision_influence=False,economic_eligible=False,
        limitations=['source_family_specific_station_temperature_labels_not_token_payouts',
            'fixed_analog_kernel_and_blend_not_validated_skill_weights','no_automatic_execution_or_promotion',
            'source_failure_and_first_publication_risk_not_calibrated','missing_native_prior_is_explicit_no_imputed_forecast'])
