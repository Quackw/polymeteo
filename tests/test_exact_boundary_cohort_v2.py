from copy import deepcopy

import pytest

from test_exact_boundary_candidate_v2 import fixture
from work.exact_boundary_cohort_v2 import apply_event, initialize, report


def entered():
    r, c = fixture(); r['rows'][1]['probability'] = .5; r['rows'][2]['probability'] = .3
    state = initialize(cohort_id='test', activated_at_utc='2026-09-07T14:00:00Z')
    event = dict(event_id='entry', kind='candidate', candidate=c, probability_receipt=r)
    return apply_event(state, event, now_utc='2026-09-07T14:00:30Z'), event


def event(kind, **kw):
    return dict(event_id=kind, kind=kind, opportunity_id='SAEZ|2026-09-07',
                station='SAEZ', local_date='2026-09-07', token_id='yes11',
                source_sha256='a'*64, received_at_utc='2026-09-08T08:00:01Z', **kw)


def settle(state):
    e = event('settlement', status='RESOLVED', payout=0, closed_at_utc='2026-09-08T08:00:00Z')
    return apply_event(state, e, now_utc='2026-09-08T08:00:02Z')


def test_end_to_end_unhit_tp_official_fallback_and_idempotence():
    s, e = entered(); before = deepcopy(s)
    assert len(s['positions']) == 1
    assert apply_event(s, e, now_utc='2026-09-07T14:01:00Z') == before
    closed = settle(s)
    assert s == before
    p = closed['positions']['SAEZ|2026-09-07']
    assert all(l['status'] == 'CLOSED_OFFICIAL' and l['pnl_usd'] == -p['cost_usd'] for l in p['lanes'].values())
    assert report(closed)['remaining_official_closes'] == 19
    assert not any(l['review_gate_passed'] for l in report(closed)['lanes'].values())


def test_baseline_cannot_become_new_cohort_entry():
    _, e = entered()
    s = initialize(cohort_id='later', activated_at_utc='2026-09-07T14:00:25Z')
    s = apply_event(s, e, now_utc='2026-09-07T14:00:30Z')
    assert not s['positions']
    assert s['events'][-1]['reason'] == 'PRE_ACTIVATION_INPUT'


def test_duplicate_station_day_and_changed_evidence():
    s, e = entered(); e['event_id'] = 'second-entry'
    s = apply_event(s, e, now_utc='2026-09-07T14:00:40Z')
    assert len(s['positions']) == 1
    assert s['events'][-1]['reason'] == 'STATION_DAY_ALREADY_OWNED'
    e['candidate']['token_id'] = 'changed'
    with pytest.raises(ValueError, match='changed evidence'):
        apply_event(s, e, now_utc='2026-09-07T14:00:50Z')


def reached(s):
    e = event('reached', observed_at_utc='2026-09-07T14:59:00Z', settlement_identity_status='PROVEN',
              observed_running_max_c=11, observed_local_date='2026-09-07')
    e['received_at_utc'] = '2026-09-07T15:00:00Z'
    return apply_event(s, e, now_utc='2026-09-07T15:00:10Z')


def book(s, captured='2026-09-07T15:00:20Z', size=100):
    e = event('book', captured_at_utc=captured, bids_top=[dict(price=.5, size=size)],
              book_hash='exit', order_min_size=5)
    e['received_at_utc'] = '2026-09-07T15:00:25Z'
    return apply_event(s, e, now_utc='2026-09-07T15:00:30Z')


def test_valid_tp_survives_official_loss():
    s, _ = entered(); s = book(reached(s)); s = settle(s)
    lanes = s['positions']['SAEZ|2026-09-07']['lanes']
    assert lanes['HOLD']['pnl_usd'] < 0
    assert all(lanes[n]['status'] == 'CLOSED_TP' and lanes[n]['pnl_usd'] > 0 for n in ('TP25', 'TP50', 'TP90'))


@pytest.mark.parametrize('capture,size', [('2026-09-07T15:00:05Z', 100), ('2026-09-07T15:00:20Z', 1)])
def test_pre_receipt_book_and_insufficient_depth_cannot_realize_profit(capture, size):
    s, _ = entered(); s = book(reached(s), capture, size); s = settle(s)
    assert all(l['pnl_usd'] < 0 for l in s['positions']['SAEZ|2026-09-07']['lanes'].values())


def test_settlement_token_mismatch_keeps_position_open():
    s, _ = entered()
    e = event('settlement', status='RESOLVED', payout=1, closed_at_utc='2026-09-08T08:00:00Z')
    e['token_id'] = 'other'
    s = apply_event(s, e, now_utc='2026-09-08T08:00:02Z')
    assert report(s)['independent_official_closed_station_days'] == 0


@pytest.mark.parametrize('field,value', [('observed_running_max_c', 10), ('observed_running_max_c', None),
    ('observed_local_date', '2026-09-06'), ('observed_at_utc', '2026-09-07T13:00:00Z')])
def test_reached_flag_needs_actual_matching_temperature(field, value):
    s, _ = entered()
    e = event('reached', observed_at_utc='2026-09-07T14:59:00Z', settlement_identity_status='PROVEN',
              observed_running_max_c=11, observed_local_date='2026-09-07')
    e['received_at_utc'] = '2026-09-07T15:00:00Z'; e[field] = value
    s = apply_event(s, e, now_utc='2026-09-07T15:00:10Z')
    assert s['positions']['SAEZ|2026-09-07']['reached_at_utc'] is None


@pytest.mark.parametrize('field,value', [('payout', 1), ('closed_at_utc', '2026-09-08T07:00:00Z')])
def test_conflicting_official_evidence_cannot_count_toward_success(field, value):
    s, _ = entered(); s = settle(s)
    e = event('settlement', status='RESOLVED', payout=0, closed_at_utc='2026-09-08T08:00:00Z')
    e['event_id'] = 'conflicting-official'; e[field] = value
    s = apply_event(s, e, now_utc='2026-09-08T08:00:03Z')
    summary = report(s)
    assert summary['independent_official_closed_station_days'] == 0
    assert all(l['accounted'] == 0 for l in summary['lanes'].values())
    assert s['positions']['SAEZ|2026-09-07']['lanes']['HOLD']['prior_accounting']['pnl_usd'] < 0
