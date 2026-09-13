"""Remaining-day GFS/ICON context; no entry probabilities or settlement claims."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
import math

from core.free_market_model_v2 import utc, number, fingerprint
from core.native_intraday_inputs_v1 import forecast_fields, interpolate


def require(value, reason):
    if not value:
        raise ValueError(reason)


def calculate(event, station, product, as_of, max_cycle_hours=24):
    now = utc(as_of)
    day = event['local_date']
    zone = ZoneInfo(station['tz'])
    require(event['icao'] == station['icao'] in {'WSSS', 'HKO'}, 'station_scope')
    require(now.astimezone(zone).date().isoformat() == day, 'not_current_local_day')
    weather = event['weather']
    require(weather.get('date_aligned') is True and weather.get('market_station') == station['icao']
            and weather.get('settlement_station') == station['icao'], 'observation_station_day')
    if station['icao'] == 'HKO':
        require(weather.get('source') == 'hko_regional_weather_running_max'
                and weather.get('source_status') == 'verified_live_provisional', 'hko_official_source_required')
        high = number(weather['hko_running_daily_max_c'])
        require(high == number(weather['running_daily_max_c']), 'hko_maximum_disagreement')
    else:
        current = weather.get('current_observation') or {}
        proof = (weather.get('aviation_context') or {}).get('station_day_high_water_evidence') or {}
        require(current.get('station') == 'WSSS' and current.get('source') in {'aviationweather_metar', 'noaa_metar'}
                and current.get('local_date') == day, 'wsss_current_metar_required')
        require(proof.get('status') == 'PROVEN' and proof.get('station') == 'WSSS'
                and proof.get('local_date') == day, 'wsss_sampled_maximum_required')
        high = number(proof['retained_station_day_high_water_c'])
        require(high == number(weather['running_daily_max_c']), 'wsss_maximum_disagreement')
    observed, received = utc(weather['source_observed_at_utc']), utc(weather['source_snapshot_utc'])
    require(observed <= received <= now and observed.astimezone(zone).date().isoformat() == day,
            'observation_clock')
    require(0 <= (now-observed).total_seconds() <= min(30, number(weather['max_observation_age_minutes']))*60,
            'observation_stale')
    current_c = number(weather['current_temp_c'])
    require(-90 <= current_c <= high <= 65, 'current_or_maximum_invalid')
    cycle = utc(product['cycle_utc'])
    require(product.get('schema_version') == 'free_forecast_shadow_v1' and product.get('status') == 'ok'
            and product.get('shadow_only') is True and product.get('decision_influence') is False
            and product.get('live_trading_allowed') is False and not product.get('errors'), 'forecast_contract')
    require(0 <= (now-cycle).total_seconds() <= min(24, max_cycle_hours)*3600, 'forecast_cycle_age')
    midnight = datetime.combine(now.astimezone(zone).date()+timedelta(days=1), time(), zone).astimezone(ZoneInfo('UTC'))
    next_day = midnight.astimezone(zone).date().isoformat()
    results = []
    for model in ('gfs', 'icon'):
        rows = [r for r in product['rows'] if (r['station'],r['model'],r['local_date']) == (station['icao'],model,day)]
        following = [r for r in product['rows'] if (r['station'],r['model'],r['local_date']) == (station['icao'],model,next_day)]
        require(len(rows) == len(following) == 1, 'hourly_rows_missing_or_duplicate')
        row, nxt = rows[0], following[0]
        # Validates actual point grids, cycle, byte-derived row identity, receipts,
        # and honest full-day completeness flags. Partial today is permitted.
        forecast_fields(row,product,'direct',station,day,as_of,observed.isoformat())
        forecast_fields(nxt,product,'direct',station,next_day,as_of,None)
        points = {utc(p['valid_at_utc']): number(p['temperature_c']) for p in row['curve']}
        boundary = [p for p in nxt['curve'] if utc(p['valid_at_utc']) == midnight]
        require(len(boundary) == 1, 'midnight_bracket_missing')
        points[midnight] = number(boundary[0]['temperature_c'])
        tick = now.replace(minute=0,second=0,microsecond=0)
        while tick <= midnight:
            require(tick in points, 'remaining_hour_gap')
            tick += timedelta(hours=1)
        at_current, at_observed = interpolate(points,now,1), interpolate(points,observed,1)
        require(at_current is not None and at_observed is not None, 'observation_not_bracketed')
        future = [(now,at_current)] + [(t,v) for t,v in points.items() if now < t <= midnight]
        peak_at, peak = max(future,key=lambda item:(item[1],-item[0].timestamp()))
        bias = current_c - at_observed
        require(abs(bias) <= 6, 'observation_forecast_disagreement')
        lead = (peak_at-observed).total_seconds()/3600
        adjusted = peak + bias*math.exp(-lead/6)
        results.append(dict(model=model, cycle_utc=cycle.isoformat(),
            row_sha256=fingerprint(row), boundary_row_sha256=fingerprint(nxt),
            source_rows=[row, nxt], remaining_raw_peak_c=peak, remaining_peak_at_utc=peak_at.isoformat(),
            modeled_temperature_at_observation_c=at_observed,
            current_bias_c=bias, remaining_bias_adjusted_peak_c=adjusted,
            raw_day_max_estimate_c=max(high,peak), bias_adjusted_day_max_estimate_c=max(high,adjusted)))
    return dict(status='REMAINING_DAY_CONTEXT_AVAILABLE', station=station['icao'], local_date=day,
        evaluated_at_utc=as_of, observation_utc=observed.isoformat(), observation_received_at_utc=received.isoformat(),
        observation_source=weather['source'], current_temp_c=current_c,
        reached_max_c=high, observation_age_minutes=(now-observed).total_seconds()/60,
        forecast_cycle_utc=cycle.isoformat(), forecast_cycle_age_hours=(now-cycle).total_seconds()/3600,
        coverage_end_utc=midnight.isoformat(), boundary_method='same_cycle_linear_midnight_supremum',
        midnight_is_forecast_bracket_not_observed_max=True, models=results,
        raw_day_max_estimate_c=sum(r['raw_day_max_estimate_c'] for r in results)/2,
        bias_adjusted_day_max_estimate_c=sum(r['bias_adjusted_day_max_estimate_c'] for r in results)/2,
        decision_influence=False, settlement_floor_applied=False, probability_skill_verified=False,
        trade_decision='NO_ENTRY_RESEARCH_ONLY',
        limits=['hourly_samples_can_miss_between_hour_peaks','sampled_max_not_final_settlement',
                'bias_decay_and_weights_uncalibrated','no_profit_or_execution_proof'])


def attach(result, passport, product, plan, as_of):
    originals = {(e['icao'],e['local_date'],e['event_slug']):e for e in passport['events']}
    stations = {s['icao']:s for s in plan['stations']}
    count = 0
    for event in result['events']:
        if event['station'] not in {'HKO','WSSS'}:
            continue
        try:
            source = originals[event['station'],event['local_date'],event['event_slug']]
            value = calculate(source, stations[event['station']], product, as_of)
            count += 1
        except (KeyError,ValueError,TypeError) as exc:
            value = dict(status='UNAVAILABLE',reason=str(exc),decision_influence=False,
                         evaluated_at_utc=as_of,trade_decision='NO_ENTRY_RESEARCH_ONLY')
        event['remaining_day_context'] = value
    result['remaining_day_context_available'] = count
    return result
