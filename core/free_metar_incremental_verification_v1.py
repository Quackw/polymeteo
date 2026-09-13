"""Verify new frozen paper records without replaying every old decision."""
import json

from core.free_market_model_v2 import fingerprint, utc
from core.free_metar_paper_v1 import quote_views, select, settlement
from core.free_paper_strategies_v2 import fill_leg, require
from core.native_outcome_score_v1 import resolved_event
from work.run_free_metar_paper_v1 import encoded, portfolios, sha, verify_response


def brief(decision, attempt=None, closed=None):
    fields=('id','event_slug','cohort','phase','station','local_date','timezone','status',
        'decision_at_utc','forecast_case_id','reservation_usd')
    row={k:decision[k] for k in fields if k in decision}
    if attempt:
        row['attempt']=dict(status=attempt['status'],attempt_completed_at_utc=attempt['attempt_completed_at_utc'],
            fills=[{k:f[k] for k in ('token_id','condition_id','shares','cost_usd','fee_upper_usd','fee_share_deduction')}
                for f in attempt['fills']])
    if closed:row['closed']={k:closed[k] for k in ('accounting_recorded_at_utc','outcome_signature',
        'lower_fee_scenario_pnl_usd','cash_fee_pnl_usd','share_fee_pnl_usd')}
    return row


def earlier_rows(prior, cutoff, state):
    rows=[]
    for old in prior:
        row={k:v for k,v in old.items() if k not in {'attempt','closed'}}
        attempt=old.get('attempt');closed=old.get('closed')
        if attempt and utc(attempt['attempt_completed_at_utc'])<=utc(cutoff):row.update(attempt)
        conflict=old['forecast_case_id'] in state['changed'] or old['event_slug'] in state['quarantines']
        if closed and utc(closed['accounting_recorded_at_utc'])<=utc(cutoff):
            conflict=conflict or state['finals'].get(old['event_slug'])!=closed['outcome_signature']
            if not conflict:row.update(status='CLOSED_PAPER',closeout=closed)
        if conflict:row['status']='QUARANTINED'
        rows.append(row)
    return rows


def decision_check(d, forecast, meta, p, raw, prior, view_cache, at):
    cutoff=d['decision_at_utc']
    require(meta['mode']=='offline_recorded_inputs' or utc(meta['epoch'])<=utc(cutoff),'incremental_decision_before_epoch')
    require(utc(cutoff)<=utc(at),'incremental_future_decision')
    require(d['id']==fingerprint([meta['identity'],d['event_slug'],d['station'],d['local_date'],d['model'],d['strategy'],d['phase']]),'incremental_decision_id')
    ids=d['snapshot_ids'];cache_key=(ids['native'],ids['passport'],cutoff)
    if view_cache.get('key')!=cache_key:
        native=json.loads(raw(ids['native']));passport_raw=raw(ids['passport'])
        require(sha(passport_raw)==native['input_sha256']['passport'],'incremental_quote_packet_binding')
        view_cache.clear();view_cache.update(key=cache_key,views=quote_views(native,json.loads(passport_raw),p,cutoff))
    # The original source report is part of the saved provenance, even though
    # selection did not read probabilities from that report itself.
    raw(ids['source_report'])
    view=view_cache['views'][d['station'],d['local_date'],d['event_slug']]
    gamma_raw=raw(d['gamma_event_sha256']);gamma=json.loads(gamma_raw);receipt=d['gamma_receipt']
    verify_response('event',d['event_slug'],dict(status='OK',raw=gamma_raw,body=gamma,receipt=receipt))
    require(0<=(utc(cutoff)-utc(receipt['received_at_utc'])).total_seconds()<=180,'incremental_gamma_clock')
    state=json.loads(raw(d['eligibility_context']['source_state_sha256']))
    require(all(r['cohort']==d['cohort'] for r in prior),'incremental_prior_cohort')
    earlier=earlier_rows(prior,cutoff,state);balance=portfolios(earlier,p)[d['cohort']]
    saved=d['eligibility_context']['balance']
    for field in ('reserved_usd','paper_cash_available_usd'):
        require(abs(balance[field]-saved[field])<1e-8,'incremental_prior_balance:'+field)
    require(balance['entry_frozen']==saved['entry_frozen'],'incremental_quarantine_gate')
    opened=[r['id'] for r in earlier if r['event_slug']==d['event_slug'] and r['status'] in
        {'OPEN_PAPER','PARTIAL_BASKET','INTENT_FROZEN','QUARANTINED'}]
    require(opened==d['eligibility_context']['open_event_position_ids'],'incremental_open_position_gate')
    try:
        require(not opened,'position_already_open_for_event')
        expected=select(forecast,view,gamma,d['model'],d['strategy'],cutoff,p)
        if expected['status']=='INTENT_FROZEN':
            require(not balance['entry_frozen'],'portfolio_quarantined');reserve=expected['reservation_usd']
            require(reserve<=balance['paper_cash_available_usd'],'paper_cash_exhausted')
            require(reserve+balance['reserved_usd']<=p['execution']['paper_max_reserved_usd_per_cohort'],'paper_exposure_cap')
    except (ValueError,KeyError,TypeError) as exc:expected=dict(status='NO_ENTRY',reasons=[str(exc)],legs=[])
    require(all(encoded(d.get(k))==encoded(v) for k,v in expected.items()),'incremental_selection_changed')


def attempt_check(d, attempt, p, raw, at):
    require(d['status']=='INTENT_FROZEN','incremental_attempt_without_intent')
    require(utc(d['decision_at_utc'])<=utc(attempt['attempt_completed_at_utc'])<=utc(at),'incremental_attempt_clock')
    if attempt.get('reason')=='previous_run_interrupted':
        require(attempt['fills']==[] and attempt['status']=='UNFILLED','incremental_false_interruption')
        return 0
    require(len(attempt['fills'])==len(d['legs']),'incremental_fill_roster')
    for leg,fill in zip(d['legs'],attempt['fills']):
        if fill.get('reason')=='post_decision_public_read_failed':
            results=fill['public_read_results'];require(len(results)==2 and any(r['status']!='OK' for r in results),'incremental_false_read_failure')
            require(all(fill[k]==0. for k in ('shares','cost_usd','fee_upper_usd','fee_share_deduction')),'incremental_failed_read_cashflow')
            require(fill['status']=='UNFILLED' and fill['actual_fill'] is False,'incremental_failed_read_status')
            require((fill['token_id'],fill['condition_id'])==(leg['token_id'],leg['condition_id']),'incremental_failed_token')
        else:
            receipts=fill['receipts'];require(len(receipts)==2,'incremental_receipts');bodies=[]
            for kind,key,receipt in zip(('info','book'),(leg['condition_id'],leg['token_id']),receipts):
                body=raw(receipt['sha256']);parsed=json.loads(body)
                verify_response(kind,key,dict(status='OK',raw=body,body=parsed,receipt=receipt));bodies.append(parsed)
            expected=fill_leg(d,leg,bodies[0],bodies[1],receipts,p['execution'])
            require(encoded(expected)==encoded(fill),'incremental_fill_changed')
    count=sum(f['shares']>0 for f in attempt['fills'])
    require(attempt['status']==('UNFILLED' if not count else 'OPEN_PAPER' if count==len(attempt['fills']) else 'PARTIAL_BASKET'),'incremental_attempt_status')
    return len(attempt['fills'])


def closed_check(d, attempt, closed, forecast, raw, at):
    require(attempt is not None,'incremental_close_without_attempt')
    body=raw(closed['raw_gamma_sha256'])
    final=resolved_event(body,closed['final_receipt'],d['event_slug'],at,d['local_date'])
    expected=settlement(dict(d,**attempt),forecast,final,json.loads(body),closed['label_known_by_utc'])
    require(encoded(expected)==encoded({k:v for k,v in closed.items() if k!='accounting_recorded_at_utc'}),'incremental_original_cashflow_changed')
    require(utc(closed['label_known_by_utc'])<=utc(closed['accounting_recorded_at_utc'])<=utc(at),'incremental_close_accounting_clock')
