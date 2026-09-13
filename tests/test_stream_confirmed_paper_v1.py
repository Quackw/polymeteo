from copy import deepcopy
import json
from pathlib import Path

import pytest

from core.free_paper_strategies_v2 import fill_leg as old_fill_leg
from core.stream_book_confirmation_v1 import encoded, sha
from core.stream_confirmed_paper_v1 import fill_leg, pack_capture, replay_fill
from tests.test_stream_book_confirmation_v1 import fixture, rewrite_frame, START, SCOPE

POLICY = json.loads((Path(__file__).resolve().parents[1]/'config/stream_confirmed_paper_v1.json').read_text())


def sample():
    records, book = fixture()
    leg = dict(token_id='123', condition_id=SCOPE['123'], requested_shares=5.,
        fees_enabled=True, fee_rate=.05, limit_price=.61, cash_reservation_usd=4.)
    intent = dict(decision_at_utc=START.isoformat())
    body = dict(c=SCOPE['123'], ao=True, t=[dict(t='123', o='Yes')],
        mos=5, mts=.01, fd=dict(r=.05, e=1, to=True), mbf=1000, tbf=1000)
    raw = encoded(body)
    info = dict(status='OK', body=body, raw=raw, receipt=dict(book['receipt'],
        url='https://clob.polymarket.com/clob-markets/'+SCOPE['123'], sha256=sha(raw)))
    session = dict(schema_version='public_book_stream_session_v1', scope=SCOPE,
        policy=POLICY['confirmation_policy'], records=records)
    return intent, leg, info, book, session


def rebind(info, book, session):
    for response in (info, book):
        response['raw'] = encoded(response['body'])
        response['receipt']['sha256'] = sha(response['raw'])
    rewrite_frame(session['records'][4], dict(book['body'], event_type='book'))
    session['records'][-1]['sha256'] = book['receipt']['sha256']


def test_confirmed_old_snapshot_changes_only_isolated_execution():
    intent, leg, info, book, session = sample()
    before = deepcopy((intent, leg, info, book, session, POLICY))
    old = old_fill_leg(intent, leg, info['body'], book['body'], [info['receipt'], book['receipt']], POLICY['paper_policy']['execution'])
    assert old['status'] == 'UNFILLED' and old['reason'] == 'book_server_time_stale_or_future'
    result = fill_leg(intent, leg, info, book, session, POLICY)
    assert result['status'] == 'SIMULATED_FOK_FILL' and result['shares'] == 5
    assert result['cost_usd'] == 3 and result['fee_upper_usd'] == pytest.approx(.06)
    assert result['fee_share_deduction'] == pytest.approx(.1)
    assert result['actual_fill'] is False and result['actual_orders_allowed'] is False
    assert result['book_confirmation']['agreement']['internal_age_seconds'] == pytest.approx(202.1)
    assert before == (intent, leg, info, book, session, POLICY)


@pytest.mark.parametrize('failure,reason', [
    ('thin', 'fok_visible_depth_unfilled'), ('price', 'fok_visible_depth_unfilled'),
    ('fee', 'fee_changed_or_unproven'), ('closed', 'post_decision_market_closed_or_wrong'),
    ('minimum', 'order_minimum_or_tick_changed'), ('reserve', 'reservation_exceeded'),
    ('mismatch', 'no_full_state_match'), ('info_raw', 'response_binding'),
    ('info_endpoint', 'response_endpoint'), ('no_pong', 'missing_or_stale_pong'),
    ('ws_endpoint', 'websocket_endpoint'), ('policy', 'base_recipe_changed'),
])
def test_unconfirmed_or_unexecutable_leg_costs_zero(failure, reason):
    intent, leg, info, book, session = sample()
    policy = deepcopy(POLICY)
    if failure == 'thin':book['body']['asks'][0]['size'] = '9'
    if failure == 'price':book['body']['asks'][0]['price'] = '.7'
    if failure == 'fee':info['body']['fd']['r'] = .07
    if failure == 'closed':info['body']['ao'] = False
    if failure == 'minimum':info['body']['mos'] = book['body']['min_order_size'] = 10
    if failure == 'reserve':leg['cash_reservation_usd'] = 1
    rebind(info, book, session)
    if failure == 'mismatch':
        payload = json.loads(session['records'][4]['payload']);payload['bids'][0]['size'] = '135'
        rewrite_frame(session['records'][4], payload)
    if failure == 'info_raw':info['body']['ao'] = False
    if failure == 'info_endpoint':info['receipt']['url'] = 'https://example.invalid/'
    if failure == 'no_pong':session['records'][5].update(kind='websocket_sent', payload='PING')
    if failure == 'ws_endpoint':session['records'][1]['endpoint'] = 'wss://example.invalid/'
    if failure == 'policy':policy['paper_policy']['execution']['visible_depth_fraction'] = 1
    result = fill_leg(intent, leg, info, book, session, policy)
    assert result['status'] == 'UNFILLED' and reason in result['reason']
    assert result['shares'] == result['cost_usd'] == result['fee_upper_usd'] == 0


def test_capture_json_roundtrip_replays_fill_and_does_not_trust_proof_hint():
    intent, leg, info, book, session = sample()
    responses = {('info', leg['condition_id']): info, ('book', '123'): book}
    capture = pack_capture(dict(responses=responses, sessions=[session],
        selected_session_by_token={'123': 0}, attempts=[dict(connection=0, responses=responses)],
        proofs={'123': dict(status='MADE_UP')}, fatal_error=None))
    loaded = json.loads(encoded(capture))
    assert replay_fill(intent, leg, loaded, POLICY) == fill_leg(intent, leg, info, book, session, POLICY)
    loaded['sessions'][0]['records'][5].update(kind='websocket_sent', payload='PING')
    loaded['proofs']['123']['status'] = 'CONFIRMED_PUBLIC_BOOK'
    assert replay_fill(intent, leg, loaded, POLICY)['status'] == 'UNFILLED'
    assert 'body_utf8' in loaded['attempts'][0]['responses'][0]['response']


def test_fatal_capture_never_enters():
    intent, leg, *_ = sample()
    result = replay_fill(intent, leg, dict(schema_version='stream_confirmed_paper_capture_v1', fatal_error='shutdown'), POLICY)
    assert result['reason'] == 'stream_capture_fatal_error' and result['shares'] == 0
