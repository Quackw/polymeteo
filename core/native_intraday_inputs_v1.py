"""Causal native forecast/observation inputs, including partial local days.

No prediction, fitting, outcome lookup or execution occurs here.
"""
from collections import Counter
from datetime import datetime,timedelta,time,timezone
import hashlib
import json
from zoneinfo import ZoneInfo

from core.active_station_scope_v1 import PAUSED_STATIONS
from core.causal_weather_cases_v1 import extract_cases,fingerprint,number,stamp
from core.free_forecast_pair_v1 import unpack
from core.free_market_model_v2 import canonical_interval,expected_times,fingerprint as native_fingerprint
from core.free_paper_strategies_v2 import source_role,finite_ladder


def require(ok,reason):
    if not ok:raise ValueError(reason)


def policy_check(policy):
    require(policy.get('schema_version')=='native_intraday_collection_policy_v1','collection_policy_schema')
    require(policy.get('shadow_only') is True and all(policy.get(k) is False for k in
        ['decision_influence','live_trading_allowed','paid_api_allowed']),'collection_research_only')
    require(policy['phase_hours']==3 and 1<=policy['max_new_metadata_events_per_run']<=4,'collection_bounded_policy')


def current_events(native,as_of):
    now=stamp(as_of)
    return [e for e in native['events'] if e['station'] not in PAUSED_STATIONS
        and e['local_date']==now.astimezone(ZoneInfo(e['timezone'])).date().isoformat()]


def phase(event,as_of,p):
    return stamp(as_of).astimezone(ZoneInfo(event['timezone'])).hour//p['phase_hours']*p['phase_hours']


def case_id(identity,event,as_of,p):
    return fingerprint([identity,event['station'],event['local_date'],event['event_slug'],phase(event,as_of,p)])


def observation_projection(passport):
    out={k:passport.get(k) for k in ['schema_version','capture_generation_id','generated_at_utc','captured_at_utc',
        'builder_identity','row_generation_mismatches','intraday_row_evidence_mismatches']}
    out['events']=[]
    for event in passport.get('events',[]):
        row={k:event.get(k) for k in ['icao','local_date','event_slug','capture_generation_id','captured_at_utc']}
        row['weather']={k:(event.get('weather') or {}).get(k) for k in ['aviation_context','wu_intraday_settlement_station_observation']}
        out['events'].append(row)
    return out


def prepare(native_raw,passport_raw,pair_raw,plan_raw,extraction,p,as_of):
    policy_check(p);now=stamp(as_of);native=json.loads(native_raw);passport=json.loads(passport_raw);plan=json.loads(plan_raw)
    require(native.get('model_identity')==p['source_model_identity'],'collection_native_identity')
    require(native.get('evaluation_mode')=='prospective_shadow' and native.get('shadow_only') is True
        and native.get('decision_influence') is False and native.get('live_trading_allowed') is False,'collection_native_not_shadow')
    require(0< len(native['events'])<=p['max_snapshot_events'],'collection_event_limit')
    require(0< len(passport['events'])<=p['max_snapshot_events'],'collection_passport_event_limit')
    require(0 <= (now-stamp(native['generated_at_utc'])).total_seconds() <= p['max_source_model_age_seconds'],'collection_native_age')
    for key,raw in [('passport',passport_raw),('forecast_pair',pair_raw),('plan',plan_raw)]:
        require(hashlib.sha256(raw).hexdigest()==native['input_sha256'][key],'collection_exact_input_mismatch:'+key)
    require(passport['capture_generation_id']==native['capture_generation_id'],'collection_generation_mismatch')
    require(stamp(passport['generated_at_utc'])<=stamp(native['generated_at_utc']),'collection_passport_after_native')
    inputs,envelope=unpack(pair_raw,as_of);products={k:json.loads(raw) for k,raw in inputs.items()}
    stations={r['icao']:r for r in plan['stations'] if r['icao'] not in PAUSED_STATIONS}
    require(envelope['scope_sha256']==native_fingerprint(list(stations.values())),'collection_coordinate_scope')
    require((now-stamp(envelope['cycle_utc'])).total_seconds()<=p['max_forecast_cycle_age_hours']*3600,'collection_forecast_cycle_age')
    for kind,product in products.items():
        require(len(product['rows'])<=p['max_rows_per_product'],'collection_product_row_limit')
        seen=set()
        for row in product['rows']:
            key=row['station'],row['local_date'],row['model']
            require(key not in seen,'collection_duplicate_forecast_row');seen.add(key)
            require(row['station'] in stations,'collection_forecast_outside_scope')
            require(row['model'] in ({'gfs','icon','icon_eu'} if kind=='direct' else {'gfs','icon','icon_eu','ifs','aifs'}),'collection_forecast_model')
    features,rejected=extract_cases(observation_projection(passport),plan,extraction,
        dict(source_passport_sha256=hashlib.sha256(passport_raw).hexdigest()))
    indexed={}
    for row in features:
        key=row['station'],row['target_date'],row['event_slug'];require(key not in indexed,'collection_duplicate_observation_case');indexed[key]=row
    passport_events={}
    for row in passport['events']:
        key=row['icao'],row['local_date'],row['event_slug'];require(key not in passport_events,'collection_duplicate_passport_event');passport_events[key]=row
    seen=set()
    for row in native['events']:
        key=row['station'],row['local_date'],row['event_slug'];require(key not in seen,'collection_duplicate_native_event');seen.add(key)
        require(row['station'] in stations and row['timezone']==stations[row['station']]['tz'],'collection_native_station_timezone')
        require(key in passport_events,'collection_native_event_missing_in_passport')
    return dict(native=native,passport=passport,passport_events=passport_events,features=indexed,
        products=products,envelope=envelope,stations=stations,extraction_rejections=rejected)


def interpolate(points,at,step_hours):
    if at in points:return points[at]
    before=[t for t in points if t<at];after=[t for t in points if t>at]
    if not before or not after:return None
    lo,hi=max(before),min(after)
    if (hi-lo).total_seconds()>step_hours*3600+1e-6:return None
    fraction=(at-lo).total_seconds()/(hi-lo).total_seconds()
    return points[lo]+fraction*(points[hi]-points[lo])


def forecast_fields(row,product,kind,station,day,as_of,observation_at=None):
    now=stamp(as_of);cycle=stamp(product['cycle_utc']);completed=stamp(product['completed_at_utc']);zone=ZoneInfo(station['tz'])
    require(row['timezone']==station['tz'] and stamp(row['cycle_utc'])==cycle,'collection_forecast_row_identity')
    step=1 if kind=='direct' else 6;expected=expected_times(day,zone,step)
    points={};receipts=[]
    require(0<len(row['curve'])<=25,'collection_curve_point_limit')
    for point in row['curve']:
        valid,received=stamp(point['valid_at_utc']),stamp(point['received_at_utc']);value=number(point['temperature_c'])
        require(valid not in points,'collection_duplicate_forecast_point')
        require(valid in expected and valid>=cycle,'collection_forecast_point_grid')
        require(cycle<=received<=completed<=now,'collection_forecast_point_receipt')
        require(-90<=value<=65,'collection_forecast_temperature_range')
        points[valid]=value;receipts.append(received)
    require(stamp(row['available_at_utc'])==max(receipts),'collection_forecast_row_receipt')
    require(row.get('point_count')==len(points),'collection_forecast_point_count')
    require(abs(max(points.values())-number(row['sampled_tmax_c']))<1e-5,'collection_sampled_max_mismatch')
    advertised='hourly_day_complete' if kind=='direct' else 'sampling_day_complete'
    require(row.get(advertised)==(set(points)==expected),'collection_full_day_claim_mismatch')
    required={t for t in expected if t>=now};remaining={t:v for t,v in points.items() if t>=now}
    # This is exact coverage of remaining sampling timestamps, not a claim
    # that the continuous temperature curve up to local midnight is known.
    complete=bool(required) and set(remaining)==required
    result=dict(status='REMAINING_GRID_AVAILABLE' if complete else 'NO_REMAINING_GRID_POINTS' if not required else 'REMAINING_GRID_INCOMPLETE',
        product=kind,model=row['model'],sampling_hours=step,cycle_utc=cycle.isoformat(),
        available_at_utc=stamp(row['available_at_utc']).isoformat(),row_sha256=fingerprint(row),
        full_local_day_available=set(points)==expected,expected_remaining_points=len(required),remaining_points=len(remaining),
        missing_remaining_times_utc=[t.isoformat() for t in sorted(required-set(remaining))],
        remaining_sampled_max_c=None,remaining_sampled_peak_at_utc=None,temperature_at_observation_c=None,
        modeled_change_from_observation_to_remaining_peak_c=None,temperature_at_cutoff_c=None,
        interpolation='linear_between_same_product_grid_points_no_extrapolation')
    if not complete:return result
    peak=max(remaining.values());peak_at=min(t for t,v in remaining.items() if v==peak)
    result.update(remaining_sampled_max_c=peak,remaining_sampled_peak_at_utc=peak_at.isoformat(),
        temperature_at_cutoff_c=interpolate(points,now,step))
    if observation_at is not None:
        at=stamp(observation_at);require(at<=now,'collection_observation_after_cutoff')
        value=interpolate(points,at,step);result['temperature_at_observation_c']=value
        if value is not None:result['modeled_change_from_observation_to_remaining_peak_c']=peak-value
    return result


def market_view(event,station):
    contracts=[]
    for quote in event.get('market_ladder',[]):
        if quote.get('side')!='YES':continue
        require(quote.get('capture_generation_id')==event['capture_generation_id'],'collection_quote_generation')
        contracts.append(dict(side='YES',token_id=quote['token_id'],condition_id=quote['condition_id'],bucket_label=quote.get('bucket_label'),
            interval_c=canonical_interval(quote['bucket_interval_c'],event),quote=quote))
    return dict(station=event['icao'],local_date=event['local_date'],event_slug=event['event_slug'],timezone=station['tz'],
        contracts=contracts,contract_context=dict(market_unit=event.get('market_unit')))


def make_case(prepared,event,rule,p,identity,as_of):
    now=stamp(as_of);key=event['station'],event['local_date'],event['event_slug'];station=prepared['stations'][key[0]]
    require(event in current_events(prepared['native'],as_of),'collection_not_current_day')
    raw=rule['body_utf8'].encode();receipt=rule['receipt']
    require(hashlib.sha256(raw).hexdigest()==receipt['sha256'],'collection_rule_hash')
    require(stamp(receipt['request_started_at_utc'])<=stamp(receipt['received_at_utc'])<=now,'collection_rule_clock')
    require((now-stamp(receipt['received_at_utc'])).total_seconds()<=p['max_rule_age_seconds'],'collection_rule_age')
    gamma=json.loads(raw);view=market_view(prepared['passport_events'][key],station)
    role=source_role(gamma,view);finite_ladder(view,gamma)
    observation=prepared['features'].get(key)
    require(observation is not None,'collection_observation_record_absent')
    observation=dict(observation,feature_product_cohort='observations_only_v1')
    quality=observation['feature_quality'].get('wu',{});obs_at=None
    if quality.get('status')=='AVAILABLE_AS_RECORDED' and quality.get('current_within_research_age_limit') is True:
        candidate=quality['observed_at_utc']
        if 0 <= (now-stamp(candidate)).total_seconds()/60 <= p['max_current_observation_age_minutes']:obs_at=candidate
    forecasts=[]
    for kind,product in prepared['products'].items():
        for row in product['rows']:
            if (row['station'],row['local_date'])!=key[:2]:continue
            try:value=forecast_fields(row,product,kind,station,key[1],as_of,obs_at)
            except (ValueError,KeyError,TypeError) as exc:value=dict(status='INVALID_FORECAST_ROW',product=kind,model=row['model'],reason=str(exc),row_sha256=fingerprint(row))
            forecasts.append(value)
    available=[r for r in forecasts if r['status']=='REMAINING_GRID_AVAILABLE']
    native_contracts={c['token_id']:c for c in event.get('contracts',[]) if c['side']=='YES'}
    if event['status']=='forecast_probability_available':
        require(set(native_contracts)=={c['token_id'] for c in view['contracts']},'collection_native_token_set')
    original_event=prepared['passport_events'][key]
    baseline={(r.get('bucket_label'),fingerprint(r.get('interval_c'))):r.get('probability')
        for r in (original_event.get('probability_surface') or {}).get('rows',[])}
    contracts=[]
    for contract in view['contracts']:
        original=native_contracts.get(contract['token_id']);item={k:contract[k] for k in ['token_id','condition_id','bucket_label','interval_c']}
        if original:
            require(original['condition_id']==item['condition_id'] and original['interval_c']==item['interval_c'],'collection_native_contract_mismatch')
            item.update(native_probabilities=original['probabilities'],saved_current_probability=original.get('baseline_probability'))
        else:
            probability=baseline.get((contract['bucket_label'],fingerprint(contract['quote']['bucket_interval_c'])))
            if probability is not None:
                probability=number(probability);require(0<=probability<=1,'collection_current_probability_invalid')
            item.update(native_probabilities=None,saved_current_probability=probability)
        contracts.append(item)
    return dict(schema_version='native_intraday_input_case_v1',id=case_id(identity,event,as_of,p),collector_identity=identity,
        station=key[0],local_date=key[1],event_slug=key[2],timezone=station['tz'],phase=phase(event,as_of,p),
        feature_cutoff_utc=as_of,capture_generation_id=prepared['native']['capture_generation_id'],
        source_role=role,primary_rule_receipt=receipt,forecast_pair_id=prepared['envelope']['pair_id'],
        observation=observation,wu_current_fresh_at_case_cutoff=obs_at is not None,
        forecast_inputs=forecasts,remaining_grid_products=len(available),
        observation_anchored_products=sum(r.get('temperature_at_observation_c') is not None for r in available),
        native_full_day_status=event['status'],native_unavailable_reason=event.get('reason'),contracts=contracts,
        market_closed_at_capture=gamma.get('closed'),
        shadow_only=True,decision_influence=False,economic_eligible=False,predictions={},outcome=None,
        labels_must_be_stored_separately=True)
