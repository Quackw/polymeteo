"""Isolated paper lifecycle. No I/O or real orders; caller owns atomic persistence.

Policy must be supplied explicitly. Existing exposure consumes all limits.
A full exit can occur without a new candidate. New tokens need existing admission.
"""
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from core.paper_position_replacement_v1 import book_for, probability
from core.final_bucket_no_shadow_v1 import fill, fresh, number


def transition(state, event, candidates, at, policy):
    original=state
    state=deepcopy(state); receipts=[]
    slug=event.get('event_slug'); generation=event.get('capture_generation_id')
    if (not slug or not generation or not fresh(event.get('captured_at_utc'),at,180)
        or policy.get('orders_allowed') is not False):
        return original,[{'reason':'EVENT_OR_POLICY_UNPROVEN'}]
    if event.get('icao') not in policy['active_stations']:
        return original,[{'reason':'OUTSIDE_ACTIVE_SCOPE'}]
    # The persistent runner must additionally reject previously processed generations.
    seen=state.setdefault('lifecycle_last_generation',{})
    if seen.get(slug)==generation:return original,[{'reason':'DUPLICATE_GENERATION'}]
    def same(p):return p.get('station')==event['icao'] and p.get('local_date')==event['local_date']
    # Require source-bound fresh weather for exits as well as entries.
    weather=event.get('weather') or {}
    temp=((weather.get('heating_inputs') or {}).get('fields') or {}).get('temperature_c') or {}
    source_ok=(not event.get('source_missing') and temp.get('station')==event['icao']
               and temp.get('status')=='FRESH' and fresh(temp.get('observed_at_utc'),at,1800)
               and (weather.get('settlement_source_authority') or {}).get('status')=='PROVEN')
    for key,p in state['positions'].items():
        if p.get('status')!='OPEN' or not same(p):continue
        b=book_for(event,p,at); prob=probability(event,b) if b else None
        sold=fill(b.get('bids_top'),p['shares'],False) if b else None
        reason='HOLD'
        if not source_ok or prob is None:reason='EXIT_INPUT_UNPROVEN'
        elif not sold or not sold['full']:reason='NO_FULL_EXIT_DEPTH'
        elif sold['net_usd']>p['shares']*prob+1e-9:
            pnl=sold['net_usd']-p['cost_usd'];state['cash'][p['side']]+=sold['net_usd'];state['realized'][p['side']]+=pnl
            p.update(status='CLOSED',closed_at_utc=at.isoformat(),realized_pnl=pnl,exit_receipt=sold,
                     close_reason='INDEPENDENT_EXPECTED_VALUE_EXIT')
            reason='EXIT'
        receipts.append(dict(position_key=key,reason=reason,probability=prob))
    # Best expected dollar surplus first; old positions are never hidden to pass caps.
    def score(c):return c.get('shares',0)*c.get('probability',0)-(c.get('entry') or {}).get('net_usd',0)
    for c in sorted(candidates,key=score,reverse=True):
        reason=None;entry=c.get('entry') or {};cost=entry.get('net_usd');side=c.get('side')
        if (c.get('event_slug')!=slug or not same(c) or c.get('status') not in ('ADMITTED','ADMITTED_RESEARCH_PAPER')
            or c.get('scope_revision')!=policy['scope_revision'] or not source_ok):reason='ADMISSION_UNPROVEN'
        elif any(same(p) and p.get('token_id')==c.get('token_id') and p.get('side')==side for p in state['positions'].values()):reason='TOKEN_ALREADY_SEEN'
        elif side not in ('YES','NO') or not number(cost) or not 1<=cost<=5:reason='INVALID_ENTRY'
        else:
            b=book_for(event,c,at);prob=probability(event,b) if b else None
            actual=fill(b.get('asks_top'),c['shares'],True) if b else None
            opens=[p for p in state['positions'].values() if p.get('status')=='OPEN'];event_opens=[p for p in opens if same(p)]
            if prob is None or abs(prob-c['probability'])>1e-9 or not actual or not actual['full'] or abs(actual['net_usd']-cost)>1e-9:reason='ENTRY_CHANGED'
            elif len(event_opens)>=policy['max_event_positions']:reason='EVENT_POSITION_CAP'
            elif any(not number(p.get('cost_usd')) or p['cost_usd']<0 for p in opens):reason='EXPOSURE_UNPROVEN'
            elif sum(Decimal(str(p['cost_usd'])) for p in event_opens)+Decimal(str(cost))>Decimal(str(policy['max_event_cost_usd'])):reason='EVENT_COST_CAP'
            elif len([p for p in opens if p.get('scope_revision')==policy['scope_revision']])>=policy['max_current_positions']:reason='POSITION_CAP'
            elif sum(Decimal(str(p['cost_usd'])) for p in opens)+Decimal(str(cost))>Decimal(str(policy['max_total_cost_usd'])):reason='COMBINED_OPEN_COST_CAP'
            elif state['cash'][side]<cost:reason='INSUFFICIENT_CASH'
            else:
                key=slug+'#leg-'+sha256((side+c['token_id']).encode()).hexdigest()[:24]
                state['cash'][side]-=cost
                state['positions'][key]=dict(c,status='OPEN',cost_usd=cost,opened_at_utc=at.isoformat(),lifecycle_version='paper_event_lifecycle_v1')
                reason='OPENED_SCENARIO_PAPER'
        receipts.append(dict(token_id=c.get('token_id'),reason=reason))
    seen[slug]=generation
    return state,receipts
