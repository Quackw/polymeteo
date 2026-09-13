from copy import deepcopy
from decimal import Decimal

import pytest

from core.book_stream_agreement_v1 import BookStream, full_book


BASE = 1788843600000
SCOPE = {'123': '0x' + 'a' * 64}


def payload(**changes):
    result = dict(asset_id='123', market=SCOPE['123'], timestamp=str(BASE), hash='a' * 40,
        bids=[{'price': '0.04', 'size': '150'}, {'price': '0.4', 'size': '10'}],
        asks=[{'price': '0.6', 'size': '20'}], tick_size='0.01', event_type='book')
    result.update(changes)
    return result


def seed():
    stream = BookStream(SCOPE)
    stream.apply_frame(payload(), sequence=1, received_ms=BASE + 150000)
    return stream


def rest(p=None, sequence=3, received_ms=BASE + 151000):
    return full_book(p or payload(), SCOPE, sequence=sequence, received_ms=received_ms, origin='rest')


def delta(*, size='155', ts=BASE + 150500, asset='123', **changes):
    d = dict(asset_id=asset, price='0.04', side='BUY', size=size, hash='b' * 40)
    d.update(changes)
    return dict(event_type='price_change', market=SCOPE['123'], timestamp=str(ts), price_changes=[d])


def test_old_snapshot_can_match_newly_received_full_depth_without_execution_permission():
    result = seed().compare(rest())
    assert result['category'] == 'LATEST_PRIOR_STREAM_STATE_MATCH'
    assert result['internal_age_seconds'] == 151
    assert result['execution_permission'] is False


def test_same_hash_and_timestamp_with_different_volume_is_not_agreement():
    stream = seed()
    p = payload()
    p['bids'][0]['size'] = '135'
    assert stream.compare(rest(p))['category'] == 'NO_FULL_STATE_MATCH'


def test_delta_is_absolute_size_and_zero_removes_level():
    stream = seed()
    stream.apply_frame(delta(), sequence=2, received_ms=BASE + 150500)
    assert dict(stream.current['123'].bids)[Decimal('0.04')] == Decimal('155')
    stream.apply_frame(delta(size='0', ts=BASE + 150600), sequence=3, received_ms=BASE + 150600)
    assert [str(p) for p, _ in stream.current['123'].bids] == ['0.4']


def test_latest_is_required_even_when_rest_timestamp_is_recent():
    stream = seed()
    stream.apply_frame(delta(), sequence=2, received_ms=BASE + 150500)
    result = stream.compare(rest())
    assert result['category'] == 'OLDER_PRIOR_STATE_ONLY'
    assert result['matched_prior']['sequence'] == 1
    assert result['latest_prior']['sequence'] == 2


def test_post_receipt_confirmation_never_backdates_agreement():
    stream = seed()
    p = payload(timestamp=str(BASE + 150500), hash='b' * 40)
    p['bids'][0]['size'] = '155'
    stream.apply_frame(delta(), sequence=4, received_ms=BASE + 151050)
    result = stream.compare(rest(p))
    assert result['category'] == 'LATER_CONFIRMATION_ONLY'
    assert result['matched_prior'] is None


def test_rest_tick_and_identity_are_part_of_agreement():
    assert seed().compare(rest(payload(tick_size='0.001')))['category'] == 'NO_FULL_STATE_MATCH'
    with pytest.raises(ValueError, match='scope_mismatch'):
        rest(payload(market='0x' + 'b' * 64))


def test_duplicate_numeric_price_levels_are_rejected():
    p = payload()
    p['bids'].append({'price': '0.040', 'size': '1'})
    with pytest.raises(ValueError, match='duplicate_price_level'):
        rest(p)


@pytest.mark.parametrize('bad', ['NaN', 'Infinity', '-2'])
def test_invalid_size_cannot_pass(bad):
    p = payload()
    p['bids'][0]['size'] = bad
    with pytest.raises(ValueError):
        rest(p)


def test_unsubscribed_complement_does_not_change_requested_token():
    stream = seed()
    before = stream.current['123']
    stream.apply_frame(delta(asset='456'), sequence=2, received_ms=BASE + 150500)
    assert stream.current['123'] == before
    assert stream.ignored_complement_updates == 1


def test_depth_update_requires_seed_and_known_side():
    with pytest.raises(ValueError, match='delta_without_matching_seed'):
        BookStream(SCOPE).apply_frame(delta(), sequence=1, received_ms=BASE)
    with pytest.raises(ValueError, match='unknown_delta_side'):
        seed().apply_frame(delta(side='BAD'), sequence=2, received_ms=BASE + 150500)


def test_later_full_book_can_inherit_previously_observed_tick_only():
    p = payload()
    del p['tick_size']
    with pytest.raises(ValueError, match='book_without_seed_tick'):
        BookStream(SCOPE).apply_frame(p, sequence=1, received_ms=BASE)
    stream = seed()
    stream.apply_frame(p, sequence=2, received_ms=BASE + 150500)
    assert stream.compare(rest())['category'] == 'LATEST_PRIOR_STREAM_STATE_MATCH'


def test_tick_change_and_unknown_events_fail_instead_of_being_ignored():
    with pytest.raises(ValueError, match='unsupported_stream_event'):
        seed().apply_frame({'event_type': 'tick_size_change'}, sequence=2, received_ms=BASE + 150500)


def test_clock_regressions_are_visible():
    stream = seed()
    stream.apply_frame(delta(ts=BASE - 1), sequence=2, received_ms=BASE + 150500)
    assert len(stream.regressions) == 1
    with pytest.raises(ValueError, match='local_order_regression'):
        stream.apply_frame(delta(), sequence=3, received_ms=BASE + 140000)


def test_comparison_ignores_order_and_decimal_spelling():
    p = deepcopy(payload())
    p['bids'].reverse()
    p['bids'][0]['price'] = '0.40'
    p['asks'][0]['size'] = '20.00'
    assert seed().compare(rest(p))['category'] == 'LATEST_PRIOR_STREAM_STATE_MATCH'
