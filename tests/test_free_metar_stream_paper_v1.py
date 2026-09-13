"""Synthetic end-to-end execution and accounting, never a profit claim."""
from datetime import timedelta
import gzip
import json
from pathlib import Path
import sqlite3

import pytest

from core.stream_book_confirmation_v1 import encoded, sha
from core.stream_confirmed_paper_v1 import pack_capture
from work.run_free_metar_stream_paper_v1 import run, stored
from work.replay_free_metar_stream_paper_v1 import replay
from test_free_metar_paper_v1 import fixture as base_fixture, AT, NOW, public

ROOT = Path(__file__).resolve().parents[1]


def fixture(tmp_path, *, mismatched=False):
    root, data, output, row, view, gamma, base_policy = base_fixture(tmp_path)
    policy = json.loads((ROOT/'config/stream_confirmed_paper_v1.json').read_text())
    (root/'config/stream_confirmed_paper_v1.json').write_bytes(encoded(policy))
    supplied = json.loads((data/'responses.json').read_bytes())
    scope = {c['token_id']: c['condition_id'] for c in view['contracts']}
    responses = {}
    for key, value in supplied.items():
        kind, identifier = key.split(':', 1)
        if kind == 'event':continue
        body = json.loads(value['body_utf8'])
        if kind == 'book':
            body.update(hash='a'*40, timestamp=str(int((NOW-timedelta(seconds=200)).timestamp()*1000)))
            value = public(kind, identifier, body, value['receipt']['received_at_utc'])
        responses[kind, identifier] = dict(status='OK', body=body, raw=value['body_utf8'].encode(), receipt=value['receipt'])
    records = []
    def add(seconds, kind, **values):
        records.append(dict(sequence=len(records), kind=kind, at_utc=(NOW+timedelta(seconds=1+seconds)).isoformat(), elapsed_ms=seconds*1000, **values))
    def received(seconds, value):
        raw = value.encode() if isinstance(value, str) else encoded(value)
        add(seconds, 'websocket_received', payload=raw.decode(), payload_bytes=len(raw), sha256=sha(raw))
    add(0, 'session_started')
    add(.1, 'websocket_open', endpoint='wss://ws-subscriptions-clob.polymarket.com/ws/market')
    add(.11, 'websocket_sent', payload=json.dumps(dict(type='market', assets_ids=list(scope))))
    add(.12, 'websocket_sent', payload='PING')
    books = [dict(responses['book', asset]['body'], event_type='book') for asset in scope]
    if mismatched:
        next(b for b in books if b['asset_id'] == '101')['bids'] = [dict(price='.24', size='21')]
    received(.2, books)
    received(.3, 'PONG')
    for asset in scope:
        add(3, 'http', role='book', token_id=asset, condition_id=scope[asset], error=None, **responses['book', asset]['receipt'])
    session = dict(schema_version='public_book_stream_session_v1', scope=scope, policy=policy['confirmation_policy'], records=records)
    capture = pack_capture(dict(responses=responses, sessions=[session], attempts=[dict(connection=0, responses=responses)],
        selected_session_by_token={asset: 0 for asset in scope}, fatal_error=None, unconfirmed_tokens=[]))
    (data/'stream_capture.json').write_bytes(encoded(capture))
    return root, data, output


def test_decisions_execution_and_replay_with_old_source_time(tmp_path):
    root, data, output = fixture(tmp_path)
    source_before = (data/'source.sqlite').read_bytes()
    result = run(root, output, input_dir=data, as_of=AT)
    assert result['status'] == 'OK', result
    assert result['new_decisions'] == 12 and result['simulated_filled_legs'] == 18
    assert result['profit_verified'] is False and result['actual_orders_sent'] is False
    assert all(p['lower_fee_scenario_closed_pnl_usd'] == 0 for p in result['portfolios'].values())
    checked = replay(output/'evidence.sqlite', output/'latest.json')
    assert checked['decisions_checked'] == 12 and checked['fills_checked'] == 18
    with sqlite3.connect(output/'evidence.sqlite') as db:
        decisions = list(db.execute('SELECT * FROM decisions'))
        attempts = list(db.execute('SELECT * FROM attempts'))
    second = run(root, output, input_dir=data, as_of=AT)
    assert second['new_decisions'] == 0 and second['attempted_legs'] == 0
    with sqlite3.connect(output/'evidence.sqlite') as db:
        assert list(db.execute('SELECT * FROM decisions')) == decisions
        assert list(db.execute('SELECT * FROM attempts')) == attempts
    assert (data/'source.sqlite').read_bytes() == source_before
    replay(output/'evidence.sqlite', output/'latest.json')


def test_disagreement_retains_only_independently_confirmed_basket_leg(tmp_path):
    root, data, output = fixture(tmp_path, mismatched=True)
    result = run(root, output, input_dir=data, as_of=AT)
    assert result['status'] == 'OK'
    assert result['portfolios']['noaa_only/adjacent_basket']['partial_baskets'] == 1
    assert result['portfolios']['noaa_only/exact_yes']['status_counts'] == {'UNFILLED': 1}
    assert result['portfolios']['saved_current_model/exact_yes']['open_positions'] == 1
    replay(output/'evidence.sqlite', output/'latest.json')


@pytest.mark.parametrize('target', ['fill', 'stream', 'interrupted'])
def test_replay_detects_changes_and_interrupted_intent_is_not_retried(tmp_path, target):
    root, data, output = fixture(tmp_path)
    run(root, output, input_dir=data, as_of=AT)
    with sqlite3.connect(output/'evidence.sqlite') as db:
        if target == 'interrupted':
            db.execute('DELETE FROM attempts')
        elif target == 'fill':
            key, attempt = next(iter(stored(db, 'attempts').items()))
            attempt['fills'][0]['cost_usd'] -= .01
            raw = encoded(attempt)
            db.execute('UPDATE attempts SET body=?,sha=? WHERE id=?', (gzip.compress(raw, mtime=0), sha(raw), key))
        else:
            capture_sha = next(iter(stored(db, 'attempts').values()))['stream_capture_sha256']
            db.execute('UPDATE inputs SET body=? WHERE sha=?', (gzip.compress(b'{}'), capture_sha))
    if target == 'interrupted':
        result = run(root, output, input_dir=data, as_of=AT)
        assert result['attempted_legs'] == 0
        assert all(p['status_counts'] == {'UNFILLED': 1} for p in result['portfolios'].values())
        replay(output/'evidence.sqlite', output/'latest.json')
    else:
        with pytest.raises(ValueError):replay(output/'evidence.sqlite', output/'latest.json')


def test_later_official_outcome_closes_and_revision_quarantines_cashflow(tmp_path):
    from work.run_native_outcome_score_v1 import record_response
    root, data, output = fixture(tmp_path)
    run(root, output, input_dir=data, as_of=AT)
    supplied = json.loads((data/'responses.json').read_bytes())
    event_key = next(k for k in supplied if k.startswith('event:'))
    gamma = json.loads(supplied[event_key]['body_utf8'])
    policy = json.loads((ROOT/'config/free_metar_outcome_score_v1.json').read_bytes())
    base = json.loads((ROOT/'config/free_metar_paper_v1.json').read_bytes())
    def resolve(winner, at):
        for index, market in enumerate(gamma['markets']):
            market.update(closed=True, umaResolutionStatus='resolved', closedTime='2026-09-08T22:00:00+00:00',
                outcomePrices=[int(index==winner), int(index!=winner)])
        value = public('event', gamma['slug'], gamma, at)
        with sqlite3.connect(data/'source.sqlite') as db:
            record_response(db, gamma['slug'], dict(status='OK',raw=value['body_utf8'].encode(),receipt=value['receipt']),
                dict(day='2026-09-08'), at, policy)
        (data/'source_latest.json').write_bytes(encoded(dict(status='OK',identity=base['source_score_identity'],generated_at_utc=at)))
        return run(root, output, input_dir=data, as_of=at)
    closed = resolve(1, '2026-09-09T01:00:00+00:00')
    assert all(p['closed_positions']==1 for p in closed['portfolios'].values())
    assert closed['portfolios']['noaa_only/exact_yes']['lower_fee_scenario_closed_pnl_usd'] > 0
    assert closed['portfolios']['saved_current_model/exact_yes']['lower_fee_scenario_closed_pnl_usd'] < 0
    assert replay(output/'evidence.sqlite', output/'latest.json')['closed_positions_checked'] == 12
    revised = resolve(2, '2026-09-09T02:00:00+00:00')
    assert all(p['closed_positions']==0 and p['lower_fee_scenario_closed_pnl_usd']==0 and p['entry_frozen']
        for p in revised['portfolios'].values())
    replay(output/'evidence.sqlite', output/'latest.json')
