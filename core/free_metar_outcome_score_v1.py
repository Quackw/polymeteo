"""Proper, paired scores for immutable hourly probability ladders."""
from collections import Counter,defaultdict
from itertools import combinations
import math

from core.free_market_model_v2 import fingerprint,number,utc
from core.native_outcome_score_v1 import label_for_case,require

VARIANTS=('observed_max_plus_remaining','decayed_current_bias','noaa_only','dwd_only')
BASELINES=('saved_native_full','saved_current_model')
LOSSES=('multiclass_brier','log_loss','ranked_probability_score','mean_binary_brier')


def policy_check(p):
    require(p['schema_version']=='free_metar_outcome_policy_v1','hourly_score_policy_schema')
    require(p['shadow_only'] is True and all(p[k] is False for k in ['decision_influence','live_trading_allowed','paid_api_allowed']),'hourly_score_not_shadow')
    require(tuple(p['variants'])==VARIANTS and p['log_probability_floor']==1e-12,'hourly_score_recipe_changed')
    require(0<p['max_http_requests']<=4 and 0<p['max_database_mib']<=256,'hourly_score_limits')


def validate_prediction(prediction):
    r=prediction
    require(r['schema_version']=='free_metar_intraday_prediction_v1','hourly_prediction_schema')
    require(r['shadow_only'] is True and all(r[k] is False for k in ['decision_influence','actual_orders_sent','economic_eligible','paid_api_used']),'hourly_prediction_not_shadow')
    require(r['outcome'] is None,'hourly_prediction_has_future_outcome')
    require(utc(r['native_generated_at_utc'])<=utc(r['decision_at_utc']),'hourly_baseline_future')
    require(utc(r['observation']['current_available_at_utc'])<=utc(r['decision_at_utc']),'hourly_observation_future')
    require(utc(r['primary_rule_receipt']['received_at_utc'])<=utc(r['decision_at_utc']),'hourly_rule_future')
    contracts=r['contracts'];require(2<=len(contracts)<=128,'hourly_contract_roster_size')
    tokens=[c['token_id'] for c in contracts];conditions=[c['condition_id'] for c in contracts]
    require(len(set(tokens))==len(tokens) and len(set(conditions))==len(conditions),'hourly_duplicate_contract')
    require(all(c['side']=='YES' for c in contracts),'hourly_non_yes_contract')
    variants=set(r['distributions']);require(variants and variants<=set(VARIANTS),'hourly_variant_set_changed')
    for c in contracts:
        require(set(c['probabilities'])==variants,'hourly_incoherent_variant_ladder')
        for value in c['probabilities'].values():require(0<=number(value)<=1,'hourly_probability_out_of_range')
    return r


def case_losses(row,event,at,p):
    r=validate_prediction(row['prediction'])
    contracts=sorted(r['contracts'],key=lambda c:-math.inf if c['interval_c']['low'] is None else number(c['interval_c']['low']))
    require({c['token_id'] for c in contracts}==set(event['yes_tokens']),'hourly_outcome_ladder_mismatch')
    intervals=[c['interval_c'] for c in contracts]
    require(intervals[0]['low'] is None and intervals[-1]['high'] is None,'hourly_incomplete_interval_partition')
    for i,interval in enumerate(intervals):
        low,high=interval['low'],interval['high']
        require(low is None or high is None or number(low)<number(high),'hourly_empty_interval')
        if i:require(intervals[i-1]['high'] is not None and low is not None
            and abs(number(intervals[i-1]['high'])-number(low))<1e-8,'hourly_interval_gap_or_overlap')
    truth=[]
    for c in contracts:
        label_case=dict(station=r['station'],local_date=r['local_date'],event_slug=r['event_slug'],
            decision_at_utc=r['decision_at_utc'],token_id=c['token_id'],condition_id=c['condition_id'],side='YES',
            quote=dict(market_slug=c['market_slug']),decision_influence=False)
        truth.append(label_for_case(label_case,event,at))
    require(sum(truth)==1,'hourly_outcome_winner_count')
    vectors={name:[number(c['probabilities'][name]) for c in contracts] for name in r['distributions']}
    rejected={}
    for name,field in [('saved_native_full','native_full_probability'),('saved_current_model','saved_current_probability')]:
        values=[c.get(field) for c in contracts]
        if any(v is None for v in values):rejected[name]='missing_probability';continue
        try:
            values=[number(v) for v in values];require(all(0<=v<=1 for v in values),'probability_out_of_range')
            vectors[name]=values
        except (ValueError,TypeError) as exc:rejected[name]=str(exc)
    losses={}
    for name,values in vectors.items():
        if abs(sum(values)-1)>1e-5:rejected[name]='probability_mass_mismatch';continue
        brier=sum((v-y)**2 for v,y in zip(values,truth));winner=values[truth.index(1.)]
        cp=cy=rps=0.
        for v,y in zip(values[:-1],truth[:-1]):cp+=v;cy+=y;rps+=(cp-cy)**2
        losses[name]=dict(multiclass_brier=brier,log_loss=-math.log(max(p['log_probability_floor'],winner)),
            ranked_probability_score=rps/(len(values)-1),mean_binary_brier=brier/len(values))
    require(losses,'hourly_no_eligible_distribution')
    return dict(case_id=row['id'],station=row['station'],local_date=row['local_date'],event_slug=r['event_slug'],
        local_hour=row['local_hour'],primary_family=r['source_role']['primary_source_family'],
        losses=losses,rejections=rejected,contracts=len(contracts),
        label_reference=dict(outcome_signature=event['outcome_signature'],raw_gamma_sha256=event['raw_gamma_sha256'],
            label_known_by_utc=event['label_known_by_utc']),
        baseline_clock=r['native_generated_at_utc'],decision_at_utc=r['decision_at_utc'])


class Accumulator:
    def __init__(self):self.days={};self.hours={};self.hour_days=defaultdict(set)

    def add(self,metric,values,key):
        hour=metric['local_hour'];self.hour_days[hour].add(key)
        for mapping,index in [(self.days,key),(self.hours,hour)]:
            state=mapping.setdefault(index,[0]+[0.]*len(LOSSES));state[0]+=1
            for i,name in enumerate(LOSSES,1):state[i]+=values[name]

    def summary(self,scope,station=None,hour=None,family=None):
        if hour is not None:
            require(station is None and family is None,'unsupported_compound_hour_scope')
            keys=self.hour_days[hour];state=self.hours.get(hour,[0]+[0.]*len(LOSSES))
            values={name:state[i]/state[0] if state[0] else None for i,name in enumerate(LOSSES,1)};n=state[0]
        else:
            selected={k:v for k,v in self.days.items() if (station is None or k[0]==station) and (family is None or k[3]==family)}
            keys=selected.keys();n=sum(v[0] for v in selected.values())
            values={name:sum(v[i]/v[0] for v in selected.values())/len(selected) if selected else None for i,name in enumerate(LOSSES,1)}
        return dict(scope=scope,event_decisions=n,station_days=len({k[:2] for k in keys}),event_days=len(keys),dates=len({k[1] for k in keys}),**values)

    def views(self):
        scopes=[('ALL',None,None,None)]
        scopes.extend(('station:'+s,s,None,None) for s in sorted({k[0] for k in self.days}))
        scopes.extend(('hour:'+str(h).zfill(2),None,h,None) for h in sorted(self.hours))
        scopes.extend(('source:'+s,None,None,s) for s in sorted({k[3] for k in self.days}))
        return [self.summary(*scope) for scope in scopes]


def scoreboard(metrics,at):
    absolute=defaultdict(Accumulator);paired=defaultdict(Accumulator);rejected=Counter();count=0;keys={};seen=set()
    for metric in metrics:
        candidate=(metric['station'],metric['local_date'],metric['event_slug'],metric['primary_family'])
        key=keys.setdefault(candidate,candidate);phase=(key,metric['local_hour'])
        require(phase not in seen,'duplicate_event_hour_score');seen.add(phase)
        count+=1;rejected.update(metric['rejections'].values())
        for name,values in metric['losses'].items():absolute[name].add(metric,values,key)
        for left,right in combinations(sorted(metric['losses']),2):
            paired[left,right].add(metric,{loss:metric['losses'][left][loss]-metric['losses'][right][loss] for loss in LOSSES},key)
    return dict(schema_version='free_metar_outcome_scoreboard_v1',generated_at_utc=at,scored_event_decisions=count,
        metrics=[dict(variant=name,**view) for name,acc in sorted(absolute.items()) for view in acc.views()],
        paired_metrics=[dict(left=pair[0],right=pair[1],delta_definition='left_minus_right_lower_favors_left',**view)
            for pair,acc in sorted(paired.items()) for view in acc.views()],
        baseline_rejections=dict(rejected),primary_metric='multiclass_brier',
        weighting='equal_event_days_after_equal_local_hours_within_each_event_day',
        interval_partition='exact_original_contracts_no_renormalization',market_mid_used=False,
        promotion_allowed=False,economic_eligible=False,profit_verified=False,
        limitations=['paired_comparisons_use_exact_same_event_decisions','multiple_hours_are_not_independent_days',
            'declared_primary_at_forecast_not_proof_of_final_temperature_measurement_source',
            'baseline_probabilities_keep_their_earlier_generation_clock','no_temperature_MAE_from_bucket_midpoints',
            'descriptive_scores_no_statistical_significance_or_profit_claim'])
