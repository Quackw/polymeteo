"""Five-city observation diagnostics. No orders, model promotion or settlement floor."""
import csv
from datetime import datetime, timezone
import io
import json
import math
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

from core.free_market_model_v2 import fingerprint, number, utc
from core.free_metar_observations_v1 import require, distance_km
from core.free_metar_intraday_v1 import components
from core.free_metar_final_max_v2 import maximum_nodes, vector
from core.native_intraday_inputs_v1 import forecast_fields, market_view

STATIONS = ('WSSS', 'EFHK', 'EHAM', 'LTFM', 'HKO')


def point(source, station, observed, value, received, role, **extra):
    t, receipt = utc(observed), utc(received)
    value = number(value)
    require(t <= receipt and -90 <= value <= 65, 'national_temperature_or_clock')
    return dict(source=source, station=station, observed_at_utc=t.isoformat(),
        received_at_utc=receipt.isoformat(), temperature_c=value, role=role,
        settlement_authority=False, **extra)


def national(name, raw, receipt):
    """Strict identity selection; no nearest station fallback or airport relabelling."""
    received = receipt['received_at_utc']
    if name == 'fmi':
        root = ET.fromstring(raw)
        ns = {'gml': 'http://www.opengis.net/gml/3.2', 'wml': 'http://www.opengis.net/waterml/2.0'}
        ids = [e.text for e in root.findall('.//gml:identifier', ns)]
        require('100968' in ids, 'fmi_station_identity')
        positions = [e.text for e in root.findall('.//gml:pos', ns)]
        require(any(len(p.split()) == 2 and distance_km(*map(float, p.split()), 60.32937, 24.97274) < .5
            for p in positions if p), 'fmi_station_coordinates')
        return [point('fmi_t2m', '100968', e.find('wml:time', ns).text,
            e.find('wml:value', ns).text, received, 'same_airport_separate_instrument_context')
            for e in root.findall('.//wml:MeasurementTVP', ns)
            if e.find('wml:value', ns).text not in {None, 'NaN'}]
    if name == 'hko':
        rows = list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
        selected = [r for r in rows if r.get('Automatic Weather Station') == 'HK Observatory']
        require(len(selected) == 1, 'hko_observatory_identity')
        r = selected[0]
        observed = datetime.strptime(r['Date time'], '%Y%m%d%H%M').replace(tzinfo=ZoneInfo('Asia/Hong_Kong'))
        return [point('hko_regional_1min_mean', 'HKO', observed.isoformat(),
            r['Air Temperature(degree Celsius)'], received, 'provisional_observatory_current')]
    require(name in {'nea_temperature', 'nea_rainfall'}, 'unknown_national_product')
    payload = json.loads(raw)
    require(payload['code'] == 0, 'nea_api_status')
    data = payload['data']; selected = {'S24'} if name == 'nea_temperature' else {'S24', 'S224'}
    expected_unit = 'deg C' if name == 'nea_temperature' else 'mm'
    require(data['readingUnit'] == expected_unit, 'nea_unit')
    metadata = {r['id']: r for r in data['stations']}
    coordinates = {'S24': (1.3678, 103.9823), 'S224': (1.34394, 103.98386)}
    result = []
    for batch in data['readings']:
        for row in batch['data']:
            st = row['stationId']
            if st not in selected: continue
            loc = metadata[st]['location']
            require(distance_km(loc['latitude'], loc['longitude'], *coordinates[st]) < .5, 'nea_station_coordinates')
            if name == 'nea_temperature':
                result.append(point(name, st, batch['timestamp'], row['value'], received, 'nearby_context_only'))
            else:
                t = utc(batch['timestamp']); val = number(row['value'])
                require(t <= utc(received) and 0 <= val <= 500, 'nea_rainfall_clock_or_value')
                result.append(dict(source=name, station=st, observed_at_utc=t.isoformat(),
                    received_at_utc=received, rainfall_mm=val, role='nearby_context_only', settlement_authority=False))
    require(result, 'nea_requested_station_missing')
    return result


def current_summary(rows, at):
    require(rows, 'no_current_observation')
    rows = sorted(rows, key=lambda r: (utc(r['observed_at_utc']), utc(r['received_at_utc'])))
    latest = rows[-1]; age = (utc(at) - utc(latest['observed_at_utc'])).total_seconds() / 60
    require(age >= 0 and utc(latest['received_at_utc']) <= utc(at), 'current_from_future')
    prior = [r for r in rows[:-1] if 0 < (utc(latest['observed_at_utc'])-utc(r['observed_at_utc'])).total_seconds() <= 3600]
    return dict(latest, age_minutes=age, fresh=age <= 90,
        change_last_hour_c=None if not prior else latest['temperature_c']-prior[0]['temperature_c'],
        trend_start_at_utc=None if not prior else prior[0]['observed_at_utc'],
        trend_is_sampled_not_peak_confirmation=True)


def legacy_diagnostic(state, weather, at):
    """Never infer model-input staleness solely from the record's old timestamp."""
    current = state.get('last_good_metar') or {}; maximum = state.get('day_max_source_observation') or {}
    def age(t):
        try: return (utc(at)-utc(t)).total_seconds()/60
        except (ValueError, TypeError): return None
    observed = weather.get('source_observed_at_utc') or weather.get('observation_utc')
    return dict(day_state_date=state.get('date'),
        actual_current_c=current.get('temp_c'), actual_current_observed_at_utc=current.get('obs_dt'),
        actual_current_age_minutes=age(current.get('obs_dt')),
        sampled_max_c=state.get('day_max'), sampled_max_observed_at_utc=maximum.get('obs_dt'),
        sampled_max_age_minutes=age(maximum.get('obs_dt')),
        passport_current_c=weather.get('current_temp_c'), passport_observed_at_utc=observed,
        passport_current_equals_record=weather.get('current_temp_c') is not None
            and weather.get('current_temp_c') == maximum.get('temp_c')
            and observed is not None and age(observed) == age(maximum.get('obs_dt')),
        original_current_raw_report=current.get('raw'),
        legacy_clock_not_validated_against_raw_report=True,
        passport_aviation_context=weather.get('aviation_context'),
        current_within_age_threshold=None if age(current.get('obs_dt')) is None else 0 <= age(current.get('obs_dt')) <= 90)


def response(product, station, event, obs, policy, at):
    """Fixed existing heating recipe with uncalibrated source-gap scenarios.

    Compare current bias on/off on identical inputs. This isolates that channel;
    previous-run differences include clock/forecast/high-water changes as well.
    """
    require(event['icao'] == station['icao'] in STATIONS, 'pilot_station_scope')
    day = utc(at).astimezone(ZoneInfo(station['tz'])).date().isoformat()
    require(event['local_date'] == obs['local_date'] == day, 'pilot_local_day')
    require(utc(obs['current_observed_at_utc']) <= utc(obs['current_available_at_utc']) <= utc(at)
        and 0 <= (utc(at)-utc(obs['current_observed_at_utc'])).total_seconds() <= 5400, 'pilot_observation_clock')
    market_age = (utc(at)-utc(event['captured_at_utc'])).total_seconds()
    require(0 <= market_age <= 86400, 'pilot_market_snapshot_clock')
    fields = []; seen = set()
    for row in product['rows']:
        if (row['station'], row['local_date']) != (station['icao'], day): continue
        require(row['model'] not in seen, 'pilot_duplicate_forecast'); seen.add(row['model'])
        fields.append(forecast_fields(row, product, 'direct', station, day, at, obs['current_observed_at_utc']))
    view = market_view(event, station)
    contracts = sorted(view['contracts'], key=lambda c: -math.inf if c['interval_c']['low'] is None else c['interval_c']['low'])
    require(contracts and len(contracts) <= 40, 'pilot_ladder_missing')
    intervals = [c['interval_c'] for c in contracts]
    require(intervals[0]['low'] is None and intervals[-1]['high'] is None
        and all(a['high'] == b['low'] for a, b in zip(intervals, intervals[1:])), 'pilot_ladder_gap_or_overlap')
    variants = {}; summaries = {}
    for variant in ('observed_max_plus_remaining', 'decayed_current_bias'):
        cc = components(fields, obs, policy, at, variant); nodes = []
        for c in cc:
            values, atom = maximum_nodes(obs['sampled_high_water_c'], c['raw_remaining_peak_c'] + c['applied_bias_c'], c['sigma_c'])
            nodes.extend((m, w*c['weight']) for m, w in values)
        variants[variant] = {str(gap): vector(intervals, nodes, gap) for gap in (.5, 1., 1.5)}
        summaries[variant] = cc
    quotes = [{k: c['quote'].get(k) for k in ('token_id', 'condition_id', 'side', 'bucket_label', 'best_bid',
        'best_ask', 'bids_top', 'asks_top', 'book_timestamp', 'received_at_utc', 'capture_generation_id', 'order_min_size')}
        for c in contracts]
    return dict(status='RESEARCH_RESPONSE_AVAILABLE', forecast_inputs=fields, components=summaries,
        market_snapshot_age_seconds=market_age,
        market_snapshot_status='WITHIN_FIVE_MINUTES' if market_age <= 300 else 'STALE_FOR_ENTRY',
        market_ladder_role='captured_bucket_definitions_and_historical_quotes_not_execution_proof',
        contracts=[{k: c[k] for k in ('token_id', 'bucket_label', 'interval_c')} for c in contracts],
        probability_vectors=variants, quotes=quotes,
        current_bias_effect_pp={str(g): [100*(b-a) for a, b in zip(variants['observed_max_plus_remaining'][str(g)],
            variants['decayed_current_bias'][str(g)])] for g in (.5, 1., 1.5)},
        observation_used=obs, evaluation_cutoff_utc=at,
        receive_to_evaluation_cutoff_seconds=(utc(at)-utc(obs['current_available_at_utc'])).total_seconds(),
        settlement_floor_applied=False, source_gap_status='UNVALIDATED_SENSITIVITY_SCENARIOS',
        trade_decision='NO_ENTRY_RESEARCH_ONLY', outcome=None,
        execution_verified=False, probability_skill_verified=False, profit_verified=False)
