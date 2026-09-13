"""Paper-only replacement, evaluated against holding the existing exposure.

No network. Caller owns the generation deduplication and SQLite transaction.
The existing admission, sizing and wallet limits remain authoritative.
"""
from copy import deepcopy
from hashlib import sha256
import json
from core.final_bucket_no_shadow_v1 import fill, fresh, number
from core.ten_city_paper_wallet_v1 import open_candidate

VERSION='paper_position_replacement_v1'


def book_for(event, position, at):
    books=event.get('market_ladder') or list((event.get('ladder_roles') or {}).values())
    matches=[b for b in books if isinstance(b,dict) and all(
        b.get(k)==position.get(k) for k in ('event_slug','token_id','condition_id','side'))]
    if len(matches)!=1:return None
    b=matches[0]
    if (b.get('capture_generation_id')!=event.get('capture_generation_id')
        or b.get('fetch_status')!='ok' or not fresh(b.get('received_at_utc'),at,180)):
        return None
    return b


def probability(event, book):
    f=event.get('final_bucket_probabilities') or {};rows=f.get('rows') or []
    if (f.get('probability_target')!='FINAL_BUCKET' or not rows
        or not all(number(r.get('yes_probability')) and 0<=r['yes_probability']<=1 for r in rows)
        or abs(sum(r['yes_probability'] for r in rows)-1)>=.001):return None
    selected=[r for r in rows if r.get('bucket_label')==book.get('bucket_label')
              and r.get('interval_c')==book.get('bucket_interval_c')]
    if len(selected)!=1:return None
    p=selected[0]['yes_probability']
    return p if book['side']=='YES' else 1-p


def consider(state,event,candidate,at):
    slug=candidate.get('event_slug');old=state['positions'].get(slug)
    receipt=dict(schema_version=VERSION,event_slug=slug,decision='HOLD',
                 evaluated_at_utc=at.isoformat(),orders_sent=False,
                 fee_status='SCENARIO_NOT_VERIFIED_MARKET_FEE',
                 capture_generation_id=event.get('capture_generation_id'))
    def hold(reason):
        receipt['reason']=reason
        return state,receipt
    if not old or old.get('status')!='OPEN':return hold('NO_OPEN_POSITION')
    receipt.update(old_token_id=old.get('token_id'),new_token_id=candidate.get('token_id'),
                   old_side=old.get('side'),new_side=candidate.get('side'))
    if all(candidate.get(k)==old.get(k) for k in ('token_id','condition_id','side')):
        return hold('SAME_POSITION')
    if candidate.get('status') not in ('ADMITTED','ADMITTED_RESEARCH_PAPER'):
        return hold('NEW_ADMISSION_BLOCKED')
    if (event.get('event_slug')!=slug or candidate.get('station')!=event.get('icao')
        or candidate.get('local_date')!=event.get('local_date')
        or old.get('station')!=event.get('icao') or old.get('local_date')!=event.get('local_date')
        or not event.get('capture_generation_id') or not fresh(event.get('captured_at_utc'),at,180)):
        return hold('EVENT_IDENTITY_OR_TIME_UNPROVEN')
    before=book_for(event,old,at);after=book_for(event,candidate,at)
    if before is None:return hold('OLD_BOOK_UNPROVEN')
    if after is None:return hold('NEW_BOOK_UNPROVEN')
    if not number(old.get('shares')) or old['shares']<=0 or not number(old.get('cost_usd')) or old['cost_usd']<0:
        return hold('OLD_POSITION_INVALID')
    sold=fill(before.get('bids_top'),old['shares'],False)
    if not sold or not sold['full']:return hold('NO_FULL_OLD_EXIT_DEPTH')
    size=candidate.get('shares')
    if not number(size) or size<=0:return hold('NEW_SIZE_INVALID')
    bought=fill(after.get('asks_top'),size,True)
    quoted=candidate.get('entry') or {}
    if (not bought or not bought['full'] or not quoted.get('full')
        or not number(quoted.get('net_usd')) or abs(bought['net_usd']-quoted['net_usd'])>1e-9):
        return hold('NEW_ENTRY_CHANGED_OR_INCOMPLETE')
    p_old=probability(event,before);p_new=probability(event,after)
    if (not number(p_old) or not number(p_new) or not number(candidate.get('probability'))
        or abs(p_new-candidate['probability'])>1e-9):return hold('PROBABILITY_IDENTITY_UNPROVEN')
    hold_edge=old['shares']*p_old-sold['net_usd']
    new_edge=size*p_new-bought['net_usd']
    improvement=new_edge-hold_edge
    receipt.update(old_probability=p_old,new_probability=p_new,old_exit=sold,new_entry=bought,
                   hold_expected_surplus_usd=hold_edge,new_expected_surplus_usd=new_edge,
                   incremental_expected_value_usd=improvement)
    if new_edge<=0 or improvement<=1e-9:return hold('HOLD_HAS_EQUAL_OR_BETTER_EXPECTED_VALUE')
    trial=deepcopy(state)
    trial['cash'][old['side']]+=sold['net_usd']
    pnl=sold['net_usd']-old['cost_usd']
    trial['realized'][old['side']]+=pnl
    del trial['positions'][slug]
    trial,result=open_candidate(trial,candidate,at)
    if result!='OPENED_SCENARIO_PAPER':return hold('NEW_ENTRY_'+result)
    action_id=sha256(json.dumps([VERSION,event['capture_generation_id'],slug,
        old.get('opened_at_utc'),old['token_id'],candidate['token_id'],size,bought['net_usd']],separators=(',',':')).encode()).hexdigest()
    closed=deepcopy(old)
    closed.update(status='CLOSED',closed_at_utc=at.isoformat(),close_reason='REPLACED_SCENARIO_PAPER',
                  realized_pnl=pnl,exit_receipt=sold,replacement_id=action_id)
    closed_key=slug+'#replacement-'+action_id
    if closed_key in trial['positions']:return hold('REPLACEMENT_ALREADY_RECORDED')
    trial['positions'][closed_key]=closed
    trial['positions'][slug].update(replacement_id=action_id,replaces_token_id=old['token_id'])
    receipt.update(decision='REPLACE',reason='BETTER_EXPECTED_VALUE_AFTER_SCENARIO_COSTS',
                   replacement_id=action_id,closed_position_key=closed_key,realized_exit_pnl_usd=pnl)
    return trial,receipt


def replace_for_event(state,event,candidates,at):
    """Choose at most one replacement per event/generation, independent of lane order."""
    unique={}
    for c in candidates:
        key=(c.get('token_id'),c.get('condition_id'),c.get('side'),c.get('shares'))
        if key not in unique or c.get('status') in ('ADMITTED','ADMITTED_RESEARCH_PAPER'):
            unique[key]=c
    checks=[consider(state,event,c,at) for c in unique.values()]
    winners=[(s,r) for s,r in checks if r['decision']=='REPLACE']
    if not winners:return state,[r for _,r in checks]
    selected=max(winners,key=lambda item:(item[1]['incremental_expected_value_usd'],item[1]['new_token_id']))
    receipts=[]
    for _,r in checks:
        if r['decision']=='REPLACE' and r['replacement_id']!=selected[1]['replacement_id']:
            r=dict(r,decision='HOLD',reason='BETTER_REPLACEMENT_SELECTED')
        receipts.append(r)
    return selected[0],receipts
