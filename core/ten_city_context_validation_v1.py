"""Offline, chronological weather-context experiment; no production consumer."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, time
from math import isfinite
from statistics import mean
from zoneinfo import ZoneInfo

from core.five_city_error_score_v1 import mean_max
from core.heating_weather_inputs_v1 import normalize, clock, active_city_health

ZONES = {'WSSS':'Asia/Singapore','EFHK':'Europe/Helsinki','EHAM':'Europe/Amsterdam',
         'LTFM':'Europe/Istanbul','HKO':'Asia/Hong_Kong','KAUS':'America/Chicago',
         'KHOU':'America/Chicago','KORD':'America/Chicago','KSEA':'America/Los_Angeles',
         'KATL':'America/New_York'}
MIN_TRAIN_DAYS = 7  # Screening floor only, not proof of sufficient statistical power.
GROUPS = {'wind': ('wind_speed_knots',), 'cloud': ('cloud_cover_category',),
          'moisture': ('dewpoint_c',), 'phenomena': ('phenomena',)}


def finite(v):
    return isinstance(v, (int,float)) and not isinstance(v,bool) and isfinite(v)


def label_for(p, station, day, as_of):
    p = p or {}
    end = datetime.combine(datetime.fromisoformat(day).date()+timedelta(days=1),time(),ZoneInfo(ZONES[station]))
    if not (p.get('status')=='PROVEN' and p.get('source_finalized') is True
            and p.get('station_aligned') is True and p.get('date_aligned') is True
            and p.get('station')==station and p.get('market_date')==day
            and p.get('settlement_source_identity_status')=='PROVEN'):
        return None
    at=clock(p.get('collected_at_utc')); sha=p.get('source_payload_sha256','')
    if not (at and end<=at<=clock(as_of) and finite(p.get('official_daily_max_c'))
            and -90<=p['official_daily_max_c']<=65 and len(sha)==64
            and all(c in '0123456789abcdef' for c in sha) and p.get('source_url')
            and (p.get('official_source_family') or p.get('source_kind'))):
        return None
    return dict(value_c=p['official_daily_max_c'],known_at=at.isoformat(),
                family=p.get('official_source_family') or p['source_kind'],sha256=sha,
                first_max_observed_at=(p.get('source_detail') or {}).get('first_daily_max_observation_utc'),
                authority='saved_finalized_station_passport_not_independent_market_payout')


def prepare(case, labels, as_of):
    s=case['station'];day=case['day'];cutoff=clock(case['cutoff'])
    r={k:case.get(k) for k in ('station','day','cutoff','ready','mode','source_sha256','source_run_id')}
    r['target_family_at_cutoff']=case.get('target_family_at_cutoff')
    r.update(status='MODEL_UNAVAILABLE',label=label_for(labels.get(s+'|'+day),s,day,as_of))
    m=case.get('model')
    if not m:return r
    obs=m['observation_used']; ready=clock(case.get('ready'))
    end=datetime.combine(datetime.fromisoformat(day).date()+timedelta(days=1),time(),ZoneInfo(ZONES[s]))
    observed=clock(obs.get('current_observed_at_utc'));received=clock(obs.get('current_available_at_utc'))
    high_at=clock(obs.get('sampled_high_water_received_at_utc'))
    if not (cutoff and observed and received and high_at and observed<=received<=cutoff
            and high_at<=cutoff and obs.get('station')==s and obs.get('local_date')==day
            and cutoff.astimezone(ZoneInfo(ZONES[s])).date().isoformat()==day
            and clock(m.get('evaluation_cutoff_utc'))==cutoff
            and m.get('forecast_inputs') and all(clock(f.get('available_at_utc')) and
                clock(f['available_at_utc'])<=cutoff for f in m['forecast_inputs'])):
        r['status']='INPUT_CLOCK_OR_IDENTITY_REJECTED';return r
    r['cohort']='FORWARD' if case.get('mode')=='FORWARD_SHADOW_NO_ENTRY' else 'HISTORICAL_REPLAY'
    if r['cohort']=='FORWARD' and not (ready and cutoff<=ready<end):
        r['status']='LATE_OR_INVALID_READY';return r
    r['baseline_c']=mean_max(m,'observed_max_plus_remaining')
    r['current_bias_c']=mean_max(m,'decayed_current_bias')
    r['known_high_c']=obs['sampled_high_water_c'];r['known_current_c']=obs['current_c']
    r['hours_remaining']=(end-cutoff).total_seconds()/3600
    r['local_hour']=cutoff.astimezone(ZoneInfo(ZONES[s])).hour
    r['observation_family']=obs.get('observation_family')
    r['expected_sampled_remaining_gain_c']=r['baseline_c']-r['known_high_c']
    w=case.get('original',{}).get('existing_model_weather') or {}
    # Recheck original clocks at the historical cutoff; do not use today's context.
    stored=(w.get('heating_inputs') or {}).get('fields',{})
    additional=[]
    for name,f in stored.items():
        if f.get('status')=='FRESH':
            additional.append({'station':f.get('station'),'observation_utc':f.get('observed_at_utc'),
                'received_at_utc':f.get('received_at_utc'),'source':f.get('source'),name:f.get('value')})
    h=normalize(w.get('current_observation'),w.get('aviation_context'),s,case['cutoff'],additional=additional)
    r['weather_fields']=h['fields'];r['weather_values']=h['usable_values']
    r['complete_context']=all(h['fields'][k]['status']=='FRESH' for ks in GROUPS.values() for k in ks)
    r['status']='SCORED' if r['label'] else 'WAITING_FINAL_LABEL'
    if r['label']:
        y=r['label']['value_c']
        r['baseline_abs_error_c']=abs(r['baseline_c']-y)
        r['current_bias_abs_error_c']=abs(r['current_bias_c']-y)
        # Signed source gap is not clamped into physical heating.
        r['final_source_minus_sampled_high_c']=y-r['known_high_c']
    return r


def features(r, groups):
    v=r['weather_values']
    x=[r['local_hour']/24, r['expected_sampled_remaining_gain_c']/5,
       (r['known_high_c']-r['known_current_c'])/5]
    if 'wind' in groups:x += [v['wind_speed_knots']/20]
    if 'cloud' in groups:
        # Nominal categories: do not equate high overcast to surface solar flux.
        x += [float(v['cloud_cover_category']==k) for k in ('CLR','FEW','SCT','BKN','OVC','VV')]
    if 'moisture' in groups:x += [(r['known_current_c']-v['dewpoint_c'])/10]
    if 'phenomena' in groups:x += [float(bool(v['phenomena']))]
    return x


def training_for(rows, target):
    return [r for r in rows if r.get('status')=='SCORED' and r.get('complete_context')
            and r['station']==target['station'] and r['day']<target['day']
            and r.get('observation_family')==target.get('observation_family')
            and target.get('target_family_at_cutoff') is not None
            and r['label']['family']==target['target_family_at_cutoff']
            and clock(r['label']['known_at'])<=clock(target['cutoff'])]


def candidate_predictions(rows,target):
    train=training_for(rows,target)
    if len({r['day'] for r in train})<MIN_TRAIN_DAYS:return None
    variants={'matched_baseline':[], 'all_context':list(GROUPS)}
    variants.update({'without_'+g:[k for k in GROUPS if k!=g] for g in GROUPS})
    results={}
    for variant,groups in variants.items():
        x=features(target,groups)
        # One nearest control per historical day; polling density cannot add votes.
        days=defaultdict(list)
        for r in train:
            d=sum((a-b)**2 for a,b in zip(x,features(r,groups)))
            days[r['day']].append((d,r))
        chosen=[min(rr,key=lambda p:(p[0],p[1]['cutoff']))[1] for rr in days.values()]
        correction=mean(r['label']['value_c']-r['baseline_c'] for r in chosen)
        results[variant]=target['baseline_c']+max(-2.,min(2.,correction))
    return results


def evaluate(payload):
    rows=[prepare(c,payload['labels'],payload['exported_at_utc']) for c in payload['cases']]
    # Defensive duplicate control rejection independent of input order.
    seen=set()
    for r in rows:
        key=(r['station'],r['day'],clock(r['cutoff']).astimezone(ZoneInfo(ZONES[r['station']])).hour)
        if key in seen:raise ValueError('DUPLICATE_STATION_DAY_HOUR')
        seen.add(key)
    paired=[]
    for r in rows:
        if r['status']=='SCORED' and r['complete_context']:
            p=candidate_predictions(rows,r)
            if p:
                r['context_predictions']=p
                r['context_abs_errors']={k:abs(v-r['label']['value_c']) for k,v in p.items()}
                paired.append(r)
    days=[]
    groups=defaultdict(list)
    for r in rows:
        if r['status']=='SCORED':groups[(r['station'],r['day'],r['cohort'])].append(r)
    for (s,d,c),rr in groups.items():
        days.append(dict(station=s,day=d,cohort=c,hourly_controls=len(rr),
            baseline_mae_c=mean(r['baseline_abs_error_c'] for r in rr),
            current_bias_mae_c=mean(r['current_bias_abs_error_c'] for r in rr),
            before_last_six_hours_controls=sum(r['hours_remaining']>6 for r in rr),
            context_complete_controls=sum(r['complete_context'] for r in rr),
            before_peak_controls=sum(bool(clock(r['label'].get('first_max_observed_at')) and clock(r['cutoff'])<clock(r['label']['first_max_observed_at'])) for r in rr),
            before_peak_baseline_mae_c=mean(r['baseline_abs_error_c'] for r in rr if clock(r['label'].get('first_max_observed_at')) and clock(r['cutoff'])<clock(r['label']['first_max_observed_at'])) if any(clock(r['label'].get('first_max_observed_at')) and clock(r['cutoff'])<clock(r['label']['first_max_observed_at']) for r in rr) else None))
    cities=[]
    for s in ZONES:
        rr=[r for r in rows if r['station']==s]; scored=[r for r in rr if r['status']=='SCORED']
        pp=[r for r in paired if r['station']==s]
        cities.append(dict(station=s,controls=len(rr),finalized_days=len({r['day'] for r in scored}),
            complete_context_controls=sum(r.get('complete_context',False) for r in rr),
            evaluated_context_controls=len(pp),status='NO_MATCHED_PILOT_HISTORY' if not rr else
                'EXPLORATORY_ONLY' if pp else 'INSUFFICIENT_PRIOR_FINALIZED_CONTEXT_DAYS',
            source_benefit_proven=False))
    return dict(schema_version='ten_city_context_validation_v1',as_of=payload['exported_at_utc'],
        source_runs=payload['source_runs'],status_counts=dict(Counter(r['status'] for r in rows)),
        cities=cities,day_scores=days,cases=rows,
        current_delivery=active_city_health(payload['current_events'],payload['passport_generated_at_utc']),
        minimum_training_days=MIN_TRAIN_DAYS,context_candidate_evaluated=len(paired),
        limitations=['Hourly controls, equal day comparisons; no random train/test split.',
            'Historical replay separated; outcome passports not independently refetched.',
            'Remaining physical heating differs from signed final-source minus sampled-high gap.',
            'Weather candidate is offline retrospective research, not frozen forward predictions.',
            'First maximum time is a saved source observation, not proof of physical peak or market lead.',
            'No market execution, probability calibration or profitability validation.'],
        decision_influence=False,orders_sent=False,promotion_allowed=False)
