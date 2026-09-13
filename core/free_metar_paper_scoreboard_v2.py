"""Same paired score schema with linear date aggregation for growing journals."""
from collections import Counter,defaultdict
from itertools import combinations
from core.free_metar_paper_evaluation_v1 import MODELS,STRATEGIES,PNL,require
from core.free_market_model_v2 import fingerprint


def pack_dates(score):
    """Store each identical date series once; all numerical information remains."""
    series={};known={}
    def visit(value):
        if isinstance(value,list):return [visit(item) for item in value]
        if not isinstance(value,dict):return value
        result={}
        for key,item in value.items():
            if key=='date_totals':
                ident=id(item)
                if ident not in known:known[ident]=fingerprint(item)
                digest=known[ident];series.setdefault(digest,item);result['date_totals_ref']=digest
            else:result[key]=visit(item)
        return result
    result=visit(score);result['expanded_schema_version']=result['schema_version']
    result['schema_version']='free_metar_paper_scoreboard_bundle_v1';result['date_series']=series
    return result


def unpack_dates(bundle):
    require(bundle['schema_version']=='free_metar_paper_scoreboard_bundle_v1','accounting_scoreboard_bundle_schema')
    series=bundle['date_series'];used=set()
    for key,values in series.items():require(fingerprint(values)==key,'accounting_date_series_changed')
    def visit(value):
        if isinstance(value,list):return [visit(item) for item in value]
        if not isinstance(value,dict):return value
        result={}
        for key,item in value.items():
            if key=='date_totals_ref':
                require(item in series,'accounting_date_series_missing');used.add(item);result['date_totals']=series[item]
            else:result[key]=visit(item)
        return result
    result=visit({k:v for k,v in bundle.items() if k not in {'date_series','expanded_schema_version'}})
    result['schema_version']=bundle['expanded_schema_version']
    require(used==set(series),'accounting_unreferenced_date_series');return result


def aggregate(rows, shared=None):
    done = [r for r in rows if r['assessment_status'] == 'EVALUATED_FINAL']
    days = set();dates = defaultdict(list)
    for r in done:
        days.add((r['station'], r['local_date'], r['event_slug']))
        dates[r['local_date']].append(r)
    days_per_date = Counter(key[1] for key in days)
    money = {k: sum(r['monetary_result'][k] for r in done) if done else None for k in PNL}
    totals=[dict(local_date=date,event_days=days_per_date[date],
        **{name:sum(r['monetary_result'][name] for r in dates[date]) for name in PNL}) for date in sorted(dates)]
    if shared is not None:totals=shared.setdefault(fingerprint(totals),totals)
    return dict(decisions=len(rows), evaluated_decisions=len(done),
        event_days=len(days), station_days=len({k[:2] for k in days}), dates=len({k[1] for k in days}),
        assessment_counts=dict(Counter(r['assessment_status'] for r in rows)),
        eligibility_counts=dict(Counter(r['eligibility'] for r in rows)),
        execution_counts=dict(Counter(r['execution_status'] for r in rows)),
        evaluated_filled_decisions=sum(r['filled_legs'] > 0 for r in done),
        evaluated_partial_baskets=sum(r['partial_basket'] for r in done),
        evaluated_unfilled_attempts=sum(r['execution_status'] == 'UNFILLED' for r in done),
        total_pnl_usd=money,
        # Sum phases inside an event-day before averaging event-days. A city
        # with more attempted phases must not supply extra independent days.
        mean_event_day_pnl_usd={k: money[k]/len(days) if days else None for k in PNL},
        date_totals=totals)


def paired(left, right, strategy, groups, shared=None):
    a, b = left+'/'+strategy, right+'/'+strategy
    union = [g for g in groups.values() if a in g or b in g]
    common = [(g[a], g[b]) for g in union if a in g and b in g]
    result = dict(left=a, right=b, contexts_in_union=len(union), shared_contexts=len(common),
        left_only=sum(a in g and b not in g for g in union), right_only=sum(b in g and a not in g for g in union),
        eligibility_pairs=dict(Counter(x['eligibility']+' / '+y['eligibility'] for x,y in common)), views={})
    for name, comparable in [('operational_common_decisions', False), ('available_comparable_model_decisions', True)]:
        eligible = [(x,y) for x,y in common if not comparable or
            (x['eligibility'] in {'INTENT', 'VALID_ABSTENTION'} and y['eligibility'] in {'INTENT', 'VALID_ABSTENTION'})]
        done = [(x,y) for x,y in eligible if x['assessment_status'] == y['assessment_status'] == 'EVALUATED_FINAL']
        require(all(x['outcome_signature'] == y['outcome_signature'] for x,y in done), 'evaluation_paired_outcomes_disagree')
        left_rows, right_rows, deltas = [], [], []
        for x,y in done:
            left_rows.append(x);right_rows.append(y)
            deltas.append(dict(x, monetary_result={k:x['monetary_result'][k]-y['monetary_result'][k] for k in PNL}))
        result['views'][name] = dict(eligible_contexts=len(eligible), evaluated_pairs=len(done),
            unresolved_or_excluded_from_outcomes=len(eligible)-len(done),
            left=aggregate(left_rows,shared), right=aggregate(right_rows,shared), delta_left_minus_right=aggregate(deltas,shared))
    return result


def scope_deltas(rows, groups, shared=None):
    """Compact local diagnostics; never promote a cherry-picked slice."""
    result=[]
    for field in ('station', 'phase', 'primary_family'):
        for value in sorted({r[field] for r in rows}):
            contexts={r['common_context'] for r in rows if r[field]==value}
            selected={key:group for key,group in groups.items() if key in contexts}
            pairs=[paired(a,b,s,selected,shared) for a,b in combinations(MODELS,2) for s in STRATEGIES]
            result.append(dict(field=field,value=value,comparisons=[dict(left=p['left'],right=p['right'],
                shared_contexts=p['shared_contexts'],views={name:dict(eligible_contexts=v['eligible_contexts'],
                    evaluated_pairs=v['evaluated_pairs'],delta_left_minus_right=v['delta_left_minus_right'])
                    for name,v in p['views'].items()}) for p in pairs]))
    return result


def scoreboard(rows, at):
    groups = defaultdict(dict);shared={}
    for r in rows:
        group = groups[r['common_context']]
        require(r['cohort'] not in group, 'evaluation_duplicate_context_cohort')
        group[r['cohort']] = r
    absolute = {m+'/'+s:aggregate([r for r in rows if r['cohort'] == m+'/'+s],shared) for m in MODELS for s in STRATEGIES}
    pairs = [paired(a,b,s,groups,shared) for a,b in combinations(MODELS,2) for s in STRATEGIES]
    return dict(schema_version='free_metar_paper_evaluation_scoreboard_v1', as_of_utc=at,
        distinct_contexts=len(groups), decisions=len(rows),
        absolute_alternatives=absolute, paired_comparisons=pairs, scoped_differences=scope_deltas(rows,groups,shared),
        evaluated_positions_missing_from_original_ledger=sum(r['assessment_status']=='EVALUATED_FINAL' and
            r['filled_legs'] > 0 and not r['original_ledger_closed'] for r in rows),
        assessment_counts=dict(Counter(r['assessment_status'] for r in rows)),
        profit_verified=False, promotion_allowed=False, portfolios_non_additive=True,
        limitations=['public_depth_scenarios_not_actual_fills', 'evaluation_does_not_change_execution_cash_or_ledger',
            'operational_view_includes_unavailable_models_as_recorded_non_entries',
            'model_comparable_view_excludes_unavailable_inputs_and_portfolio_constraints',
            'partial_and_unfilled_attempts_retained', 'zero_cashflow_waits_for_same_event_outcome',
            'paired_deltas_are_not_independent_trades_or_a_combined_portfolio',
            'difference_of_lower_fee_scenarios_is_not_a_cross_scenario_robust_advantage',
            'dates_reported_no_independent_sample_or_statistical_significance_claim',
            'station_phase_and_source_slices_are_exploratory_not_selection_or_promotion',
            'fee_cash_and_share_scenarios_not_actual_fee_receipts', 'no_source_retirement_from_this_report'])
