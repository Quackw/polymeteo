"""Bind frozen hourly probabilities to common fresh quotes and paper execution.

The v2 selector's free_v2 field is an explicit adapter slot, never a claim
that a native full-day forecast existed. No model probability is recomputed.
"""
from copy import deepcopy
from zoneinfo import ZoneInfo

from core.active_station_scope_v1 import PAUSED_STATIONS
from core.free_market_model_v2 import canonical_interval,fingerprint,number,utc
from core.free_metar_outcome_score_v1 import VARIANTS,BASELINES,validate_prediction
from core.free_paper_strategies_v2 import policy_check as execution_check,select as execute_select,closeout,require
from core.native_outcome_score_v1 import label_for_case
from core.weather_primary_rule_v3 import source_role

MODELS=VARIANTS+BASELINES


def policy_check(p):
    require(p['schema_version']=='free_metar_paper_policy_v1','hourly_paper_policy_schema')
    require(p['shadow_only'] is True and all(p[k] is False for k in ['live_trading_allowed','decision_influence','paid_api_allowed']),'hourly_paper_not_shadow')
    require(tuple(p['models'])==MODELS and p['strategies']==['exact_yes','adjacent_basket'],'hourly_paper_cohorts_changed')
    require(p['max_forecast_age_seconds']==3600 and p['max_quote_packet_age_seconds']==180,'hourly_paper_clock_policy')
    require(p['max_new_events_per_run']==4 and p['max_stored_decisions']==60000,'hourly_paper_work_bounds')
    execution_check(p['execution'])


def quote_views(native,passport,p,at):
    require(native['model_identity']==p['source_native_identity'],'hourly_paper_native_identity')
    require(native['evaluation_mode']=='prospective_shadow' and native['shadow_only'] is True
        and native['decision_influence'] is False and native['live_trading_allowed'] is False,'hourly_paper_native_mode')
    require(native['capture_generation_id']==passport['capture_generation_id'],'hourly_paper_quote_generation')
    require(utc(passport['generated_at_utc'])<=utc(native['generated_at_utc'])<=utc(at),'hourly_paper_packet_clock')
    require(0<=(utc(at)-utc(native['generated_at_utc'])).total_seconds()<=p['max_quote_packet_age_seconds'],'hourly_paper_packet_stale')
    result={}
    for event in passport['events']:
        require(event['capture_generation_id']==passport['capture_generation_id'],'hourly_paper_event_generation')
        station=event['icao']
        if station in PAUSED_STATIONS or station=='HKO':continue
        key=(station,event['local_date'],event['event_slug']);require(key not in result,'hourly_paper_duplicate_event')
        contracts=[]
        for quote in event.get('market_ladder',[]):
            if quote.get('side')!='YES':continue
            require(quote['capture_generation_id']==passport['capture_generation_id'],'hourly_paper_contract_generation')
            if quote.get('received_at_utc') is not None:
                require(utc(quote['received_at_utc'])<=utc(passport['generated_at_utc']),'hourly_paper_quote_after_packet')
            contracts.append(dict(side='YES',token_id=quote['token_id'],condition_id=quote['condition_id'],
                bucket_label=quote.get('bucket_label'),interval_c=canonical_interval(quote['bucket_interval_c'],event),quote=quote))
        result[key]=dict(station=station,local_date=event['local_date'],event_slug=event['event_slug'],
            capture_generation_id=passport['capture_generation_id'],contract_context=dict(market_unit=event.get('market_unit')),
            contracts=contracts)
    return result


def select(row,quote_view,gamma,model,strategy,at,p):
    policy_check(p);r=validate_prediction(row['prediction']);now=utc(at)
    require(model in MODELS,'hourly_paper_unknown_model')
    require(r['station'] not in PAUSED_STATIONS and r['station']!='HKO','hourly_paper_outside_scope')
    require(0<=(now-utc(r['decision_at_utc'])).total_seconds()<=p['max_forecast_age_seconds'],'hourly_paper_forecast_stale_or_future')
    require(now.astimezone(ZoneInfo(r['timezone'])).date().isoformat()==r['local_date'],'hourly_paper_not_current_day')
    require(all(quote_view[k]==r[k] for k in ['station','local_date','event_slug']),'hourly_paper_event_binding')
    view=deepcopy(quote_view);view.update(timezone=r['timezone'],status='forecast_probability_available')
    role=source_role(gamma,view)
    for key in ['primary_source_family','primary_source_url','full_event_rule_sha256']:
        require(role[key]==r['source_role'][key],'hourly_paper_resolution_rule_changed')
    original={c['token_id']:c for c in r['contracts']}
    require(len(view['contracts'])==len(original) and {c['token_id'] for c in view['contracts']}==set(original),'hourly_paper_roster_changed')
    for c in view['contracts']:
        saved=original[c['token_id']]
        require(c['condition_id']==saved['condition_id'] and c['interval_c']==saved['interval_c']
            and c['quote']['market_slug']==saved['market_slug'],'hourly_paper_contract_changed')
        value=(saved['probabilities'].get(model) if model in VARIANTS else
            saved.get('native_full_probability' if model=='saved_native_full' else 'saved_current_probability'))
        require(value is not None,'hourly_paper_probability_unavailable')
        c['probabilities']={'full':number(value)};c['baseline_probability']=None
    # Only the already validated description adapter can derive this URL.
    # Raw Gamma is retained separately and never replaced in the journal.
    normalized=dict(gamma,resolutionSource=role['primary_source_url']) if role.get('description_only_adapter') else gamma
    choice=execute_select(view,normalized,'free_v2',strategy,now,p['execution'])
    choice.update(model=model,cohort=model+'/'+strategy,source_role=role,
        forecast_case_id=row['id'],forecast_prediction_id=r['id'],forecast_at_utc=r['decision_at_utc'],
        forecast_generation_id=r['capture_generation_id'],baseline_at_utc=r['native_generated_at_utc'],
        forecast_age_seconds=(now-utc(r['decision_at_utc'])).total_seconds(),
        adapter=dict(probability_slot='free_v2/full',bound_probability_model=model,
            native_full_day_status=r['native_full_day_status'],description_url_derived=bool(role.get('description_only_adapter'))))
    return choice


def settlement(position,row,final,gamma,received_at):
    r=validate_prediction(row['prediction'])
    require(position['forecast_case_id']==row['id'] and position['forecast_prediction_id']==r['id'],'hourly_paper_closeout_forecast_binding')
    require(all(position[k]==r[k] for k in ['station','local_date','event_slug']),'hourly_paper_closeout_event_binding')
    require({c['token_id'] for c in r['contracts']}==set(final['yes_tokens']),'hourly_paper_closeout_ladder_changed')
    truth=[]
    for c in r['contracts']:
        truth.append(label_for_case(dict(station=r['station'],local_date=r['local_date'],event_slug=r['event_slug'],
            decision_at_utc=position['attempt_completed_at_utc'],condition_id=c['condition_id'],token_id=c['token_id'],side='YES',
            quote=dict(market_slug=c['market_slug']),decision_influence=False),final,received_at))
    require(sum(truth)==1,'hourly_paper_closeout_winner_count')
    result=closeout(position,gamma,received_at)
    result.update(outcome_signature=final['outcome_signature'],raw_gamma_sha256=final['raw_gamma_sha256'],
        label_known_by_utc=final['label_known_by_utc'],final_receipt=final['receipt'])
    return result
