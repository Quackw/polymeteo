"""Isolated paper fills, replayed from receipt-bound public stream evidence.

The old selection and execution recipe is fixed. Its source timestamp test is
replaced only inside this version and only after full stream confirmation.
Prices, sizes, clocks, fees and the frozen intent are never rewritten.
"""
from copy import deepcopy
import json

from core.free_metar_paper_v1 import policy_check as base_policy_check
from core.free_paper_strategies_v2 import fill_leg as base_fill_leg
from core.stream_book_confirmation_v1 import confirm_book, encoded, sha, require, policy_check as confirmation_policy_check

BASE_POLICY_SHA256 = '21c18c04469b2439a0183846ee818b1d9e681d91e3840b609386265f0281df29'


def policy_check(policy):
    require(policy['schema_version'] == 'stream_confirmed_paper_policy_v1', 'stream_paper_policy_schema')
    require(policy['shadow_only'] is True and policy['actual_orders_allowed'] is False and
        policy['paid_api_allowed'] is False, 'stream_paper_permissions')
    base_policy_check(policy['paper_policy'])
    require(sha(encoded(policy['paper_policy'])) == BASE_POLICY_SHA256, 'stream_paper_base_recipe_changed')
    confirmation_policy_check(policy['confirmation_policy'])


def verify_response(response, url):
    require(response['status'] == 'OK', 'stream_paper_public_read_failed')
    receipt, raw = response['receipt'], response['raw']
    require(receipt['http_status'] == 200 and receipt['url'] == url, 'stream_paper_response_endpoint')
    require(isinstance(raw, bytes) and sha(raw) == receipt['sha256'] and
        json.loads(raw) == response['body'], 'stream_paper_response_binding')


def fill_leg(intent, leg, info_response, book_response, session, policy):
    result = dict(token_id=leg['token_id'], condition_id=leg['condition_id'],
        requested_shares=leg['requested_shares'], status='UNFILLED', shares=0., cost_usd=0.,
        fee_upper_usd=0., fee_share_deduction=0., actual_fill=False,
        execution_version='stream_confirmed_paper_v1', actual_orders_allowed=False)
    try:
        policy_check(policy)
        require(session['schema_version'] == 'public_book_stream_session_v1', 'stream_paper_session_schema')
        require(session['policy'] == policy['confirmation_policy'], 'stream_paper_session_policy')
        verify_response(info_response, 'https://clob.polymarket.com/clob-markets/' + leg['condition_id'])
        verify_response(book_response, 'https://clob.polymarket.com/book?token_id=' + leg['token_id'])
        proof = confirm_book(session['scope'], session['records'], book_response,
            intent['decision_at_utc'], policy['confirmation_policy'])
        result['book_confirmation'] = proof
        require(proof['status'] == 'CONFIRMED_PUBLIC_BOOK', proof.get('reason', 'stream_paper_unconfirmed'))
        execution = deepcopy(policy['paper_policy']['execution'])
        execution['max_book_generation_age_seconds'] = policy['confirmation_policy']['max_source_clock_age_seconds']
        result.update(base_fill_leg(intent, leg, info_response['body'], book_response['body'],
            [info_response['receipt'], book_response['receipt']], execution))
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        result['reason'] = str(exc)
    return result


def packed_responses(responses):
    rows = []
    for (kind, identifier), response in sorted(responses.items()):
        value = {k: v for k, v in response.items() if k not in ('raw', 'body')}
        if 'raw' in response:
            value['body_utf8'] = response['raw'].decode('utf-8')
        rows.append(dict(kind=kind, identifier=identifier, response=value))
    return rows


def unpacked_responses(rows):
    result = {}
    for row in rows:
        key = (row['kind'], row['identifier'])
        require(key not in result, 'stream_capture_duplicate_response')
        value = dict(row['response'])
        if 'body_utf8' in value:
            value['raw'] = value.pop('body_utf8').encode('utf-8')
            if value.get('status') == 'OK':
                value['body'] = json.loads(value['raw'])
        result[key] = value
    return result


def pack_capture(capture):
    """One canonical input stores all attempts, including superseded raw REST."""
    value = {k: v for k, v in capture.items() if k not in ('responses', 'attempts')}
    value.update(schema_version='stream_confirmed_paper_capture_v1',
        responses=packed_responses(capture['responses']),
        attempts=[dict(a, responses=packed_responses(a['responses'])) if 'responses' in a else a
            for a in capture['attempts']])
    return value


def replay_fill(intent, leg, capture, policy):
    """Selection/proof hints are not authorization; reconstruct the full proof."""
    empty = dict(token_id=leg['token_id'], condition_id=leg['condition_id'], requested_shares=leg['requested_shares'],
        status='UNFILLED', shares=0., cost_usd=0., fee_upper_usd=0., fee_share_deduction=0.,
        actual_fill=False, actual_orders_allowed=False, execution_version='stream_confirmed_paper_v1')
    try:
        policy_check(policy)
        require(capture['schema_version'] == 'stream_confirmed_paper_capture_v1', 'stream_capture_schema')
        require(not capture.get('fatal_error'), 'stream_capture_fatal_error')
        require(0 < len(capture['sessions']) <= policy['confirmation_policy']['max_connections_per_batch'], 'stream_capture_session_budget')
        responses = unpacked_responses(capture['responses'])
        index = capture['selected_session_by_token'][leg['token_id']]
        require(type(index) is int and 0 <= index < len(capture['sessions']), 'stream_capture_session_index')
        return fill_leg(intent, leg, responses['info', leg['condition_id']], responses['book', leg['token_id']],
            capture['sessions'][index], policy)
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        return dict(empty, reason=str(exc))
