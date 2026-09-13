"""Separate scenario wallet. Transaction ownership belongs to its local runner.

No B06/current-NO balance import. No price targets inferred from past outcomes.
Settlement receipts must be independently verified before calling settle().
"""
from copy import deepcopy
from core.final_bucket_no_shadow_v1 import fill, fresh, number


def initial():
    return dict(schema_version='ten_city_paper_wallet_v1',cash={'YES':100.,'NO':100.},
                realized={'YES':0.,'NO':0.},positions={},orders_sent=False)


def open_candidate(state,candidate,at):
    state=deepcopy(state)
    if candidate.get('status')!='ADMITTED': return state, 'ADMISSION_BLOCKED'
    side=candidate['side'];key=candidate['event_slug']
    if key in state['positions']: return state,'EVENT_ALREADY_SEEN'
    entry=candidate['entry'];cost=entry['net_usd']
    if not number(cost) or not 1<=cost<=5 or not entry['full']: return state,'INVALID_COST'
    if state['cash'][side]<cost: return state,'INSUFFICIENT_CASH'
    if sum(p['status']=='OPEN' for p in state['positions'].values())>=10: return state,'POSITION_CAP'
    state['cash'][side]-=cost
    state['positions'][key]=dict(candidate,status='OPEN',opened_at_utc=at.isoformat(),
        cost_usd=cost,mark_pnl=None,mark_status='AWAITING_NEXT_BOOK')
    return state,'OPENED_SCENARIO_PAPER'


def mark(state,event_slug,book,at):
    state=deepcopy(state);p=state['positions'].get(event_slug)
    if not p or p['status']!='OPEN': return state
    p['mark_pnl']=None;p['mark_status']='BOOK_UNAVAILABLE'
    if not book or any(book.get(k)!=p.get(k) for k in ('event_slug','token_id','condition_id','side')): return state
    if book.get('fetch_status')!='ok' or not fresh(book.get('received_at_utc'),at,180): return state
    sold=fill(book.get('bids_top'),p['shares'],False)
    if not sold or not sold['full']:
        p['mark_status']='NO_FULL_EXIT_DEPTH';return state
    p.update(mark_pnl=sold['net_usd']-p['cost_usd'],mark_status='FULL_DEPTH_SCENARIO',marked_at_utc=at.isoformat())
    return state


def settle(state,event_slug,receipt,at):
    state=deepcopy(state);p=state['positions'].get(event_slug)
    if not p or p['status']!='OPEN': return state,'NOT_OPEN'
    if (receipt.get('status')!='VERIFIED_FINAL' or not receipt.get('response_sha256')
        or any(receipt.get(k)!=p.get(k) for k in ('event_slug','token_id','condition_id'))
        or receipt.get('token_payout') not in (0,1)
        or not fresh(receipt.get('received_at_utc'),at,3600)):
        return state,'SETTLEMENT_UNPROVEN'
    payout=p['shares']*receipt['token_payout'];profit=payout-p['cost_usd'];side=p['side']
    state['cash'][side]+=payout;state['realized'][side]+=profit
    p.update(status='CLOSED',realized_pnl=profit,closed_at_utc=at.isoformat(),settlement_receipt=receipt)
    return state,'SETTLED_SCENARIO_PAPER'
