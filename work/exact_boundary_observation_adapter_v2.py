"""Adapt retained station observations and exact-token bid books for paper exits."""
from copy import deepcopy
import json
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from core.exact_boundary_final_probability_v2 import digest, numeric, time
from work.exact_boundary_cohort_v2 import fingerprint
from work.exact_boundary_source_archive_v2 import load_receipt, decode_json
from work.exact_boundary_raw_books_v2 import normalize_raw_books, RAW_SCHEMA


def _source(archive, sha, position):
    receipt, raw = load_receipt(archive, sha)
    payload = decode_json(raw)
    entry = position['entry']
    payload = normalize_raw_books(payload, station=entry['station'], market_date=entry['local_date'])
    if payload.get('schema_version') not in ('atomic_probability_passport_v1', RAW_SCHEMA):
        raise ValueError('unknown atomic schema')
    matches = [e for e in payload['events'] if e.get('icao') == entry['station']
               and e.get('local_date') == entry['local_date'] and e.get('event_slug') == entry.get('event_slug')]
    if len(matches) != 1 or not entry.get('event_slug'):
        raise ValueError('station-day event identity ambiguous')
    event = matches[0]
    if not payload.get('capture_generation_id') or event.get('capture_generation_id') != payload['capture_generation_id']:
        raise ValueError('atomic generation mismatch')
    return receipt, event


def _base(kind, receipt, opportunity_id, position):
    entry = position['entry']
    return dict(kind=kind, opportunity_id=opportunity_id,
                **{k: entry[k] for k in ('station', 'local_date', 'token_id', 'event_slug', 'market_slug', 'condition_id')},
                source_sha256=receipt['source_sha256'], source_receipt=receipt,
                received_at_utc=receipt['persisted_at_utc'])


def adapt_reached(archive, sha256, *, opportunity_id, position):
    try:
        receipt, source = _source(archive, sha256, position)
        entry = position['entry']
        weather = source['weather']
        evidence = weather['wu_intraday_settlement_station_observation']
        if (weather.get('market_station') != entry['station'] or weather.get('settlement_station') != entry['station']
                or evidence.get('status') != 'PROVEN' or evidence.get('settlement_source_identity_status') != 'PROVEN'
                or evidence.get('payload_quality_status') != 'PROVEN' or evidence.get('collector_code_identity_status') != 'PROVEN'
                or evidence.get('capture_generation_id') != source['capture_generation_id']
                or evidence.get('station') != entry['station'] or evidence.get('local_date') != entry['local_date']
                or evidence.get('query_role') != 'settlement' or evidence.get('settlement_query_matches_registry') is not True
                or evidence.get('artifact_rejection_reasons') or evidence.get('rejection_reasons')):
            raise ValueError('station observation authority unproven')
        zone = ZoneInfo(evidence['timezone'])
        threshold = entry['interval_c']['low']
        if not numeric(threshold):
            raise ValueError('finite boundary required')
        qualifying = []
        for row in evidence['normalized_observations']:
            observed = time(row.get('observed_at_utc'))
            temp = row.get('temp_native')
            if (row.get('schema_version') != 'wu_intraday_normalized_observation_v1'
                    or row.get('station') != entry['station'] or row.get('local_date') != entry['local_date']
                    or row.get('observation_id') != evidence.get('expected_observation_id')
                    or row.get('query_role') != 'settlement' or row.get('timezone') != evidence['timezone']
                    or not digest(row.get('source_payload_sha256')) or not numeric(temp)
                    or observed is None or not time(position['entered_at_utc']) <= observed <= time(receipt['first_received_at_utc'])
                    or observed.astimezone(zone).date().isoformat() != entry['local_date']):
                continue
            unit = row.get('native_unit')
            if unit not in ('C', 'F') or unit != evidence.get('native_unit'):
                continue
            celsius = temp if unit == 'C' else (temp-32)*5/9
            if celsius >= threshold:
                qualifying.append((observed, celsius, row))
        if not qualifying:
            return dict(status='OBSERVATION_ONLY', reasons=['NO_PROVEN_POST_ENTRY_BOUNDARY_OBSERVATION'], event=None)
        observed, celsius, row = min(qualifying, key=lambda value: value[0])
        event = _base('reached', receipt, opportunity_id, position)
        event.update(observed_at_utc=observed.isoformat(), observed_local_date=entry['local_date'],
                     observed_running_max_c=celsius, settlement_identity_status='PROVEN',
                     observation_evidence=deepcopy(row))
        event['event_id'] = fingerprint(event)
        return dict(status='REACHED_EVENT_READY', reasons=[], event=event)
    except (ValueError, KeyError, TypeError, AttributeError, ZoneInfoNotFoundError):
        return dict(status='OBSERVATION_ONLY', reasons=['PRIMARY_REACHED_EVIDENCE_UNPROVEN'], event=None)


def adapt_exit_book(archive, sha256, *, opportunity_id, position):
    try:
        receipt, source = _source(archive, sha256, position)
        entry = position['entry']
        quotes = [q for q in source['market_ladder'] if q.get('token_id') == entry['token_id']]
        if len(quotes) != 1:
            raise ValueError('exit token absent or duplicated')
        quote = quotes[0]
        if (quote.get('side') != 'YES' or quote.get('capture_generation_id') != source['capture_generation_id']
                or any(quote.get(k) != entry[k] for k in ('event_slug', 'market_slug', 'condition_id'))
                or quote.get('bucket_interval_c') != entry['interval_c'] or quote.get('present') is not True
                or quote.get('fetch_status') != 'ok' or not quote.get('book_hash')):
            raise ValueError('exit book identity or fetch unproven')
        captured = time(quote.get('captured_at_utc'))
        if captured is None or captured > time(receipt['first_received_at_utc']):
            raise ValueError('future book')
        event = _base('book', receipt, opportunity_id, position)
        event.update(captured_at_utc=captured.isoformat(), book_hash=quote['book_hash'],
                     order_min_size=quote.get('order_min_size'), bids_top=deepcopy(quote.get('bids_top')))
        event['event_id'] = fingerprint(event)
        return dict(status='EXIT_BOOK_EVENT_READY', reasons=[], event=event)
    except (ValueError, KeyError, TypeError, AttributeError):
        return dict(status='OBSERVATION_ONLY', reasons=['PRIMARY_EXIT_BOOK_UNPROVEN'], event=None)
