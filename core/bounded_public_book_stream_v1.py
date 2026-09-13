"""Bounded public-only WebSocket capture for isolated paper experiments.

Dependency is a pinned pure Python wheel; no system package installation or
account credentials. A fresh connection is required for each resync attempt.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import threading
import time

from core.stream_book_confirmation_v1 import confirm_book, policy_check, require, scope_check


WHEEL = 'vendor/stream_confirmed_paper_v1/websockets-17.1-py3-none-any.whl'
WHEEL_SHA256 = 'f221081107b8c48184d99f7019604486376e7ef826037e70aad6b02540732c23'
ENDPOINT = 'wss://ws-subscriptions-clob.polymarket.com/ws/market'


def connector(root):
    wheel = root / WHEEL
    require(wheel.stat().st_size <= 300000, 'stream_dependency_size')
    require(hashlib.sha256(wheel.read_bytes()).hexdigest() == WHEEL_SHA256, 'stream_dependency_identity')
    previous = sys.modules.get('websockets')
    if previous:
        require(str(previous.__file__).startswith(str(wheel) + '/'), 'stream_dependency_already_loaded_elsewhere')
    if str(wheel) not in sys.path:
        sys.path.insert(0, str(wheel))
    from websockets.sync.client import connect
    import websockets
    require(websockets.__version__ == '17.1' and
        str(websockets.__file__).startswith(str(wheel) + '/'), 'stream_dependency_loaded_identity')
    return connect


class BookSession:
    def __init__(self, scope, policy, *, root=None, connect=None):
        policy_check(policy)
        scope_check(scope, policy)
        self.scope, self.policy = dict(scope), dict(policy)
        self.connect = connect or connector((root or Path(__file__).resolve().parents[1]).resolve())
        self.started = time.monotonic()
        self.records = []
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.ready = threading.Event()
        self.finished = threading.Event()
        self.socket = None
        self.frames = self.bytes = 0
        self.error = None
        self.add(kind='session_started', dependency_sha256=WHEEL_SHA256)
        self.thread = threading.Thread(target=self._receive, name='public-book-stream', daemon=True)

    def add(self, **values):
        with self.lock:
            require(len(self.records) < self.policy['max_journal_rows'], 'stream_journal_budget')
            record = dict(sequence=len(self.records), at_utc=datetime.now(timezone.utc).isoformat(),
                elapsed_ms=(time.monotonic()-self.started)*1000, **values)
            self.records.append(record)
            return record

    def _send(self, payload):
        self.socket.send(payload)
        self.add(kind='websocket_sent', payload=payload)

    def _receive(self):
        p = self.policy
        seen, pong = set(), False
        try:
            with self.connect(ENDPOINT, open_timeout=p['open_timeout_seconds'],
                close_timeout=p['close_timeout_seconds'], max_size=p['max_message_bytes'],
                max_queue=p['max_queue'], compression=None, ping_interval=None,
                proxy=None, user_agent_header='POLYMETEO-public-book-confirmation/1') as socket:
                self.socket = socket
                self.add(kind='websocket_open', endpoint=ENDPOINT)
                self._send(json.dumps(dict(assets_ids=list(self.scope), type='market'), separators=(',', ':')))
                self._send('PING')
                last_ping = time.monotonic()
                while not self.stop_event.is_set():
                    if time.monotonic()-self.started >= p['max_session_seconds']:
                        raise ValueError('stream_session_wall_budget')
                    if time.monotonic()-last_ping >= p['ping_interval_seconds']:
                        self._send('PING')
                        last_ping = time.monotonic()
                    try:
                        message = socket.recv(timeout=.25)
                    except TimeoutError:
                        continue
                    require(isinstance(message, str), 'stream_binary_message')
                    raw = message.encode()
                    self.frames += 1
                    self.bytes += len(raw)
                    require(len(raw) <= p['max_message_bytes'] and self.frames <= p['max_frames'] and
                        self.bytes <= p['max_payload_bytes'], 'stream_payload_budget')
                    self.add(kind='websocket_received', payload=message, payload_bytes=len(raw),
                        sha256=hashlib.sha256(raw).hexdigest())
                    if message == 'PONG':
                        pong = True
                    else:
                        value = json.loads(message)
                        for event in value if isinstance(value, list) else [value]:
                            if event.get('event_type') == 'book':
                                seen.add(event.get('asset_id'))
                    if pong and set(self.scope) <= seen:
                        self.ready.set()
        except Exception as exc:
            self.error = type(exc).__name__ + ':' + str(exc)
            try:
                self.add(kind='session_error', error=self.error)
            except ValueError:
                pass
        finally:
            try:
                self.add(kind='websocket_close', requested=self.stop_event.is_set())
            except ValueError:
                pass
            self.finished.set()

    def start(self):
        self.thread.start()
        # Event.wait releases the thread; no busy waiting for frames.
        deadline = time.monotonic() + self.policy['open_timeout_seconds'] + 2
        while time.monotonic() < deadline:
            if self.ready.wait(.1):
                return True
            if self.finished.is_set():
                return False
        return False

    def confirm(self, response, decision_at_utc):
        if response.get('status') != 'OK':
            return dict(status='UNCONFIRMED', reason='stream_rest_fetch_failed', actual_orders_allowed=False)
        receipt, body = response['receipt'], response['body']
        with self.lock:
            self.add(kind='http', role='book', token_id=body['asset_id'], condition_id=body['market'],
                url=receipt['url'], sha256=receipt['sha256'], http_status=receipt['http_status'], error=None,
                request_started_at_utc=receipt['request_started_at_utc'], received_at_utc=receipt['received_at_utc'])
            records = list(self.records)
        return confirm_book(self.scope, records, response, decision_at_utc, self.policy)

    def stop(self):
        self.stop_event.set()
        self.thread.join(timeout=self.policy['close_timeout_seconds'] + 1)
        require(not self.thread.is_alive(), 'stream_thread_did_not_stop')

    def export(self):
        with self.lock:
            return dict(schema_version='public_book_stream_session_v1', scope=self.scope,
                policy=self.policy, dependency_sha256=WHEEL_SHA256, records=list(self.records),
                payload_frames=self.frames, payload_bytes=self.bytes,
                error=self.error, thread_finished=self.finished.is_set())


def confirmed_reads(transport, queries, scope, decision_at_utc, policy, *, session_factory=BookSession):
    """At most two connections; only failed books are retried after a new seed.

The original attempt remains in attempts, even when a later resync succeeds.
Info responses are never silently replaced by a book-only resync.
"""
    policy_check(policy)
    scope_check(scope, policy)
    decision = datetime.fromisoformat(decision_at_utc).timestamp()
    remaining = set(scope)
    responses, proofs, sessions, attempts = {}, {}, [], []
    selected_sessions = {}
    fatal_error = None
    for number in range(policy['max_connections_per_batch']):
        if not remaining:
            break
        if time.time()-decision > policy['maximum_attempt_delay_seconds']:
            attempts.append(dict(connection=number, status='ATTEMPT_EXPIRED'))
            break
        selected = {asset: scope[asset] for asset in sorted(remaining)}
        session = session_factory(selected, policy)
        try:
            ready = session.start()
            if not ready:
                attempts.append(dict(connection=number, status='NO_INITIAL_BOOK_AND_PONG'))
                raise ValueError('stream_initial_book_or_pong_unavailable')
            delay = decision + policy['minimum_decision_latency_seconds'] - time.time()
            if delay > 0:
                time.sleep(delay)
            requested = [key for key in queries if key[0] != 'book' and key not in responses]
            requested += [('book', asset) for asset in sorted(remaining)]
            current = transport.batch(requested)
            attempts.append(dict(connection=number, status='PUBLIC_READ_BATCH', responses=current))
            for key, response in current.items():
                responses[key] = response
            for asset in sorted(remaining):
                response = current.get(('book', asset), dict(status='ERROR'))
                try:
                    proof = session.confirm(response, decision_at_utc)
                except (ValueError, KeyError, TypeError, OverflowError) as exc:
                    proof = dict(status='UNCONFIRMED', reason='stream_confirmation_failed:' + str(exc),
                        actual_orders_allowed=False)
                proofs[asset] = proof
                selected_sessions[asset] = number
                attempts.append(dict(connection=number, token_id=asset, proof=proof))
            remaining = {asset for asset in remaining if proofs[asset]['status'] != 'CONFIRMED_PUBLIC_BOOK'}
        except Exception as exc:
            attempts.append(dict(connection=number, status='CAPTURE_ERROR', error=type(exc).__name__ + ':' + str(exc)))
        finally:
            try:
                session.stop()
            except Exception as exc:
                fatal_error = 'stream_shutdown_failed:' + type(exc).__name__ + ':' + str(exc)
            sessions.append(session.export())
        if fatal_error:
            # Preserve the evidence but never start a second socket beside a stuck one.
            remaining = set(scope)
            break
    return dict(responses=responses, proofs=proofs, sessions=sessions, attempts=attempts,
                selected_session_by_token=selected_sessions, fatal_error=fatal_error,
                unconfirmed_tokens=sorted(remaining), actual_orders_sent=False)
