from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

import pytest

from core.stream_book_confirmation_v1 import confirm_book, encoded
from core.bounded_public_book_stream_v1 import confirmed_reads


POLICY = json.loads((Path(__file__).resolve().parents[1] / 'config/stream_book_confirmation_v1.json').read_text())
START = datetime(2026, 9, 8, 7, tzinfo=timezone.utc)
SCOPE = {'123': '0x' + 'a'*64}


def fixture():
    book = dict(asset_id='123', market=SCOPE['123'], timestamp=str(int((START.timestamp()-200)*1000)),
        hash='a'*40, bids=[dict(price='0.4', size='150')], asks=[dict(price='0.6', size='200')],
        tick_size='0.01', min_order_size='5')
    raw = encoded(book)
    receipt = dict(http_status=200, url='https://clob.polymarket.com/book?token_id=123',
        sha256=hashlib.sha256(raw).hexdigest(), request_started_at_utc=(START+timedelta(seconds=2)).isoformat(),
        received_at_utc=(START+timedelta(seconds=2.1)).isoformat())
    response = dict(status='OK', raw=raw, body=book, receipt=receipt)
    rows = []

    def add(at, kind, **kwargs):
        rows.append(dict(sequence=len(rows), at_utc=(START+timedelta(seconds=at)).isoformat(), elapsed_ms=at*1000, kind=kind, **kwargs))

    def received(at, payload):
        message = payload if isinstance(payload, str) else json.dumps(payload)
        add(at, 'websocket_received', payload=message, payload_bytes=len(message.encode()), sha256=hashlib.sha256(message.encode()).hexdigest())

    add(0, 'session_started')
    add(.1, 'websocket_open', endpoint='wss://ws-subscriptions-clob.polymarket.com/ws/market')
    add(.11, 'websocket_sent', payload=json.dumps(dict(type='market', assets_ids=['123'])))
    add(.12, 'websocket_sent', payload='PING')
    received(.2, dict(book, event_type='book'))
    received(.3, 'PONG')
    add(2.1, 'http', role='book', token_id='123', condition_id=SCOPE['123'], error=None, **receipt)
    return rows, response


def check(rows, response):
    return confirm_book(SCOPE, rows, response, START.isoformat(), POLICY)


def rewrite_frame(row, payload):
    row['payload'] = json.dumps(payload)
    row['payload_bytes'] = len(row['payload'].encode())
    row['sha256'] = hashlib.sha256(row['payload'].encode()).hexdigest()


def test_old_source_time_requires_full_receipt_time_proof():
    rows, response = fixture()
    result = check(rows, response)
    assert result['status'] == 'CONFIRMED_PUBLIC_BOOK'
    assert result['agreement']['internal_age_seconds'] == pytest.approx(202.1)
    assert result['actual_orders_allowed'] is False and result['actual_fill'] is False


@pytest.mark.parametrize('case,reason', [
    ('no_pong', 'missing_or_stale_pong'), ('future_pong', 'missing_or_stale_pong'),
    ('wrong_subscription', 'subscription_mismatch'), ('wrong_volume', 'no_full_state_match'),
    ('bad_frame_sha', 'frame_binding'), ('journal_gap', 'journal_gap'),
    ('clock_jump', 'wall_clock_jump'), ('disconnect', 'connection_or_capture_failed'),
    ('too_early', 'post_decision_clock'), ('slow_http', 'http_slow'),
    ('raw_changed', 'rest_body_binding'), ('wrong_endpoint', 'endpoint'),
])
def test_failed_evidence_is_not_confirmation(case, reason):
    rows, response = fixture()
    if case == 'no_pong':
        rows[5].update(kind='websocket_sent', payload='PING')
    elif case == 'future_pong':
        rows[5]['at_utc'] = (START+timedelta(seconds=2.2)).isoformat()
        rows[5]['elapsed_ms'] = 2200
        rows[6]['at_utc'] = (START+timedelta(seconds=2.3)).isoformat()
        rows[6]['elapsed_ms'] = 2300
    elif case == 'wrong_subscription':
        rows[2]['payload'] = json.dumps(dict(type='market', assets_ids=['456']))
    elif case == 'wrong_volume':
        p = json.loads(rows[4]['payload']); p['bids'][0]['size'] = '135'; rewrite_frame(rows[4], p)
    elif case == 'bad_frame_sha':
        rows[4]['sha256'] = 'b'*64
    elif case == 'journal_gap':
        rows[2]['sequence'] = 10
    elif case == 'clock_jump':
        rows[5]['at_utc'] = (START+timedelta(seconds=1.8)).isoformat()
    elif case == 'disconnect':
        rows[5]['kind'] = 'websocket_close'
    elif case == 'too_early':
        response['receipt']['request_started_at_utc'] = START.isoformat()
    elif case == 'slow_http':
        response['receipt']['received_at_utc'] = (START+timedelta(seconds=6)).isoformat()
    elif case == 'raw_changed':
        response['body']['asks'][0]['size'] = '1'
    elif case == 'wrong_endpoint':
        response['receipt']['url'] = 'https://example.invalid/book'
    result = check(rows, response)
    assert result['status'] == 'UNCONFIRMED' and reason in result['reason']


def test_later_closure_does_not_rewrite_prior_confirmation():
    rows, response = fixture()
    before = check(rows, response)
    rows.append(dict(sequence=len(rows), kind='websocket_close', at_utc=(START+timedelta(seconds=3)).isoformat(), elapsed_ms=3000))
    assert check(rows, response) == before


def test_changed_policy_needs_new_version():
    rows, response = fixture()
    p = deepcopy(POLICY);p['max_pong_age_seconds'] = 100
    result = confirm_book(SCOPE, rows, response, START.isoformat(), p)
    assert result['status'] == 'UNCONFIRMED' and 'new_version' in result['reason']


def test_second_connection_fetches_metadata_if_first_never_became_ready():
    from datetime import datetime, timezone
    sessions, queries = [], []

    class Session:
        def __init__(self, scope, p):
            sessions.append(self);self.index = len(sessions)
        def start(self):return self.index == 2
        def confirm(self, response, decision):return dict(status='CONFIRMED_PUBLIC_BOOK')
        def stop(self):pass
        def export(self):return dict(index=self.index)

    class Transport:
        def batch(self, requested):
            queries.extend(requested)
            return {k: dict(status='OK') for k in requested}

    at = (datetime.now(timezone.utc)-timedelta(seconds=3)).isoformat()
    result = confirmed_reads(Transport(), [('info', SCOPE['123']), ('book', '123')], SCOPE, at, POLICY, session_factory=Session)
    assert queries == [('info', SCOPE['123']), ('book', '123')]
    assert len(result['sessions']) == 2 and result['unconfirmed_tokens'] == []


def test_failed_confirmation_gets_one_resync_and_remains_unconfirmed():
    sessions = []
    class Session:
        def __init__(self, scope, p):sessions.append(self)
        def start(self):return True
        def confirm(self, response, decision):return dict(status='UNCONFIRMED', reason='depth_mismatch')
        def stop(self):pass
        def export(self):return {}
    class Transport:
        def batch(self, queries):return {k: dict(status='OK') for k in queries}
    at = (datetime.now(timezone.utc)-timedelta(seconds=3)).isoformat()
    result = confirmed_reads(Transport(), [('book', '123')], SCOPE, at, POLICY, session_factory=Session)
    assert len(sessions) == 2 and result['unconfirmed_tokens'] == ['123']
    assert len([r for r in result['attempts'] if 'proof' in r]) == 2


def test_shutdown_failure_preserves_capture_and_prevents_second_connection():
    sessions = []
    class Session:
        def __init__(self, scope, p):sessions.append(self)
        def start(self):return False
        def stop(self):raise ValueError('still_alive')
        def export(self):return dict(error='still_alive', records=['partial evidence'])
    class Transport:
        def batch(self, queries):raise AssertionError('No ready connection')
    at = (datetime.now(timezone.utc)-timedelta(seconds=3)).isoformat()
    result = confirmed_reads(Transport(), [('book', '123')], SCOPE, at, POLICY, session_factory=Session)
    assert len(sessions) == 1 and result['fatal_error'].startswith('stream_shutdown_failed')
    assert result['sessions'][0]['records'] == ['partial evidence']
    assert result['unconfirmed_tokens'] == ['123']


def test_resync_does_not_replace_already_confirmed_token_or_metadata():
    scopes, batches = [], []
    scope = dict(SCOPE, **{'456': '0x'+'b'*64})
    class Session:
        def __init__(self, selected, p):self.index=len(scopes);scopes.append(selected)
        def start(self):return True
        def confirm(self, response, decision):
            ok = response['asset']=='123' or self.index==1
            return dict(status='CONFIRMED_PUBLIC_BOOK' if ok else 'UNCONFIRMED')
        def stop(self):pass
        def export(self):return dict(index=self.index)
    class Transport:
        def batch(self, queries):
            batches.append(queries)
            return {key: dict(status='OK', asset=key[1], attempt=len(batches)) for key in queries}
    queries=[('info', SCOPE['123']),('book','123'),('book','456')]
    at = (datetime.now(timezone.utc)-timedelta(seconds=3)).isoformat()
    result = confirmed_reads(Transport(), queries, scope, at, POLICY, session_factory=Session)
    assert scopes == [scope, {'456': scope['456']}]
    assert batches[1] == [('book', '456')]
    assert result['selected_session_by_token'] == {'123': 0, '456': 1}
    assert result['responses']['book','123']['attempt'] == 1
    assert result['responses']['book','456']['attempt'] == 2
    assert len([a for a in result['attempts'] if 'responses' in a]) == 2


def test_session_worker_seeds_pings_and_stops_with_bounded_connection_options():
    import queue
    from core.bounded_public_book_stream_v1 import BookSession, ENDPOINT
    rows, response = fixture()
    messages = queue.Queue()
    messages.put(json.dumps(dict(response['body'], event_type='book')))
    messages.put('PONG')
    sent, options = [], {}
    class Socket:
        def __enter__(self):return self
        def __exit__(self, *args):pass
        def send(self, message):sent.append(message)
        def recv(self, timeout):
            try:return messages.get(timeout=timeout)
            except queue.Empty:raise TimeoutError()
    def connect(endpoint, **kwargs):
        assert endpoint == ENDPOINT
        options.update(kwargs)
        return Socket()
    session = BookSession(SCOPE, POLICY, connect=connect)
    assert session.start()
    session.stop()
    evidence = session.export()
    assert evidence['thread_finished'] and evidence['error'] is None
    assert sent[1] == 'PING'
    assert options['max_size'] == 262144 and options['max_queue'] == 4
    assert options['compression'] is None and options['proxy'] is None
    assert options['open_timeout'] == 5 and options['close_timeout'] == 1
    assert evidence['payload_frames'] == 2
