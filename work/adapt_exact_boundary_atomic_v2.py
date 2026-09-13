"""Join an available final forecast to a later book without backdating knowledge."""
from copy import deepcopy
import hashlib
import json

from core.exact_boundary_calibration_receipt_v2 import calibration_receipt
from core.exact_boundary_final_probability_v2 import FINAL_TARGET, time, numeric
from work.exact_boundary_raw_books_v2 import normalize_raw_books, RAW_SCHEMA
from work.exact_boundary_source_archive_v2 import decode_json


def adapt_archived_candidate(archive, *, forecast_sha256, book_sha256, calibration_sha256,
                             station, market_date):
    """Production join uses verified local receipts, never supplied clocks."""
    from work.exact_boundary_source_archive_v2 import load_receipt
    forecast_receipt, forecast_raw = load_receipt(archive, forecast_sha256)
    book_receipt, book_raw = load_receipt(archive, book_sha256)
    calibration_receipt_record, calibration_raw = load_receipt(archive, calibration_sha256)
    result = adapt_candidate(forecast_raw, book_raw, calibration_raw,
        station=station, market_date=market_date,
        forecast_received_at_utc=forecast_receipt['persisted_at_utc'],
        book_received_at_utc=book_receipt['first_received_at_utc'])
    result['source_receipts'] = dict(forecast=forecast_receipt, book=book_receipt,
                                   calibration=calibration_receipt_record)
    if result['event'] is not None:
        result['event']['source_receipts'] = deepcopy(result['source_receipts'])
    return result


def adapt_candidate(forecast_raw, book_raw, calibration_raw, *, station, market_date,
                    forecast_received_at_utc, book_received_at_utc):
    """Raw files and locally recorded receipt clocks are required provenance.

    Forecast capture_generation_id describes the probability lineage. A separate
    book_capture_generation_id describes execution: newer books are intentional.
    No source authority is upgraded here, including when the source is stale.
    """
    reasons = []
    try:
        forecast, books = decode_json(forecast_raw), decode_json(book_raw)
        books = normalize_raw_books(books, station=station, market_date=market_date)
        def select(payload):
            matches = [e for e in payload['events'] if e.get('icao') == station and e.get('local_date') == market_date]
            if len(matches) != 1:
                raise ValueError('station-day absent or duplicated')
            return matches[0]
        original, current = select(forecast), select(books)
        generated = time(forecast.get('generated_at_utc'))
        available, received = time(forecast_received_at_utc), time(book_received_at_utc)
        if not (generated and available and received and generated <= available <= received):
            reasons.append('LOCAL_RECEIPT_CLOCKS_INVALID')
        if (forecast.get('schema_version') != 'atomic_probability_passport_v1'
                or books.get('schema_version') not in ('atomic_probability_passport_v1', RAW_SCHEMA)
                or forecast.get('probability_formula_version') != 'market_interval_exact_run_calibrated_normal_v3'):
            reasons.append('PASSPORT_SCHEMA_OR_FORMULA_UNPROVEN')
        for payload, event in ((forecast, original), (books, current)):
            if not payload.get('capture_generation_id') or payload['capture_generation_id'] != event.get('capture_generation_id'):
                reasons.append('PASSPORT_GENERATION_MISMATCH')
        if not original.get('event_slug') or original['event_slug'] != current.get('event_slug'):
            reasons.append('MARKET_EVENT_MISMATCH')
        weather = original.get('weather', {})
        intraday = weather.get('wu_intraday_settlement_station_observation', {})
        if (weather.get('market_station') != station or weather.get('settlement_station') != station
                or intraday.get('status') != 'PROVEN'
                or intraday.get('new_money_authorized') is not False or intraday.get('paper_only') is not True
                or intraday.get('decision_influence') is not False
                or intraday.get('positive_yes_proof_candidate') is not True
                or intraday.get('settlement_source_identity_status') != 'PROVEN'
                or intraday.get('payload_quality_status') != 'PROVEN'
                or intraday.get('collector_code_identity_status') != 'PROVEN'
                or intraday.get('local_date') != market_date
                or intraday.get('capture_generation_id') != forecast.get('capture_generation_id')
                or intraday.get('artifact_rejection_reasons') or intraday.get('rejection_reasons')):
            reasons.append('SETTLEMENT_SOURCE_AUTHORITY_UNPROVEN')
        surface, model = original['probability_surface'], original['model']
        if (surface.get('conditioning') != 'final_tmax_at_or_above_observed_running_max'
                or surface.get('status') != 'available' or surface.get('interval_topology') != 'complete'):
            reasons.append('FINAL_SURFACE_UNPROVEN')
        calibration = calibration_receipt(calibration_raw, model, station=station,
            market_date=market_date, computed_at_utc=forecast.get('generated_at_utc'))
        reasons.extend(calibration['reasons'])
        target = original['ladder_roles']['higher_step_1_yes']
        rows = []
        for row in surface['rows']:
            matches = [q for q in original['market_ladder'] if q.get('side') == 'YES'
                       and q.get('bucket_label') == row.get('bucket_label')
                       and q.get('bucket_interval_c') == row.get('interval_c')]
            if len(matches) != 1 or not matches[0].get('token_id'):
                raise ValueError('ambiguous exact interval token')
            rows.append(dict(token_id=matches[0]['token_id'], interval_c=deepcopy(row['interval_c']),
                             probability=row['probability']))
        quotes = [q for q in current['market_ladder'] if q.get('token_id') == target.get('token_id') and q.get('side') == 'YES']
        if len(quotes) != 1:
            raise ValueError('later book token missing or duplicated')
        quote = quotes[0]
        if (quote.get('capture_generation_id') != books.get('capture_generation_id')
                or quote.get('event_slug') != original.get('event_slug')
                or quote.get('bucket_interval_c') != target.get('bucket_interval_c')
                or not quote.get('market_slug') or quote.get('market_slug') != target.get('market_slug')
                or not quote.get('condition_id') or quote.get('condition_id') != target.get('condition_id')):
            reasons.append('LATER_BOOK_IDENTITY_MISMATCH')
        if quote.get('fetch_status') != 'ok' or quote.get('present') is not True:
            reasons.append('LATER_BOOK_FETCH_UNPROVEN')
        captured = time(quote.get('captured_at_utc'))
        if not (available and captured and received and available <= captured <= received):
            reasons.append('WAIT_FOR_BOOK_AFTER_FORECAST_RECEIPT')
        # A newer physical state can invalidate an exact bucket while the old
        # forecast is waiting for execution. Do not silently ignore that update.
        current_floor = current.get('probability_surface', {}).get('conditioning_floor_c')
        if (not numeric(current_floor) or not numeric(surface.get('conditioning_floor_c'))
                or current_floor != surface.get('conditioning_floor_c')):
            reasons.append('WEATHER_FLOOR_CHANGED_REFORECAST_REQUIRED')
        token = target['token_id']
        signature = calibration['run_signature']
        identity = dict(station=station, local_date=market_date,
                        capture_generation_id=forecast['capture_generation_id'], run_signature=signature)
        receipt = dict(**identity, prediction_target=FINAL_TARGET, calibration=calibration,
                       settlement_identity_status='PROVEN' if 'SETTLEMENT_SOURCE_AUTHORITY_UNPROVEN' not in reasons else 'UNPROVEN',
                       source_sha256=hashlib.sha256(forecast_raw).hexdigest(),
                       computed_at_utc=forecast.get('generated_at_utc'), available_at_utc=forecast_received_at_utc, rows=rows)
        candidate = dict(**identity, token_id=token, interval_c=deepcopy(target['bucket_interval_c']),
                         event_slug=original['event_slug'], market_slug=quote.get('market_slug'),
                         condition_id=quote.get('condition_id'),
                         side='YES', selected_role='higher_step_1_yes',
                         quote_captured_at_utc=quote.get('captured_at_utc'),
                         book_capture_generation_id=books['capture_generation_id'],
                         book_source_sha256=hashlib.sha256(book_raw).hexdigest(),
                         quote=dict(captured_at_utc=quote.get('captured_at_utc'), book_hash=quote.get('book_hash'),
                                    order_min_size=quote.get('order_min_size'), asks_top=deepcopy(quote.get('asks_top'))))
        event = dict(kind='candidate', candidate=candidate, probability_receipt=receipt,
                     event_id=hashlib.sha256((receipt['source_sha256']+candidate['book_source_sha256']+station+market_date).encode()).hexdigest())
    except (KeyError, ValueError, TypeError, AttributeError):
        reasons.append('PRIMARY_INPUT_INCOMPLETE')
        event = None
    return dict(status='READY_FOR_ENTRY_EVALUATION' if not reasons else 'OBSERVATION_ONLY',
                reasons=sorted(set(reasons)), event=event if not reasons else None)
