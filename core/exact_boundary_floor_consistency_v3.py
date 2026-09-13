"""Necessary floor consistency checks; never grants probability or trading authority.

An old intraday high may remain valid all day. Check its local date and
causality, not its age. Observation freshness and event resolution-source
binding require separate evidence before any future entry implementation.
"""
from datetime import datetime
from math import isfinite
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _time(value):
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return result if result.tzinfo is not None else None
    except (AttributeError, TypeError, ValueError):
        return None


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def assess_floor(event, decision_at_utc):
    """Compare the actual conditioning value with the evidence v2 approved.

    CONSISTENT means only these necessary checks passed, not that WU is the
    event's primary resolution source or that the resulting probability works.
    """
    reasons = []
    weather = event.get('weather') or {}
    proof = weather.get('wu_intraday_settlement_station_observation') or {}
    floor = (event.get('probability_surface') or {}).get('conditioning_floor_c')
    decision = _time(decision_at_utc)
    try:
        zone = ZoneInfo(proof.get('timezone'))
    except (TypeError, ValueError, ZoneInfoNotFoundError):
        zone = None
        reasons.append('TIMEZONE_MISSING_OR_INVALID')
    station, day = event.get('icao'), event.get('local_date')
    if not station or any(value != station for value in (
        weather.get('market_station'), weather.get('settlement_station'), proof.get('station')
    )) or not day or proof.get('local_date') != day:
        reasons.append('STATION_OR_MARKET_DAY_MISMATCH')
    if not decision:
        reasons.append('DECISION_TIME_INVALID')
    if proof.get('status') != 'PROVEN':
        reasons.append('INTRADAY_EVIDENCE_UNPROVEN')
    timestamps = {
        'OPERATIONAL_SOURCE': weather.get('source_observed_at_utc'),
        'INTRADAY_MAX': proof.get('station_day_max_observed_at_utc'),
        'INTRADAY_LATEST': proof.get('latest_observation_at_utc'),
    }
    local_dates = {}
    for label, value in timestamps.items():
        observed = _time(value)
        if observed is None:
            reasons.append(label + '_TIME_MISSING_OR_INVALID')
            continue
        if decision and observed > decision:
            reasons.append(label + '_AFTER_DECISION')
        if zone:
            local_dates[label] = observed.astimezone(zone).date().isoformat()
            if local_dates[label] != day:
                reasons.append(label + '_WRONG_LOCAL_DAY')
    native = proof.get('station_day_max_native')
    unit = proof.get('native_unit')
    proof_c = (native if unit == 'C' else (native - 32) * 5 / 9) if _number(native) and unit in ('C', 'F') else None
    if not _number(floor):
        reasons.append('CONDITIONING_FLOOR_INVALID')
    else:
        for label, value in (
            ('OPERATIONAL', weather.get('running_daily_max_c')),
            ('APPROVED_INTRADAY', proof_c),
        ):
            if not _number(value) or abs(value - floor) > 1e-6:
                reasons.append('FLOOR_DIFFERS_FROM_' + label)
    return {
        'status': 'INCONSISTENT' if reasons else 'CONSISTENT',
        'reasons': reasons, 'conditioning_floor_c': floor,
        'approved_intraday_max_c': proof_c, 'observation_local_dates': local_dates,
        'entry_authorized': False, 'probability_quality_proven': False,
        'scope': 'Necessary day, causality and value checks only; primary source binding and calibration remain required.',
    }


def assess_entry_basis(event, book_row, decision_at_utc):
    """Bind the v2 WU evidence family to the actual market contract.

    NOAA-primary contracts cannot use a WU proof through this path. A fallback
    would need its own causal activation evidence, which v2 does not retain.
    Archived byte/hash verification belongs to the caller, as in the audit.
    """
    result = assess_floor(event, decision_at_utc)
    reasons = list(result['reasons'])
    contract = book_row.get('event_source_contract') or {}
    station, day, slug = event.get('icao'), event.get('local_date'), event.get('event_slug')
    if not slug or any((obj.get('icao'), obj.get('local_date'), obj.get('event_slug')) != (station, day, slug)
                       for obj in (book_row, contract)):
        reasons.append('MARKET_SOURCE_CONTRACT_IDENTITY_MISMATCH')
    decision, fetched = _time(decision_at_utc), _time(contract.get('contract_fetched_at_utc'))
    if not decision or not fetched or fetched > decision:
        reasons.append('MARKET_SOURCE_CONTRACT_NONCAUSAL_OR_MISSING')
    family = contract.get('polymarket_resolution_family')
    proof = (event.get('weather') or {}).get('wu_intraday_settlement_station_observation') or {}
    if proof.get('schema_version') != 'wu_intraday_settlement_station_capture_v1':
        reasons.append('OBSERVATION_SOURCE_FAMILY_UNPROVEN')
    if family != 'WU':
        reasons.append('PRIMARY_SOURCE_NOT_WU_FALLBACK_UNPROVEN')
    if (contract.get('polymarket_station_hint') != station
            or contract.get('configured_timezone') != proof.get('timezone')):
        reasons.append('PRIMARY_STATION_OR_TIMEZONE_MISMATCH')
    if contract.get('market_unit') != proof.get('native_unit'):
        reasons.append('PRIMARY_NATIVE_UNIT_MISMATCH')
    result.update(status='INCONSISTENT' if reasons else 'CONSISTENT',
                  reasons=sorted(set(reasons)), primary_source_family=family,
                  scope='Necessary floor and declared primary-family checks only. Raw-source proof and independently calibrated final probabilities remain required.')
    return result
