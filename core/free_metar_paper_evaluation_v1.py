"""Paired monetary evaluation of frozen alternatives, never a trading ledger."""
from collections import Counter, defaultdict
from itertools import combinations

from core.free_market_model_v2 import fingerprint, number, utc
from core.free_metar_outcome_score_v1 import VARIANTS, validate_prediction
from core.free_metar_paper_v1 import MODELS, settlement
from core.free_paper_strategies_v2 import require
from core.native_outcome_score_v1 import label_for_case

STRATEGIES = ('exact_yes', 'adjacent_basket')
PNL = ('cash_fee_pnl_usd', 'share_fee_pnl_usd', 'lower_fee_scenario_pnl_usd')
ABSTENTIONS = frozenset({'no_net_edge', 'minimum_order_exceeds_budget',
    'decision_depth_insufficient', 'limit_outside_market',
    'no_finite_exact_contracts', 'basket_not_adjacent'})
PORTFOLIO_GATES = frozenset({'position_already_open_for_event', 'portfolio_quarantined',
    'paper_cash_exhausted', 'paper_exposure_cap'})


def model_available(prediction, model):
    values = [c['probabilities'].get(model) if model in VARIANTS else
        c.get('native_full_probability' if model == 'saved_native_full' else 'saved_current_probability')
        for c in prediction['contracts']]
    try:
        values = [number(v) for v in values]
        return bool(values) and all(0 <= v <= 1 for v in values) and abs(sum(values)-1) < .0001
    except (ValueError, TypeError):
        return False


def eligibility(decision, prediction):
    if not model_available(prediction, decision['model']):
        return 'MODEL_UNAVAILABLE'
    if decision['status'] == 'INTENT_FROZEN':
        return 'INTENT'
    reasons = set(decision.get('reasons', []))
    if reasons & PORTFOLIO_GATES:
        return 'PORTFOLIO_CONSTRAINT'
    if reasons and reasons <= ABSTENTIONS:
        return 'VALID_ABSTENTION'
    return 'INPUT_OR_RULE_UNAVAILABLE'


def common_context(decision):
    """Different source, quote, weather or decision clocks cannot form a pair."""
    return fingerprint({k: decision[k] for k in ('station', 'local_date', 'event_slug',
        'phase', 'decision_at_utc', 'forecast_case_id', 'forecast_prediction_id',
        'snapshot_ids', 'gamma_event_sha256', 'gamma_receipt')})


def outcome_binding(decision, forecast, final, at, completed):
    r = validate_prediction(forecast['prediction'])
    require(all(decision[k] == r[k] for k in ('station', 'local_date', 'event_slug')), 'evaluation_event_binding')
    require(decision['forecast_case_id'] == forecast['id'] and decision['forecast_prediction_id'] == r['id'], 'evaluation_forecast_binding')
    require({c['token_id'] for c in r['contracts']} == set(final['yes_tokens']), 'evaluation_outcome_roster')
    truth = [label_for_case(dict(station=r['station'], local_date=r['local_date'], event_slug=r['event_slug'],
        decision_at_utc=completed, condition_id=c['condition_id'], token_id=c['token_id'], side='YES',
        quote=dict(market_slug=c['market_slug']), decision_influence=False), final, at) for c in r['contracts']]
    require(sum(truth) == 1, 'evaluation_winner_count')


def evaluate_row(decision, attempt, original_close, forecast, source, at):
    r = validate_prediction(forecast['prediction'])
    require(decision['model'] in MODELS and decision['strategy'] in STRATEGIES, 'evaluation_cohort')
    require(decision['cohort'] == decision['model']+'/'+decision['strategy'], 'evaluation_cohort_binding')
    require(utc(decision['decision_at_utc']) <= utc(at), 'evaluation_future_decision')
    row = {k: decision[k] for k in ('id', 'cohort', 'model', 'strategy', 'station', 'local_date', 'event_slug', 'phase', 'decision_at_utc')}
    row.update(common_context=common_context(decision), primary_family=r['source_role']['primary_source_family'],
        model_available=model_available(r, decision['model']), eligibility=eligibility(decision, r),
        decision_status=decision['status'], decision_reasons=decision.get('reasons', []),
        execution_status=attempt['status'] if attempt else decision['status'],
        assessment_status='PENDING_OUTCOME', monetary_result=None, original_ledger_closed=original_close is not None,
        filled_legs=0, partial_basket=False, filled_cost_usd=0., fee_cash_upper_usd=0.,
        outcome_signature=None, label_known_by_utc=None)
    fills = attempt['fills'] if attempt else []
    row.update(filled_legs=sum(f['shares'] > 0 for f in fills),
        partial_basket=bool(attempt and attempt['status'] == 'PARTIAL_BASKET'),
        filled_cost_usd=sum(f['cost_usd'] for f in fills), fee_cash_upper_usd=sum(f['fee_upper_usd'] for f in fills))
    final = source['finals'].get(decision['event_slug'])
    if decision['forecast_case_id'] in source['changed'] or decision['event_slug'] in source['quarantines'] or (
        original_close is not None and (final is None or final['outcome_signature'] != original_close['outcome_signature'])):
        row['assessment_status'] = 'QUARANTINED'
        return row
    if decision['status'] == 'INTENT_FROZEN' and attempt is None:
        row['assessment_status'] = 'ATTEMPT_UNFINISHED'
        return row
    completed = attempt['attempt_completed_at_utc'] if attempt else decision['decision_at_utc']
    require(utc(decision['decision_at_utc']) <= utc(completed) <= utc(at), 'evaluation_attempt_clock')
    if final is None:
        return row
    try:
        outcome_binding(decision, forecast, final, at, completed)
        if row['filled_legs']:
            value = settlement(dict(decision, **attempt), forecast, final,
                source['gamma'][decision['event_slug']], final['label_known_by_utc'])
            money = {k: value[k] for k in PNL}
            if original_close is not None:
                require(all(abs(original_close[k]-money[k]) < 1e-8 for k in PNL), 'evaluation_original_cashflow_mismatch')
        else:
            # A declined or unfilled attempt has zero cashflow, but enters a
            # paired outcome comparison only when its event is also resolved.
            money = dict.fromkeys(PNL, 0.)
    except (ValueError, KeyError, TypeError) as exc:
        row.update(assessment_status='OUTCOME_UNSCORABLE', outcome_error=str(exc))
        return row
    row.update(assessment_status='EVALUATED_FINAL', monetary_result=money,
        outcome_signature=final['outcome_signature'], label_known_by_utc=final['label_known_by_utc'])
    return row


def aggregate(rows):
    done = [r for r in rows if r['assessment_status'] == 'EVALUATED_FINAL']
    days = defaultdict(list)
    for r in done:
        days[r['station'], r['local_date'], r['event_slug']].append(r)
    money = {k: sum(r['monetary_result'][k] for r in done) if done else None for k in PNL}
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
        date_totals=[dict(local_date=date, event_days=sum(k[1] == date for k in days),
            **{name: sum(r['monetary_result'][name] for r in done if r['local_date'] == date) for name in PNL})
            for date in sorted({k[1] for k in days})])


def paired(left, right, strategy, groups):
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
            left=aggregate(left_rows), right=aggregate(right_rows), delta_left_minus_right=aggregate(deltas))
    return result


def scope_deltas(rows, groups):
    """Compact local diagnostics; never promote a cherry-picked slice."""
    result=[]
    for field in ('station', 'phase', 'primary_family'):
        for value in sorted({r[field] for r in rows}):
            contexts={r['common_context'] for r in rows if r[field]==value}
            selected={key:group for key,group in groups.items() if key in contexts}
            pairs=[paired(a,b,s,selected) for a,b in combinations(MODELS,2) for s in STRATEGIES]
            result.append(dict(field=field,value=value,comparisons=[dict(left=p['left'],right=p['right'],
                shared_contexts=p['shared_contexts'],views={name:dict(eligible_contexts=v['eligible_contexts'],
                    evaluated_pairs=v['evaluated_pairs'],delta_left_minus_right=v['delta_left_minus_right'])
                    for name,v in p['views'].items()}) for p in pairs]))
    return result


def scoreboard(rows, at):
    groups = defaultdict(dict)
    for r in rows:
        group = groups[r['common_context']]
        require(r['cohort'] not in group, 'evaluation_duplicate_context_cohort')
        group[r['cohort']] = r
    absolute = {m+'/'+s:aggregate([r for r in rows if r['cohort'] == m+'/'+s]) for m in MODELS for s in STRATEGIES}
    pairs = [paired(a,b,s,groups) for a,b in combinations(MODELS,2) for s in STRATEGIES]
    return dict(schema_version='free_metar_paper_evaluation_scoreboard_v1', as_of_utc=at,
        distinct_contexts=len(groups), decisions=len(rows),
        absolute_alternatives=absolute, paired_comparisons=pairs, scoped_differences=scope_deltas(rows,groups),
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
