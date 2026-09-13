"""Boundary-safe shadow probabilities. Forecast midnight is a bracket, not an observed max."""
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
import math
from core.free_market_model_v2 import utc
from core.free_metar_observations_v1 import require
from core.native_intraday_inputs_v1 import forecast_fields as original_fields, interpolate, market_view
from core.free_metar_intraday_v1 import components
from core.free_metar_final_max_v2 import maximum_nodes, vector

STATIONS=('WSSS','EFHK','EHAM','LTFM','HKO')

def forecast_fields(row, product, kind, station, day, at, observation_at):
    original=original_fields(row,product,kind,station,day,at,observation_at)
    local=utc(at).astimezone(ZoneInfo(station['tz']))
    if local.hour != 23 or local.date().isoformat()!=day:
        return original
    require(kind=='direct','boundary_requires_hourly_direct')
    following=(local.date()+timedelta(days=1)).isoformat()
    matches=[r for r in product['rows'] if (r['station'],r['local_date'],r['model'])==(row['station'],following,row['model'])]
    require(len(matches)==1,'boundary_next_day_row_missing_or_ambiguous')
    nxt=matches[0]
    original_fields(nxt,product,kind,station,following,at,None) # validates cycle, receipts and grid
    midnight=datetime.combine(local.date()+timedelta(days=1),time(),ZoneInfo(station['tz']))
    midnight=utc(midnight.isoformat())
    points={utc(p['valid_at_utc']):float(p['temperature_c']) for p in row['curve']}
    boundary=[p for p in nxt['curve'] if utc(p['valid_at_utc'])==midnight]
    require(len(boundary)==1,'boundary_midnight_point_missing')
    points[midnight]=float(boundary[0]['temperature_c'])
    current=interpolate(points,utc(at),1)
    observed=interpolate(points,utc(observation_at),1) if observation_at else None
    require(current is not None and observed is not None,'boundary_interpolation_not_bracketed')
    maximum=max(current,points[midnight]);peak=midnight if points[midnight]>current else utc(at)
    return dict(original,status='REMAINING_GRID_AVAILABLE',remaining_sampled_max_c=maximum,
        remaining_sampled_peak_at_utc=peak.isoformat(),temperature_at_cutoff_c=current,
        temperature_at_observation_c=observed,modeled_change_from_observation_to_remaining_peak_c=maximum-observed,
        remaining_points=1,expected_remaining_points=1,missing_remaining_times_utc=[],
        boundary_method='linear_last_hour_supremum_with_same_cycle_midnight_bracket',
        boundary_point_available_at_utc=boundary[0]['received_at_utc'],
        boundary_point_valid_at_utc=boundary[0]['valid_at_utc'],
        boundary_is_future_forecast_not_observed_day_max=True)

def hko_observation(row, old_state, history, at):
    """Preserve observed and provider maxima separately; sampled coverage is explicit."""
    cur=row.get('current') or {};day=row['local_date'];clock=utc(at);zone=ZoneInfo('Asia/Hong_Kong')
    require(cur.get('station')=='HKO' and cur.get('source')=='hko_regional_1min_mean','hko_current_station_or_product')
    observed=utc(cur['observed_at_utc']);received=utc(cur['received_at_utc'])
    require(observed<=received<=clock and observed.astimezone(zone).date().isoformat()==day,'hko_waiting_current_day_observation')
    require((clock-observed).total_seconds()<=5400,'hko_current_stale')
    value=float(cur['temperature_c']);require(math.isfinite(value) and -90<=value<=65,'hko_current_temperature')
    points=history.setdefault(day,{})
    # Conflicting corrections remain conservative for a sampled high-water, not official truth.
    points[observed.isoformat()]=max(value,points.get(observed.isoformat(),value))
    times=sorted(utc(t) for t in points)
    midnight=datetime.combine(observed.astimezone(zone).date(),time(),zone)
    start_gap=(times[0]-midnight).total_seconds()
    max_gap=max([(b-a).total_seconds() for a,b in zip(times,times[1:])]+[(clock-times[-1]).total_seconds()])
    coverage=start_gap<=900 and max_gap<=1800
    sampled=max(points.values())
    provider=None
    if (old_state.get('station')==old_state.get('actual_observation_station')=='HKO'
            and old_state.get('date')==day and old_state.get('hko_source_day_epoch_confirmed') is True):
        generated=utc(old_state['generated_at_utc']);t=utc(old_state['observed_at_utc'])
        if t<=generated<=clock and t.astimezone(zone).date().isoformat()==day and (clock-generated).total_seconds()<=7200:
            candidate=old_state.get('hko_running_daily_max_c')
            if isinstance(candidate,(int,float)) and math.isfinite(candidate) and -90<=candidate<=65:provider=candidate
    obs=dict(current_c=value,current_observed_at_utc=observed.isoformat(),current_available_at_utc=received.isoformat(),
        current_age_minutes=(clock-observed).total_seconds()/60,current_fresh=True,local_date=day,
        sampled_high_water_c=max(sampled,provider) if provider is not None else sampled,
        own_observed_max_c=sampled,provider_daily_max_c=provider,
        provider_status='CONFIRMED_CURRENT_DAY' if provider is not None else 'WAITING_FOR_PROVIDER_DAY_MAX_CONFIRMATION',
        day_sampling_span_adequate=coverage or provider is not None,
        sampled_coverage=dict(first_observation_gap_seconds=start_gap,maximum_gap_seconds=max_gap,points=len(points)),
        coverage_basis='confirmed_provider_or_same_day_sampled_observations_15min_start_30min_gaps',
        continuous_day_coverage_proven=False,official_daily_max_proven=False,settlement_floor_allowed=False)
    return obs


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
