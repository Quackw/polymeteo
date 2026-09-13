from copy import deepcopy

import pytest

from work.audit_exact_boundary_exit_accounting_v2 import reconcile


def state():
    return {'opportunities': {'CITY|2026-08-18': {
        'target_reached_at_utc': '2026-08-18T12:00:00Z',
        'execution_policies': {'EXACT_BOUNDARY_ADAPTIVE': {
            'entered_at_utc': '2026-08-18T10:00:00Z', 'shares': 10, 'entry_total_cost_usd': 1.05,
            'exit_lanes': {'HOLD_OFFICIAL': {
                'status': 'CLOSED_OFFICIAL', 'settlement_identity': 'EXACT_TARGET_TOKEN',
                'closed_at_utc': '2026-08-19T08:00:00Z', 'official_token_payout': 0},
                'TP25': {'status': 'ACTIVE'}, 'TP50': {'status': 'ACTIVE'}, 'TP90': {'status': 'ACTIVE'}}}}}}}


def test_official_loss_closes_every_unhit_lane_without_mutating_history():
    s = state()
    before = deepcopy(s)
    result = reconcile(s, '2026-08-20T00:00:00Z')
    assert s == before
    assert all(r['status'] == 'CLOSED_OFFICIAL_FALLBACK' for r in result['rows'])
    assert all(r['pnl_usd'] == -1.05 for r in result['rows'])


def add_tp(s, quote='2026-08-18T13:00:00Z'):
    policy = s['opportunities']['CITY|2026-08-18']['execution_policies']['EXACT_BOUNDARY_ADAPTIVE']
    policy['exit_lanes']['TP25'] = {
        'status': 'CLOSED_TP_DEPTH_PROVEN', 'closed_at_utc': quote,
        'exit_fill': {'quote_captured_at_utc': quote, 'book_hash': 'book', 'shares': 10,
                      'gross_proceeds_usd': 2, 'exit_fee_usd': .1, 'net_proceeds_usd': 1.9}}


def test_proven_tp_is_preserved_over_later_official_loss():
    s = state(); add_tp(s)
    result = reconcile(s, '2026-08-20T00:00:00Z')
    assert result['rows'][0]['pnl_usd'] == pytest.approx(.85)
    assert result['rows'][0]['status'] == 'CLOSED_TP_VALIDATED'


def test_pre_trigger_book_is_unresolved_not_counted_as_profit_or_silent_loss():
    s = state(); add_tp(s, '2026-08-18T11:59:00Z')
    result = reconcile(s, '2026-08-20T00:00:00Z')
    assert result['rows'][0]['status'] == 'UNRESOLVED_TP_EVIDENCE'
    assert result['summaries']['TP25']['complete_cohort_pnl_usd'] is None


def test_future_settlement_does_not_close_position():
    result = reconcile(state(), '2026-08-18T23:00:00Z')
    assert all(r['status'] == 'PENDING_OFFICIAL' for r in result['rows'])


def test_partial_exit_cannot_close_full_position():
    s = state(); add_tp(s)
    s['opportunities']['CITY|2026-08-18']['execution_policies']['EXACT_BOUNDARY_ADAPTIVE']['exit_lanes']['TP25']['exit_fill']['shares'] = 5
    assert reconcile(s, '2026-08-20T00:00:00Z')['rows'][0]['status'] == 'UNRESOLVED_TP_EVIDENCE'
