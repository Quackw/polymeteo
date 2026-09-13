"""Receipt-time proof for a new, isolated paper execution experiment.

This module validates public data only. It neither grants live permission nor
changes the frozen older paper policy. All comparison evidence comes from the
recorded prefix at the book receipt, including a PONG for this connection.
"""
from datetime import datetime
import hashlib
import json
import math
import re

from core.book_stream_agreement_v1 import BookStream, full_book


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(value, reason):
    if not value:
        raise ValueError(reason)


def milliseconds(value):
    clock = datetime.fromisoformat(value)
    require(clock.tzinfo is not None, 'clock_timezone_required')
    return clock.timestamp() * 1000


def policy_check(p):
    require(p['schema_version'] == 'stream_book_confirmation_policy_v1', 'confirmation_policy_schema')
    require(p['shadow_only'] is True and p['actual_orders_allowed'] is False, 'confirmation_must_be_shadow')
    fixed = dict(max_scope_tokens=16, max_session_seconds=30, max_message_bytes=262144,
        max_payload_bytes=2000000, max_frames=2000, max_journal_rows=2200,
        max_local_clock_drift_seconds=1, max_http_round_trip_seconds=2,
        max_pong_age_seconds=10, minimum_decision_latency_seconds=2,
        maximum_attempt_delay_seconds=90, max_source_clock_age_seconds=86400,
        max_source_clock_future_seconds=2, max_connections_per_batch=2,
        open_timeout_seconds=5, close_timeout_seconds=1, ping_interval_seconds=5, max_queue=4)
    require(all(type(p.get(k)) is int and p[k] == v for k, v in fixed.items()), 'confirmation_policy_requires_new_version')


def scope_check(scope, policy):
    require(isinstance(scope, dict) and 0 < len(scope) <= policy['max_scope_tokens'], 'confirmation_scope_budget')
    for asset, condition in scope.items():
        require(isinstance(asset, str) and isinstance(condition, str) and
            re.fullmatch(r'[0-9]{1,100}', asset) and re.fullmatch(r'0x[0-9a-f]{64}', condition),
            'confirmation_scope_identity')


def confirm_book(scope, records, response, decision_at_utc, policy):
    """Reconstruct proof; never accept a caller-supplied agreement boolean.

response is the original PublicReads result, including exact raw body bytes.
The journal must contain its SHA, token, HTTP status and exact receipt clock.
Later reconnects belong in separate journals and can only prove a later attempt.
"""
    result = dict(status='UNCONFIRMED', actual_orders_allowed=False, actual_fill=False)
    try:
        p = policy
        policy_check(p)
        scope_check(scope, p)
        require(isinstance(records, list) and 0 < len(records) <= p['max_journal_rows'], 'confirmation_journal_budget')
        require(response['status'] == 'OK' and response['receipt']['http_status'] == 200, 'confirmation_http_failure')
        raw, receipt, body = response['raw'], response['receipt'], response['body']
        require(isinstance(raw, bytes) and len(raw) <= p['max_message_bytes'], 'confirmation_rest_size')
        require(sha(raw) == receipt['sha256'] and json.loads(raw) == body, 'confirmation_rest_body_binding')
        asset = body['asset_id']
        require(asset in scope and scope[asset] == body['market'], 'confirmation_rest_scope')
        require(receipt['url'] == 'https://clob.polymarket.com/book?token_id=' + asset, 'confirmation_endpoint')
        received, requested, decision = (milliseconds(receipt['received_at_utc']),
            milliseconds(receipt['request_started_at_utc']), milliseconds(decision_at_utc))
        require(decision + 1000*p['minimum_decision_latency_seconds'] <= requested <= received <=
            decision + 1000*p['maximum_attempt_delay_seconds'], 'confirmation_post_decision_clock')
        require(received - requested <= 1000*p['max_http_round_trip_seconds'], 'confirmation_http_slow')
        targets = [r for r in records if r['kind'] == 'http' and r.get('role') == 'book' and
            r.get('sha256') == receipt['sha256'] and r.get('received_at_utc') == receipt['received_at_utc'] and
            r.get('token_id') == asset]
        require(len(targets) == 1, 'confirmation_receipt_not_uniquely_recorded')
        target = targets[0]
        require(target['http_status'] == 200 and not target.get('error') and
            target.get('condition_id') == scope[asset] and
            target['request_started_at_utc'] == receipt['request_started_at_utc'] and
            target['url'] == receipt['url'], 'confirmation_receipt_record_mismatch')
        prefix = records[:target['sequence'] + 1]
        require(prefix and prefix[-1] == target, 'confirmation_receipt_position')
        require(prefix[0]['kind'] in ('session_started', 'experiment_started'), 'confirmation_start_missing')
        began = milliseconds(prefix[0]['at_utc'])
        require(0 <= received - began <= p['max_session_seconds'] * 1000, 'confirmation_session_age')
        stream = BookStream(scope)
        opened = subscribed = None
        last_ping = last_pong = None
        frames = payload_bytes = 0
        last_elapsed = -1
        for index, row in enumerate(prefix):
            require(row['sequence'] == index, 'confirmation_journal_gap')
            at = milliseconds(row['at_utc'])
            elapsed = row['elapsed_ms']
            require(type(elapsed) in (int, float) and math.isfinite(elapsed) and
                elapsed >= last_elapsed, 'confirmation_monotonic_clock')
            require(abs((at - began) - (elapsed - prefix[0]['elapsed_ms'])) <=
                1000*p['max_local_clock_drift_seconds'], 'confirmation_wall_clock_jump')
            last_elapsed = elapsed
            # A callback may be recorded after HTTP finished but before its journal append.
            # Such information isn't available at the book receipt and cannot prove it.
            if at > received:
                continue
            kind = row['kind']
            if kind == 'websocket_open':
                require(opened is None, 'confirmation_multiple_connections')
                require(row.get('endpoint') == 'wss://ws-subscriptions-clob.polymarket.com/ws/market',
                    'confirmation_websocket_endpoint')
                opened = at
            elif kind == 'websocket_sent':
                require(opened is not None, 'confirmation_send_before_open')
                if row['payload'] == 'PING':
                    last_ping = at
                else:
                    request = json.loads(row['payload'])
                    require(subscribed is None and request.get('type') == 'market' and
                        len(request.get('assets_ids', [])) == len(scope) and
                        set(request['assets_ids']) == set(scope), 'confirmation_subscription_mismatch')
                    subscribed = at
            elif kind == 'websocket_received':
                require(subscribed is not None, 'confirmation_frame_before_subscription')
                payload = row['payload'].encode()
                require(len(payload) == row['payload_bytes'] and sha(payload) == row['sha256'], 'confirmation_frame_binding')
                frames += 1
                payload_bytes += len(payload)
                require(len(payload) <= p['max_message_bytes'] and frames <= p['max_frames'] and
                    payload_bytes <= p['max_payload_bytes'], 'confirmation_payload_budget')
                if row['payload'] == 'PONG':
                    require(last_ping is not None and last_ping <= at, 'confirmation_unsolicited_pong')
                    last_pong = at
                else:
                    stream.apply_frame(json.loads(payload), sequence=index, received_ms=at)
            elif kind in ('websocket_close', 'session_error', 'experiment_error', 'sample_error'):
                raise ValueError('confirmation_connection_or_capture_failed')
        require(opened is not None and subscribed is not None, 'confirmation_connection_missing')
        require(last_pong is not None and 0 <= received-last_pong <= p['max_pong_age_seconds']*1000,
            'confirmation_missing_or_stale_pong')
        require(not stream.regressions, 'confirmation_source_clock_regression')
        book = full_book(body, scope, sequence=target['sequence'], received_ms=received, origin='rest')
        agreement = stream.compare(book)
        require(agreement['category'] == 'LATEST_PRIOR_STREAM_STATE_MATCH',
            'confirmation_' + agreement['category'].lower())
        require(not agreement['book']['crossed'], 'confirmation_crossed_book')
        require(-p['max_source_clock_future_seconds'] <= agreement['internal_age_seconds'] <=
            p['max_source_clock_age_seconds'], 'confirmation_source_clock_outside_scope')
        result.update(status='CONFIRMED_PUBLIC_BOOK', token_id=asset, condition_id=scope[asset],
            receipt_at_utc=receipt['received_at_utc'], decision_at_utc=decision_at_utc,
            rest_body_sha256=receipt['sha256'], policy_sha256=sha(encoded(p)),
            journal_prefix_sha256=sha(encoded(prefix)), scope_sha256=sha(encoded(scope)),
            agreement=agreement, prior_pong_age_seconds=(received-last_pong)/1000,
            http_round_trip_seconds=(received-requested)/1000, source_frames=frames,
            interpretation='Public depth agreement at receipt; not a guarantee of exchange fill')
    except (ValueError, KeyError, TypeError, OverflowError, AttributeError) as exc:
        result['reason'] = str(exc)
    return result
