"""Condition-bound Gamma outcomes and comparable forecast scores.

Normalized caches locate candidate outcomes. Only raw, receipt-bound Gamma
responses supply labels. No prediction fitting, execution or PnL calculation.
"""
from collections import Counter,defaultdict
from datetime import date
import hashlib
import json
import math
import re

from core.free_market_model_v2 import VARIANTS,fingerprint,number,utc


def require(ok,reason):
    if not ok:raise ValueError(reason)


def array(value):
    if isinstance(value,str):value=json.loads(value)
    require(isinstance(value,list),'expected_array');return value


def token_id(value):
    require(isinstance(value,str) and re.fullmatch(r'[0-9]{1,100}',value),'invalid_token_id');return value


def policy_check(p):
    require(p.get('schema_version')=='native_outcome_score_policy_v1','outcome_policy_schema')
    require(p.get('shadow_only') is True and all(p.get(k) is False for k in
        ['decision_influence','live_trading_allowed','paid_api_allowed']),'outcome_research_only')
    require(p['log_probability_floor']==1e-12 and 1<=p['max_http_requests']<=4,'outcome_fixed_score_or_http_policy')


def cache_hints(payload,as_of):
    require(isinstance(payload,dict),'cache_root_not_object');now=utc(as_of);result={};counts=Counter()
    for slug,row in payload.items():
        try:
            require(isinstance(slug,str) and re.fullmatch(r'[a-z0-9-]{1,250}',slug),'cache_slug_invalid')
            require(isinstance(row,dict),'cache_row_not_object')
            if row.get('resolution_status')!='resolved':counts['not_reported_resolved']+=1;continue
            require(row.get('event_slug',slug)==slug,'cache_event_slug_conflict')
            known,closed=utc(row['checked_at_utc']),utc(row['closed_time'])
            require(closed<=known<=now,'cache_clock_conflict')
            values=row.get('token_settlements');require(isinstance(values,dict) and values,'cache_payouts_missing')
            payouts={token_id(k):number(v) for k,v in values.items()}
            require(all(v in {0.,1.} for v in payouts.values()),'cache_nonbinary_payout')
            grade='TOKEN_ONLY_UNVERIFIED';roster=row.get('event_token_ids');markets=row.get('market_token_ids')
            if roster is not None or markets is not None:
                require(isinstance(roster,list) and isinstance(markets,list) and markets,'cache_roster_incomplete')
                require(len(roster)==len(set(roster)) and set(roster)==set(payouts),'cache_event_token_set_mismatch')
                seen=set();slugs=set()
                for market in markets:
                    require(isinstance(market,dict),'cache_market_not_object')
                    tokens=market.get('token_ids');market_slug=market.get('market_slug')
                    require(isinstance(tokens,list) and len(tokens)==2 and len(set(tokens))==2,'cache_market_token_pair')
                    require(all(token_id(t) in payouts and t not in seen for t in tokens),'cache_market_token_owner')
                    require(isinstance(market_slug,str) and market_slug.startswith(slug+'-') and market_slug not in slugs,'cache_market_slug_binding')
                    require(sorted(payouts[t] for t in tokens)==[0.,1.],'cache_noncomplementary_pair')
                    seen.update(tokens);slugs.add(market_slug)
                require(seen==set(payouts),'cache_roster_coverage');grade='ROSTER_COMPLETE_UNVERIFIED'
            result[slug]=dict(event_slug=slug,grade=grade,token_payouts=payouts,reported_closed_at_utc=closed.isoformat(),
                cache_checked_at_utc=known.isoformat(),cache_row_sha256=fingerprint(row),final_label_authority=False)
            counts[grade]+=1
        except (ValueError,KeyError,TypeError) as exc:counts[str(exc)]+=1
    return result,dict(counts)


def resolved_event(raw,receipt,expected_slug,as_of,expected_day=None):
    require(len(raw)<=2000000,'gamma_body_limit')
    require(hashlib.sha256(raw).hexdigest()==receipt['sha256'],'gamma_raw_hash_mismatch')
    require(receipt.get('url')=='https://gamma-api.polymarket.com/events/slug/'+expected_slug,'gamma_endpoint_binding')
    start,received=utc(receipt['request_started_at_utc']),utc(receipt['received_at_utc'])
    require(start<=received<=utc(as_of),'gamma_receipt_clock')
    require(receipt.get('http_status')==200,'gamma_http_status')
    gamma=json.loads(raw);require(isinstance(gamma,dict) and gamma.get('slug')==expected_slug,'gamma_event_slug_mismatch')
    day=gamma.get('eventDate');date.fromisoformat(day)
    require(expected_day is None or day==expected_day,'gamma_event_day_mismatch')
    markets=gamma.get('markets');require(isinstance(markets,list) and 2<=len(markets)<=128,'gamma_market_roster_limit')
    conditions=set();tokens_seen=set();market_slugs=set();outcomes={};yes_winners=[];yes_tokens=[]
    for market in markets:
        require(isinstance(market,dict),'gamma_market_not_object')
        condition=market.get('conditionId');slug=market.get('slug')
        require(isinstance(condition,str) and re.fullmatch(r'0x[0-9a-fA-F]{64}',condition),'gamma_condition_id_invalid')
        require(condition not in conditions,'gamma_duplicate_condition');conditions.add(condition)
        require(isinstance(slug,str) and slug.startswith(expected_slug+'-') and slug not in market_slugs,'gamma_market_slug_mismatch');market_slugs.add(slug)
        require(market.get('closed') is True and str(market.get('umaResolutionStatus')).lower()=='resolved','gamma_resolution_pending')
        labels=[str(x).upper() for x in array(market.get('outcomes'))]
        tokens=array(market.get('clobTokenIds'));prices=[number(v) for v in array(market.get('outcomePrices'))]
        require(len(labels)==len(tokens)==len(prices)==2 and set(labels)=={'YES','NO'},'gamma_binary_outcomes_required')
        require(len(set(tokens))==2 and all(token_id(t) not in tokens_seen for t in tokens),'gamma_duplicate_token')
        require(sorted(prices)==[0.,1.],'gamma_nonbinary_resolved_prices')
        closed=utc(market['closedTime']);require(closed<=received,'gamma_market_closed_in_future')
        tokens_seen.update(tokens)
        for token,side,payout in zip(tokens,labels,prices):
            outcomes[token]=dict(token_id=token,condition_id=condition,market_slug=slug,side=side,payout=payout,
                market_closed_at_utc=closed.isoformat(),market_evidence_sha256=fingerprint(market))
            if side=='YES':
                yes_tokens.append(token)
                if payout==1.:yes_winners.append(token)
    require(len(yes_winners)==1,'gamma_event_not_exactly_one_yes_winner')
    signature=fingerprint({token:{k:row[k] for k in ['condition_id','market_slug','side','payout','market_closed_at_utc']} for token,row in outcomes.items()})
    return dict(schema_version='native_gamma_event_outcome_v1',status='GAMMA_FINAL_REPORTED',event_slug=expected_slug,local_date=day,
        token_outcomes=outcomes,yes_tokens=sorted(yes_tokens),winning_yes_token=yes_winners[0],
        outcome_signature=signature,raw_gamma_sha256=receipt['sha256'],receipt=receipt,
        label_known_by_utc=received.isoformat(),onchain_payout_verified=False,
        first_publication_time_attested=False,closed_time_role='market_closure_not_label_publication',economic_eligible=False)


def label_for_case(row,event,as_of):
    require(event['status']=='GAMMA_FINAL_REPORTED','event_outcome_not_final')
    require(event['event_slug']==row['event_slug'] and event['local_date']==row['local_date'],'case_event_day_mismatch')
    label=event['token_outcomes'].get(row['token_id']);require(label is not None,'case_token_absent_in_outcome')
    require(label['condition_id']==row['condition_id'] and label['side']==row['side']
        and label['market_slug']==row['quote'].get('market_slug'),'case_condition_side_or_market_mismatch')
    require(utc(row['decision_at_utc'])<utc(label['market_closed_at_utc'])<=utc(event['label_known_by_utc'])<=utc(as_of),'case_after_close_or_label_future')
    require(row.get('decision_influence') is False,'case_not_shadow')
    return label['payout']


def balanced_mean(rows,field):
    days=defaultdict(lambda:defaultdict(list))
    for row in rows:
        value=row.get(field)
        if value is not None:days[row['station'],row['local_date'],row['event_slug']][row['phase']].append(value)
    if not days:return None
    return sum(sum(sum(values)/len(values) for values in phases.values())/len(phases) for phases in days.values())/len(days)


def probability(value):
    value=number(value);require(0<=value<=1,'score_probability_outside_unit_interval');return value


class ScoreAccumulator:
    """Bounded aggregation; do not retain seven loss dictionaries per case."""
    def __init__(self):
        self.days=defaultdict(dict)

    def add(self,row):
        phases=self.days[row['station'],row['local_date'],row['event_slug']]
        state=phases.setdefault(row['phase'],[0,0.,0.,0.,0.,0,0.,0])
        state[0]+=1
        for index,field in [(1,'brier'),(2,'log_loss'),(3,'delta_full')]:state[index]+=row[field]
        for total,count,field in [(4,5,'delta_current'),(6,7,'delta_market')]:
            if row[field] is not None:state[total]+=row[field];state[count]+=1

    def summary(self,variant,scope,station=None,phase=None):
        chosen={day:[state for name,state in phases.items() if phase is None or name==phase]
            for day,phases in self.days.items() if station is None or day[0]==station}
        chosen={day:states for day,states in chosen.items() if states}
        def metric(total,count):
            daily=[];n=0
            for states in chosen.values():
                means=[s[total]/s[count] for s in states if s[count]];n+=sum(s[count] for s in states)
                if means:daily.append(sum(means)/len(means))
            return dict(cases=n,mean=sum(daily)/len(daily) if daily else None)
        return dict(variant=variant,scope=scope,yes_contract_cases=sum(s[0] for states in chosen.values() for s in states),
            station_days=len(chosen),dates=len({key[1] for key in chosen}),brier=metric(1,0)['mean'],log_loss=metric(2,0)['mean'],
            paired_brier={field:metric(total,count) for field,total,count in [('delta_full',3,0),('delta_current',4,5),('delta_market',6,7)]})


def scores(cases,resolutions,as_of,p):
    policy_check(p);groups=defaultdict(ScoreAccumulator);coherent=defaultdict(list);counts=Counter();case_ids=set();label_refs={}
    for record in cases:
        require(record['id'] not in case_ids,'duplicate_score_case_id');case_ids.add(record['id'])
        row=record['case'];event=resolutions.get(row['event_slug'])
        if row['side']=='NO':counts['no_mirror_cases_not_scored']+=1;continue
        if row['side']!='YES':counts['invalid_case_side']+=1;continue
        if not event:counts['pending_yes_cases']+=1;continue
        try:
            y=label_for_case(row,event,as_of)
            coherent_key=tuple(row[k] for k in ['station','local_date','event_slug','decision_at_utc','capture_generation_id','contract_context_sha256'])
            require(set(row['probabilities'])==set(VARIANTS),'native_variant_set_changed')
            probabilities={name:probability(value) for name,value in row['probabilities'].items()}
            for name,field in [('current_model','baseline_probability'),('market_mid','market_mid')]:
                value=row.get(field)
                if value is not None:probabilities[name]=probability(value)
            losses={name:(value-y)**2 for name,value in probabilities.items()}
            base={k:row[k] for k in ['station','local_date','event_slug','phase']}
            for name,value in probabilities.items():
                clipped=max(p['log_probability_floor'],min(1-p['log_probability_floor'],value))
                metric=dict(base,case_id=record['id'],brier=losses[name],log_loss=-(y*math.log(clipped)+(1-y)*math.log1p(-clipped)),
                    delta_full=losses[name]-losses['full'],delta_current=None if 'current_model' not in losses else losses[name]-losses['current_model'],
                    delta_market=None if 'market_mid' not in losses else losses[name]-losses['market_mid'])
                groups[name].add(metric)
            coherent[coherent_key].append((record,y,probabilities))
            counts['scored_yes_cases']+=1;label_refs[record['id']]=dict(event_signature=event['outcome_signature'],raw_gamma_sha256=event['raw_gamma_sha256'])
        except (ValueError,KeyError,TypeError) as exc:counts[str(exc)]+=1
    metrics=[]
    for variant,acc in sorted(groups.items()):
        scopes=[('ALL',None,None)]
        scopes.extend(('station:'+s,s,None) for s in sorted({key[0] for key in acc.days}))
        scopes.extend(('phase:'+p,None,p) for p in sorted({phase for phases in acc.days.values() for phase in phases}))
        scopes.extend(('station_phase:'+s+':'+p,s,p) for s,p in sorted({(key[0],phase) for key,phases in acc.days.items() for phase in phases}))
        metrics.extend(acc.summary(variant,*scope) for scope in sorted(scopes))
    multiclass=defaultdict(list);multiclass_counts=Counter()
    for key,rows in coherent.items():
        event=resolutions[key[2]];tokens=[record['case']['token_id'] for record,_,_ in rows]
        if len(tokens)!=len(set(tokens)) or set(tokens)!=set(event['yes_tokens']):multiclass_counts['incomplete_or_mixed_cutoff_ladder']+=1;continue
        try:
            ordered=sorted(rows,key=lambda item:-math.inf if item[0]['case']['interval_c']['low'] is None else number(item[0]['case']['interval_c']['low']))
            intervals=[record['case']['interval_c'] for record,_,_ in ordered]
            valid=bool(intervals) and intervals[0]['low'] is None and intervals[-1]['high'] is None
            valid=valid and all((item['low'] is None or item['high'] is None or number(item['low'])<number(item['high'])) for item in intervals)
            valid=valid and all(intervals[i-1]['high'] is not None and intervals[i]['low'] is not None
                and abs(number(intervals[i-1]['high'])-number(intervals[i]['low']))<1e-8 for i in range(1,len(intervals)))
        except (KeyError,ValueError,TypeError):valid=False
        if not valid:multiclass_counts['incomplete_interval_partition']+=1;continue
        for name in (*VARIANTS,'current_model'):
            if any(name not in values for _,_,values in ordered):multiclass_counts[name+':missing_probability']+=1;continue
            values=[values[name] for _,_,values in ordered]
            if abs(sum(values)-1)>1e-5:multiclass_counts[name+':probability_mass_mismatch']+=1;continue
            truth=[y for _,y,_ in ordered];winner=values[truth.index(1.)]
            base={k:ordered[0][0]['case'][k] for k in ['station','local_date','event_slug','phase']}
            multiclass[name].append(dict(base,brier=sum((a-b)**2 for a,b in zip(values,truth)),log_loss=-math.log(max(p['log_probability_floor'],winner))))
    return dict(schema_version='native_outcome_scoreboard_v1',generated_at_utc=as_of,counters=dict(counts),binary_metrics=metrics,
        multiclass_metrics=[dict(variant=name,event_decisions=len(rows),station_days=len({(r['station'],r['local_date'],r['event_slug']) for r in rows}),
            dates=len({r['local_date'] for r in rows}),brier=balanced_mean(rows,'brier'),log_loss=balanced_mean(rows,'log_loss')) for name,rows in sorted(multiclass.items())],
        multiclass_rejections=dict(multiclass_counts),label_references=label_refs,
        score_weighting='mean_tokens_within_phase_then_phases_within_event_day_then_equal_event_days',
        market_mid_multiclass_scored=False,promotion_allowed=False,economic_eligible=False,
        notes=['YES_NO_mirrors_not_independent','same_date_weather_events_correlated','paired_deltas_use_exact_shared_cases',
            'no_PnL_or_temperature_error_computed','Gamma_reported_final_payout_not_onchain_redemption',
            'descriptive_scores_do_not_establish_statistical_significance','log_loss_clipped_at_fixed_1e-12'])
