"""Validate final-Tmax receipts independently of boundary-crossing forecasts.

A receipt is evidence supplied by a producer, not a calibration generated here.
The producer adapter must attest and retain its underlying artifact separately.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import math
from typing import Mapping


FINAL_TARGET = 'FINAL_DAILY_MAXIMUM_EXACT_INTERVAL'
CROSSING_TARGET = 'REACH_NEXT_BOUNDARY'


def time(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return parsed.astimezone(timezone.utc) if parsed.tzinfo else None
    except ValueError:
        return None


def numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def digest(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def interval(value):
    if not isinstance(value, Mapping) or set(value) != {'low', 'high'}:
        return False
    low, high = value['low'], value['high']
    return (low is None or numeric(low)) and (high is None or numeric(high)) and (
        low is None or high is None or low < high)


def evaluate_probability(receipt, candidate, *, decision_at_utc, maximum_age_seconds=300):
    """Return a usable final probability only after causal, identity and mass checks.

    No fallback to crossing_probability, proxy mean, or a different token exists.
    Candidate identity and book capture come from the proposed frozen entry.
    """
    if not numeric(maximum_age_seconds) or maximum_age_seconds < 0:
        raise ValueError('invalid probability freshness limit')
    reasons = []
    if not isinstance(receipt, Mapping) or not isinstance(candidate, Mapping):
        return {'status': 'OBSERVATION_ONLY', 'reasons': ['RECEIPT_OR_CANDIDATE_MISSING'], 'final_probability': None}
    if receipt.get('prediction_target') != FINAL_TARGET:
        reasons.append('FINAL_MAXIMUM_TARGET_UNPROVEN')
    for key in ('station', 'local_date', 'capture_generation_id', 'run_signature'):
        if not isinstance(candidate.get(key), str) or not candidate[key] or receipt.get(key) != candidate[key]:
            reasons.append('IDENTITY_MISMATCH_' + key.upper())
    try:
        date.fromisoformat(str(candidate.get('local_date')))
    except ValueError:
        reasons.append('MARKET_DATE_INVALID')
    if receipt.get('settlement_identity_status') != 'PROVEN':
        reasons.append('SETTLEMENT_IDENTITY_UNPROVEN')
    if not digest(receipt.get('source_sha256')):
        reasons.append('SOURCE_ARTIFACT_HASH_MISSING')
    calibration = receipt.get('calibration') or {}
    if not isinstance(calibration, Mapping):
        calibration = {}
    if (calibration.get('status') != 'PROVEN' or calibration.get('prediction_target') != FINAL_TARGET
            or calibration.get('run_signature') != candidate.get('run_signature')
            or not digest(calibration.get('source_sha256'))):
        reasons.append('FINAL_MAXIMUM_CALIBRATION_UNPROVEN')
    decision = time(decision_at_utc)
    available = time(receipt.get('available_at_utc'))
    computed = time(receipt.get('computed_at_utc'))
    cutoff = time(calibration.get('training_cutoff_utc'))
    book = time(candidate.get('quote_captured_at_utc'))
    if not (decision and available and computed and cutoff and book
            and cutoff <= computed <= available <= book <= decision):
        reasons.append('PROBABILITY_OR_BOOK_NONCAUSAL')
    elif max((decision - computed).total_seconds(), (decision - available).total_seconds(),
             (decision - book).total_seconds()) > maximum_age_seconds:
        reasons.append('PROBABILITY_OR_BOOK_STALE')
    rows = receipt.get('rows')
    rows_valid = isinstance(rows, list) and len(rows) >= 2
    if rows_valid:
        rows_valid = all(isinstance(r, Mapping) and isinstance(r.get('token_id'), str)
                         and r['token_id'] and interval(r.get('interval_c'))
                         and numeric(r.get('probability')) and 0 <= r['probability'] <= 1 for r in rows)
    if rows_valid:
        rows_valid = len({r['token_id'] for r in rows}) == len(rows)
    selected = None
    if rows_valid:
        ordered = sorted(rows, key=lambda r: float('-inf') if r['interval_c']['low'] is None else r['interval_c']['low'])
        topology = (ordered[0]['interval_c']['low'] is None and ordered[-1]['interval_c']['high'] is None
                    and all(left['interval_c']['high'] is not None
                            and right['interval_c']['low'] is not None
                            and left['interval_c']['high'] == right['interval_c']['low']
                            for left, right in zip(ordered, ordered[1:])))
        if not topology or abs(sum(r['probability'] for r in rows) - 1) > 1e-6:
            reasons.append('FINAL_DISTRIBUTION_INCOMPLETE')
        matches = [r for r in rows if r['token_id'] == candidate.get('token_id')]
        if len(matches) == 1 and interval(candidate.get('interval_c')) and matches[0]['interval_c'] == candidate['interval_c']:
            selected = matches[0]
        else:
            reasons.append('EXACT_TOKEN_INTERVAL_MISMATCH')
    else:
        reasons.append('FINAL_DISTRIBUTION_INVALID')
    return {'status': 'PROVEN_RECEIPT' if not reasons else 'OBSERVATION_ONLY',
            'prediction_target': FINAL_TARGET, 'reasons': sorted(set(reasons)),
            'final_probability': selected['probability'] if selected is not None and not reasons else None,
            'crossing_probability_used_for_entry': False,
            'source_sha256': receipt.get('source_sha256')}
