"""Pure local prospective ledger. Callers persist each returned state atomically."""
from copy import deepcopy
import hashlib
import json

from core.degree_transition_shadow_contract import taker_fee
from core.exact_boundary_code_identity_v2 import checked_identity, verify_cohort_identity
from core.exact_boundary_final_probability_v2 import digest, numeric, time
from work.exact_boundary_candidate_v2 import evaluate_entry

LANES = ('HOLD', 'TP25', 'TP50', 'TP90')
RULES = dict(budget_usd=5.0, minimum_final_edge=.08, fee_rate=.05,
             minimum_official_closed=20, maximum_book_age_seconds=300)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()).hexdigest()


def initialize(*, cohort_id, activated_at_utc):
    if not cohort_id or time(activated_at_utc) is None:
        raise ValueError('cohort identity and aware activation required')
    return dict(schema_version='exact_boundary_cohort_v2', cohort_id=cohort_id,
                activation_boundary_utc=activated_at_utc, last_processed_at_utc=activated_at_utc,
                rules=deepcopy(RULES), code_identity=checked_identity(), positions={}, events=[], processed={},
                safety=dict(paper_only=True, shadow_only=True, orders_sent=False, server_units_installed=False))


def apply_event(state, event, *, now_utc):
    """Idempotent evidence ingestion; settlement cannot alter a prior valid TP."""
    verify_cohort_identity(state)
    if state['rules'] != RULES:
        raise ValueError('frozen rules changed')
    now, previous = time(now_utc), time(state['last_processed_at_utc'])
    if now is None or now < previous:
        raise ValueError('processing clock moved backward')
    identity = event.get('event_id')
    if not isinstance(identity, str) or not identity:
        raise ValueError('event identity required')
    hashed = fingerprint(event)
    if identity in state['processed']:
        if state['processed'][identity] != hashed:
            raise ValueError('same event identity with changed evidence')
        return deepcopy(state)
    result = deepcopy(state)
    result['last_processed_at_utc'] = now_utc
    result['processed'][identity] = hashed
    record = dict(event_id=identity, evidence=deepcopy(event), processed_at_utc=now_utc, status='OBSERVATION_ONLY')
    kind = event.get('kind')
    if kind == 'candidate':
        candidate, receipt = event.get('candidate', {}), event.get('probability_receipt', {})
        decision = evaluate_entry(receipt, candidate, decision_at_utc=now_utc)
        record['decision'] = decision
        key = str(candidate.get('station')) + '|' + str(candidate.get('local_date'))
        boundary = time(state['activation_boundary_utc'])
        capture, available = time(candidate.get('quote_captured_at_utc')), time(receipt.get('available_at_utc'))
        if capture is None or available is None or min(capture, available) < boundary:
            record['reason'] = 'PRE_ACTIVATION_INPUT'
        elif key in result['positions']:
            record['reason'] = 'STATION_DAY_ALREADY_OWNED'
        elif decision['status'] == 'ELIGIBLE_PAPER_CANDIDATE':
            record['status'] = 'PAPER_ENTRY'
            result['positions'][key] = dict(entry=deepcopy(candidate), decision=decision,
                entered_at_utc=now_utc, source_event_id=identity,
                cost_usd=sum(f['total_cost_usd'] for f in decision['fills']),
                shares=decision['shares'], reached_at_utc=None, official=None,
                lanes={lane: {'status': 'OPEN', 'pnl_usd': None} for lane in LANES})
    elif kind in ('reached', 'book', 'settlement'):
        position = result['positions'].get(event.get('opportunity_id'))
        if position is None:
            record['reason'] = 'POSITION_MISSING'
        else:
            _update(position, event, record, now)
    else:
        record['reason'] = 'UNKNOWN_EVENT_KIND'
    result['events'].append(record)
    return result


def _update(position, event, record, now):
    entry = position['entry']
    kind = event['kind']
    received = time(event.get('received_at_utc'))
    if (any(event.get(k) != entry.get(k) for k in ('station', 'local_date', 'token_id'))
            or received is None or not time(position['entered_at_utc']) <= received <= now
            or not digest(event.get('source_sha256'))):
        record['reason'] = 'EVENT_IDENTITY_OR_TIME_UNPROVEN'
        return
    if kind == 'reached':
        observed = time(event.get('observed_at_utc'))
        running_max = event.get('observed_running_max_c')
        threshold = entry['interval_c']['low']
        if (event.get('settlement_identity_status') != 'PROVEN' or observed is None
                or not time(position['entered_at_utc']) <= observed <= received
                or event.get('observed_local_date') != entry['local_date']
                or not numeric(running_max) or not numeric(threshold) or running_max < threshold):
            record['reason'] = 'REACHED_SOURCE_UNPROVEN'
        elif position['reached_at_utc'] is None:
            # Processing time is the earliest instant this consumer may use the fact.
            position['reached_at_utc'] = now.isoformat()
            record['status'] = 'REACHED_RECORDED'
        return
    if kind == 'settlement':
        closed, payout = time(event.get('closed_at_utc')), event.get('payout')
        if (event.get('status') != 'RESOLVED' or not numeric(payout) or payout not in (0, 1)
                or closed is None or not time(position['entered_at_utc']) <= closed <= received):
            record['reason'] = 'OFFICIAL_SETTLEMENT_UNPROVEN'
            return
        if position['official'] is not None:
            same = (position['official']['payout'] == payout
                    and time(position['official']['closed_at_utc']) == closed)
            record['reason'] = 'OFFICIAL_ALREADY_FROZEN' if same else 'SETTLEMENT_CONFLICT'
            if not same:
                position.setdefault('settlement_conflicts', []).append(deepcopy(event))
                for lane in position['lanes'].values():
                    if lane['status'] != 'UNRESOLVED_SETTLEMENT_CONFLICT':
                        prior = deepcopy(lane)
                        lane.update(status='UNRESOLVED_SETTLEMENT_CONFLICT', pnl_usd=None,
                                    prior_accounting=prior)
            return
        position['official'] = deepcopy(event)
        for lane in position['lanes'].values():
            if lane['status'] == 'OPEN':
                lane.update(status='CLOSED_OFFICIAL', pnl_usd=position['shares'] * payout-position['cost_usd'],
                            exit_event_id=event['event_id'], closed_at_utc=closed.isoformat())
            elif time(lane['closed_at_utc']) > closed:
                lane.update(status='UNRESOLVED_TP_AFTER_SETTLEMENT', pnl_usd=None)
        record['status'] = 'OFFICIAL_APPLIED'
        return
    captured, reached = time(event.get('captured_at_utc')), time(position['reached_at_utc'])
    if (position['official'] is not None or reached is None or captured is None
            or not reached <= captured <= received
            or (now-captured).total_seconds() > RULES['maximum_book_age_seconds']
            or not event.get('book_hash')):
        record['reason'] = 'EXIT_BOOK_NONCAUSAL_OR_STALE'
        return
    levels = event.get('bids_top')
    minimum = event.get('order_min_size')
    if (not numeric(minimum) or not 0 < minimum <= position['shares']
            or not isinstance(levels, list) or not levels
            or not all(isinstance(l, dict) and numeric(l.get('price')) and 0 < l['price'] < 1
                       and numeric(l.get('size')) and l['size'] > 0 for l in levels)):
        record['reason'] = 'EXIT_BOOK_INVALID'
        return
    remaining, proceeds, fee, fills = position['shares'], 0., 0., []
    for level in sorted(levels, key=lambda l: l['price'], reverse=True):
        size = min(remaining, level['size'])
        if size <= 0:
            break
        proceeds += size * level['price']
        fee += taker_fee(size, level['price'], RULES['fee_rate'])
        fills.append(dict(price=level['price'], shares=size))
        remaining -= size
    if remaining > 1e-6:
        record['reason'] = 'FULL_EXIT_DEPTH_UNAVAILABLE'
        return
    pnl = proceeds-fee-position['cost_usd']
    for name in LANES[1:]:
        lane = position['lanes'][name]
        if lane['status'] == 'OPEN' and pnl/position['cost_usd'] >= int(name[2:])/100:
            lane.update(status='CLOSED_TP', pnl_usd=pnl, closed_at_utc=now.isoformat(),
                        exit_event_id=event['event_id'], fills=fills, fee_usd=fee)
    record['status'] = 'EXIT_BOOK_EVALUATED'


def report(state):
    summaries = {}
    positions = list(state['positions'].values())
    official = sum(p['official'] is not None and not p.get('settlement_conflicts') for p in positions)
    for name in LANES:
        values = [p['lanes'][name]['pnl_usd'] for p in positions if p['lanes'][name]['pnl_usd'] is not None]
        total, largest = sum(values), max([0]+values)
        summaries[name] = dict(entries=len(positions), accounted=len(values), pending_or_unresolved=len(positions)-len(values),
                               known_pnl_usd=total, pnl_without_largest_win_usd=total-largest,
                               review_gate_passed=(official >= 20 and len(values) == len(positions)
                                                   and total > 0 and total-largest > 0))
    return dict(cohort_id=state['cohort_id'], activation_boundary_utc=state['activation_boundary_utc'],
                independent_official_closed_station_days=official,
                minimum_official_closed=20, remaining_official_closes=max(0, 20-official),
                lanes=summaries, lanes_are_alternatives=True, profit_proven=False)
