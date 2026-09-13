"""Weather error and probability loss, never trade PnL. Keep target provenance explicit."""
from datetime import datetime,timedelta,time
from zoneinfo import ZoneInfo
import math
from core.free_market_model_v2 import utc
from core.free_metar_final_max_v2 import maximum_nodes
ZONES={'WSSS':'Asia/Singapore','EFHK':'Europe/Helsinki','EHAM':'Europe/Amsterdam','LTFM':'Europe/Istanbul','HKO':'Asia/Hong_Kong'}

def finite(x):return isinstance(x,(float,int)) and not isinstance(x,bool) and math.isfinite(x)
def mean_max(model,variant):
    high=model['observation_used']['sampled_high_water_c'];total=0.
    cc=model['components'][variant]
    assert abs(sum(c['weight'] for c in cc)-1)<1e-8
    for c in cc:
        nodes,_=maximum_nodes(high,c['raw_remaining_peak_c']+c['applied_bias_c'],c['sigma_c'])
        total+=c['weight']*sum(v*w for v,w in nodes)
    return total

def exact_label(passport,station,day,at):
    p=passport or {}
    if not (p.get('status')=='PROVEN' and p.get('source_finalized') is True and p.get('station_aligned') is True
            and p.get('date_aligned') is True and p.get('station')==station and p.get('market_date')==day
            and p.get('settlement_source_identity_status')=='PROVEN'):
        return None,'WAITING_FINAL_STATION_TEMPERATURE'
    try:
        value=p['official_daily_max_c'];collected=utc(p['collected_at_utc']);clock=utc(at)
        end=datetime.combine(datetime.fromisoformat(day).date()+timedelta(days=1),time(),ZoneInfo(ZONES[station]))
        assert finite(value) and -90<=value<=65 and end<=collected<=clock
        h=p['source_payload_sha256'];assert len(h)==64 and all(c in '0123456789abcdef' for c in h)
        assert p.get('source_url')
    except (KeyError,ValueError,TypeError,AssertionError):return None,'FINAL_TEMPERATURE_PROOF_OR_CLOCK_INVALID'
    return dict(value_c=value,known_by_utc=collected.isoformat(),source_family=p.get('official_source_family'),
        source_payload_sha256=h,source_url=p['source_url'],authority='existing_finalized_station_passport_not_raw_refetched',
        initial_market_publication_proven=False),None

def losses(values,winner):
    assert len(values)>1 and all(finite(v) and 0<=v<=1 for v in values) and abs(sum(values)-1)<1e-7
    assert 0<=winner<len(values)
    cumulative=0.;rps=0.
    for i,v in enumerate(values[:-1]):cumulative+=v;rps+=(cumulative-int(winner<=i))**2
    return dict(multiclass_brier=sum((v-int(i==winner))**2 for i,v in enumerate(values)),
        log_loss=-math.log(max(values[winner],1e-15)),rps=rps/(len(values)-1))

def evaluate(case,passport,final,observations,at):
    row=case['row'];station=row['station'];day=row['local_date'];cutoff=utc(case['cutoff']);model=row.get('model_response')
    result=dict(station=station,day=day,cohort=case['mode'],source_cutoff=case['cutoff'],model_ready=case['ready'],
        status='MODEL_UNAVAILABLE',reason=row.get('reason'),probability_losses={},temperature_errors={},
        final_source_minus_known_high_c=None,observed_additional_high_water_c=None,
        exact_temperature=None,independent_day=station+'|'+day,actual_orders_sent=False,profit_proven=False)
    if not model:return result
    end=datetime.combine(datetime.fromisoformat(day).date()+timedelta(days=1),time(),ZoneInfo(ZONES[station]))
    if case['mode']=='FORWARD_SHADOW_NO_ENTRY' and utc(case['ready'])>=end:
        result.update(status='LATE_MODEL_READY',reason='prediction_ready_after_local_day_end');return result
    obs=model['observation_used'];high=obs['sampled_high_water_c']
    later=[p['temperature_c'] for p in observations if p['station']==station and p['day']==day and utc(p['observed'])>cutoff and utc(p['received'])<=utc(at)]
    result.update(status='WAITING_TARGETS',observed_additional_high_water_c=max(0,max(later)-high) if later else None,
        future_observation_points=len(later),observation_target_is_partial=True,
        known_high_c=high,known_current_c=obs['current_c'],expected_max_c={v:mean_max(model,v) for v in model['components']})
    label,reason=exact_label(passport,station,day,at);result['exact_label_status']=reason or 'FINAL_PASSPORT_AVAILABLE'
    if final:
        try:
            assert final['local_date']==day and final['event_slug']==row['event_slug']
            tokens=[c['token_id'] for c in model['contracts']];assert set(tokens)==set(final['yes_tokens'])
            winner=tokens.index(final['winning_yes_token']);closed=utc(final['token_outcomes'][tokens[winner]]['market_closed_at_utc'])
            assert cutoff<closed<=utc(final['label_known_by_utc'])<=utc(at)
            if case['mode']=='FORWARD_SHADOW_NO_ENTRY':assert utc(case['ready'])<closed
            result['probability_losses']={variant:{gap:losses(v,winner) for gap,v in vectors.items()} for variant,vectors in model['probability_vectors'].items()}
            result.update(market_label_status='GAMMA_FINAL_REPORTED',market_outcome_signature=final['outcome_signature'])
            interval=model['contracts'][winner]['interval_c']
            if label and not ((interval['low'] is None or label['value_c']>=interval['low']) and (interval['high'] is None or label['value_c']<interval['high'])):
                label=None;result['exact_label_status']='TEMPERATURE_AND_MARKET_OUTCOME_CONFLICT'
        except (KeyError,ValueError,TypeError,AssertionError):result['market_label_status']='MARKET_LABEL_IDENTITY_OR_CHRONOLOGY_REJECTED'
    else:result['market_label_status']='WAITING_MARKET_FINAL'
    if label:
        result['exact_temperature']=label
        result['final_source_minus_known_high_c']=label['value_c']-high
        result['temperature_errors']={k:dict(signed_error_c=v-label['value_c'],absolute_error_c=abs(v-label['value_c'])) for k,v in result['expected_max_c'].items()}
    if result['temperature_errors'] or result['probability_losses']:result['status']='PARTIALLY_SCORED' if not(result['temperature_errors'] and result['probability_losses']) else 'SCORED'
    return result
