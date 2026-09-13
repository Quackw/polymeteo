"""Current-bucket NO hypothesis. Non-monetary observations, no order consumer."""
from datetime import datetime
import math
from zoneinfo import ZoneInfo

ZONES={'WSSS':'Asia/Singapore','EFHK':'Europe/Helsinki','EHAM':'Europe/Amsterdam',
       'LTFM':'Europe/Istanbul','HKO':'Asia/Hong_Kong','KAUS':'America/Chicago',
       'KHOU':'America/Chicago','KORD':'America/Chicago','KSEA':'America/Los_Angeles','KATL':'America/New_York'}
POLICY={'version':'final_bucket_current_no_shadow_v1','max_snapshot_age_s':180,
        'max_weather_age_s':1800,'fee_scenario_rate':.05,'min_net_edge_per_share':.08,
        'max_hypothetical_cost_usd':5.,'probability_stress_pp':.10,
        'actual_orders_sent':False,'decision_influence':False,'financial_positions_created':False}


def clock(v):
    try:
        t=datetime.fromisoformat(str(v).replace('Z','+00:00'))
        return t if t.tzinfo else None
    except ValueError:return None


def number(v):
    return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)


def fresh(v,at,limit):
    t=clock(v)
    return bool(t and 0<=(at-t).total_seconds()<=limit)


def fill(levels,shares,buy):
    if not isinstance(levels,list):return None
    if any(not isinstance(x,dict) or not number(x.get('price')) or not number(x.get('size'))
           or not 0<x['price']<1 or x['size']<=0 for x in levels):return None
    left=shares;gross=fee=0.
    for x in sorted(levels,key=lambda x:x['price'],reverse=not buy):
        n=min(left,x['size']);gross+=n*x['price']
        fee+=round(n*POLICY['fee_scenario_rate']*x['price']*(1-x['price']),5)
        left-=n
        if left<=1e-9:break
    return dict(shares_filled=shares-left,full=left<=1e-9,gross_usd=gross,scenario_fee_usd=fee,
                net_usd=gross+fee if buy else gross-fee)


def evaluate_event(e,at,active):
    s=e.get('icao');r=dict(station=s,day=e.get('local_date'),event_slug=e.get('event_slug'),
        evaluated_at_utc=at.isoformat(),status='BLOCKED',reason=None,side='NO',
        decision_influence=False,financial_position_created=False,calibration_validated=False)
    def reject(reason):r['reason']=reason;return r
    if s not in active or s not in ZONES:return reject('OUTSIDE_ACTIVE_SCOPE')
    if e.get('local_date')!=at.astimezone(ZoneInfo(ZONES[s])).date().isoformat():return reject('NOT_CURRENT_LOCAL_DAY')
    if not fresh(e.get('captured_at_utc'),at,POLICY['max_snapshot_age_s']):return reject('STALE_EVENT')
    if e.get('source_missing'):return reject('UPSTREAM_SOURCE_GATE')
    h=(e.get('weather') or {}).get('heating_inputs') or {};t=h.get('fields',{}).get('temperature_c',{})
    if not (t.get('status')=='FRESH' and t.get('station')==s and number(t.get('value'))
            and fresh(t.get('observed_at_utc'),at,POLICY['max_weather_age_s'])
            and clock(t.get('received_at_utc')) and clock(t['observed_at_utc'])<=clock(t['received_at_utc'])<=at):
        return reject('TEMPERATURE_NOT_FRESH_SAME_STATION')
    f=e.get('final_bucket_probabilities') or {}
    if f.get('probability_target')!='FINAL_BUCKET':return reject('NEXT_REACHED_IS_NOT_FINAL_BUCKET')
    rows=f.get('rows') or []
    if f.get('status')!='AVAILABLE_RESEARCH' or not rows:return reject('FINAL_DISTRIBUTION_UNAVAILABLE')
    if any(not number(x.get('yes_probability')) or not 0<=x['yes_probability']<=1 for x in rows):return reject('INVALID_PROBABILITY')
    if abs(sum(x['yes_probability'] for x in rows)-1)>.001:return reject('INVALID_PROBABILITY_MASS')
    b=(e.get('ladder_roles') or {}).get('current_no') or {}
    if not (b.get('side')=='NO' and b.get('event_slug')==e.get('event_slug')
            and b.get('capture_generation_id')==e.get('capture_generation_id') and b.get('token_id')
            and b.get('condition_id') and b.get('fetch_status')=='ok'):
        return reject('NO_BOOK_IDENTITY_MISSING')
    if not fresh(b.get('received_at_utc'),at,180):return reject('STALE_NO_BOOK')
    selected=[x for x in rows if x.get('bucket_label')==b.get('bucket_label')]
    if len(selected)!=1 or selected[0].get('interval_c')!=b.get('bucket_interval_c'):
        return reject('NATIVE_BUCKET_INTERVAL_MISMATCH')
    if e.get('market_unit') not in ('C','F'):return reject('MARKET_UNIT_UNKNOWN')
    q=selected[0];p=1-q['yes_probability']
    if not number(q.get('no_probability')) or abs(q['no_probability']-p)>1e-8:return reject('NO_NOT_COMPLEMENT_OF_FINAL_YES')
    size=b.get('order_min_size')
    if not number(size) or size<=0:return reject('MINIMUM_ORDER_SIZE_UNKNOWN')
    # Minimum-size hypothesis only; never increase a real portfolio's budget.
    entry=fill(b.get('asks_top'),size,True);exit_now=fill(b.get('bids_top'),size,False)
    if not entry or not entry['full']:return reject('INSUFFICIENT_ASK_DEPTH')
    if entry['net_usd']>POLICY['max_hypothetical_cost_usd']:return reject('MINIMUM_ORDER_OVER_SCENARIO_CAP')
    ev=p*size-entry['net_usd'];edge=ev/size
    r.update(bucket_label=b['bucket_label'],market_unit=e['market_unit'],interval_c=q['interval_c'],
        token_id=b['token_id'],condition_id=b['condition_id'],capture_generation_id=e['capture_generation_id'],
        probability_target='FINAL_BUCKET',model_no_probability=p,entry=entry,exit_now=exit_now,
        minimum_order_size=size,net_model_edge_per_share=edge,model_expected_net_usd=ev,
        stress_expected_net_usd=max(0,p-POLICY['probability_stress_pp'])*size-entry['net_usd'],
        observation_time=t['observed_at_utc'],observation_received_time=t['received_at_utc'],
        temperature_c=t['value'],book_received_time=b['received_at_utc'],
        source=h.get('fields',{}).get('temperature_c',{}).get('source'),
        fee_status='SCENARIO_NOT_VERIFIED_MARKET_FEE',
        if_already_held='EXIT_BOOK_UNAVAILABLE' if not exit_now or not exit_now['full'] else
          ('EXIT_REVIEW' if exit_now['net_usd']>=p*size else 'HOLD_REVIEW'),
        take_profit_25_percent_rule=False)
    r['status']='SHADOW_CANDIDATE' if edge>=POLICY['min_net_edge_per_share'] else 'NO_PRICE_EDGE'
    r['reason']='UNCALIBRATED_MODEL_NON_MONETARY_ONLY'
    return r


def evaluate(snapshot,scope,at):
    events=snapshot.get('events') or [];events=list(events.values()) if isinstance(events,dict) else events
    active=scope.get('active_stations',[])
    if scope.get('live_orders_allowed') is not False:raise ValueError('SHADOW_SCOPE_REQUIRED')
    rows=[evaluate_event(e,at,active) for e in events if e.get('icao') in active]
    return dict(schema_version=POLICY['version'],generated_at_utc=at.isoformat(),policy=POLICY,
                rows=rows,active_stations=active,actual_orders_sent=False,decision_influence=False,
                financial_positions_created=False,profit_proven=False)
