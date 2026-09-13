"""Causal remaining-heating diagnostics; no trading or probability overrides.

Repeated polls are not independent observations. Operational maxima never acquire
settlement authority here. Optional hourly forecast is an explicit as-of input.
"""
from datetime import datetime, timedelta, time, timezone
from zoneinfo import ZoneInfo
from math import isfinite
from core.research_airport_scope_v1 import ZONES

VERSION = 'remaining_heating_state_v1'


def clock(value):
    try:
        result = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return result.astimezone(timezone.utc) if result.tzinfo else None
    except ValueError:
        return None


def number(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and isfinite(value)


def observation(event, as_of):
    """Keep temperature/source/station/time from one record, never scalar fallbacks."""
    w = event.get('weather') or {}
    field = ((w.get('heating_inputs') or {}).get('fields') or {}).get('temperature_c') or {}
    candidates = [('current_observation', w.get('current_observation') or {}),
                  ('heating_inputs.temperature_c', dict(
                      station=field.get('station'), source=field.get('source'),
                      temperature_c=field.get('value'), observation_utc=field.get('observed_at_utc'),
                      received_at_utc=field.get('received_at_utc'), source_observation_id=field.get('source_observation_id')))]
    now = clock(as_of); station = event.get('icao'); valid = []; reasons = []
    for origin, record in candidates:
        if not record or not record.get('source'):
            continue
        observed = clock(record.get('observation_utc')); received = clock(record.get('received_at_utc'))
        value = record.get('temperature_c')
        if not now or station not in ZONES or record.get('station') != station:
            reasons.append('OBSERVATION_IDENTITY_MISSING'); continue
        if not number(value) or not -90 <= value <= 65 or not observed or not received or not observed <= received <= now:
            reasons.append('OBSERVATION_VALUE_OR_CLOCK_INVALID'); continue
        if observed.astimezone(ZoneInfo(ZONES[station])).date().isoformat() != event.get('local_date'):
            reasons.append('OBSERVATION_WRONG_LOCAL_DAY'); continue
        if (now-observed).total_seconds() > 1800:
            reasons.append('OBSERVATION_STALE'); continue
        valid.append(dict(station=station, source=record['source'], temperature_c=value,
                          observed_at_utc=observed.isoformat(), received_at_utc=received.isoformat(),
                          input_field=origin, source_observation_id=record.get('source_observation_id')))
    if not valid:
        return None, reasons[0] if reasons else 'OBSERVATION_IDENTITY_MISSING'
    latest = max(clock(r['observed_at_utc']) for r in valid)
    newest = [r for r in valid if clock(r['observed_at_utc']) == latest]
    if len({r['temperature_c'] for r in newest}) > 1:
        return None, 'OBSERVATION_REVISION_CONFLICT'
    # Choose an entire eligible record. Never combine a value from one field
    # with the clock of another, and never let a new receipt refresh old weather.
    return max(newest, key=lambda r: clock(r['received_at_utc'])), None


def remaining_curve(product, station, day, as_of, observed_at):
    """Explicit hourly series through midnight, including bracket at observation.

    All points must come from the same run and have been received by as_of.
    Next midnight brackets the end of day; it is never an observed day maximum.
    """
    now=clock(as_of); obs=clock(observed_at)
    def bad(reason): return dict(status='UNAVAILABLE', reason=reason)
    if not product: return bad('HOURLY_PATH_MISSING')
    if product.get('station')!=station or product.get('local_date')!=day or not product.get('model'):
        return bad('FORECAST_IDENTITY_MISMATCH')
    cycle=clock(product.get('cycle_utc')); available=clock(product.get('received_at_utc'))
    if not cycle or not available or not cycle<=available<=now or (now-cycle).total_seconds()>86400:
        return bad('FORECAST_CLOCK_OR_AGE_INVALID')
    zone=ZoneInfo(ZONES[station]); end=datetime.combine(now.astimezone(zone).date()+timedelta(days=1),time(),zone).astimezone(timezone.utc)
    points={}
    for row in product.get('curve') or []:
        valid=clock(row.get('valid_at_utc')); received=clock(row.get('received_at_utc'));v=row.get('temperature_c')
        if not valid or not received or not cycle<=received<=available or not number(v) or not -90<=v<=65:
            return bad('FORECAST_POINT_INVALID')
        if valid < cycle: return bad('FORECAST_VALID_BEFORE_CYCLE')
        if valid in points: return bad('FORECAST_DUPLICATE_TIME')
        points[valid]=v
    start=obs.replace(minute=0,second=0,microsecond=0);tick=start
    while tick<=end:
        if tick not in points:return bad('REMAINING_HOURLY_GAP')
        tick+=timedelta(hours=1)
    def interp(at):
        lo=at.replace(minute=0,second=0,microsecond=0)
        if at==lo:return points[lo]
        return points[lo]+(points[lo+timedelta(hours=1)]-points[lo])*(at-lo).total_seconds()/3600
    # Midnight belongs to tomorrow; use it only to interpolate the final
    # representable instant of this local day.
    final_instant=end-timedelta(microseconds=1)
    values=[(now,interp(now)), (final_instant,interp(final_instant))]+[(t,v) for t,v in points.items() if now<t<end]
    peak_at,peak=max(values,key=lambda x:(x[1],-x[0].timestamp()))
    return dict(status='AVAILABLE_RESEARCH',model=product['model'],cycle_utc=cycle.isoformat(),
                received_at_utc=available.isoformat(),remaining_raw_peak_c=peak,
                remaining_peak_at_utc=peak_at.isoformat(),modeled_at_observation_c=interp(obs),
                modeled_change_from_observation_c=peak-interp(obs),coverage_end_utc=end.isoformat(),
                modeled_at_cutoff_c=interp(now),
                future_peak_time_kind='WINDOW_START' if peak_at==now else 'DAY_END_BOUNDARY' if peak_at==final_instant else 'HOURLY_POINT',
                midnight_is_bracket=True, forecast_day_end_exclusive_utc=end.isoformat())


def evaluate(event, history, as_of, forecast=None):
    """history contains only prior bound observations, not final labels or prices."""
    out=dict(schema_version=VERSION,station=event.get('icao'),local_date=event.get('local_date'),
             evaluated_at_utc=as_of,status='UNAVAILABLE',observed_state='UNKNOWN',
             post_peak_confirmed=False,remaining_heating_c=None,probability_override=None,
             decision_influence=False,calibration_validated=False,orders_sent=False,
             reported_running_max_c=(event.get('weather') or {}).get('running_daily_max_c'),
             operational_running_max_c=(event.get('weather') or {}).get('operational_running_daily_max_c',(event.get('weather') or {}).get('running_daily_max_c')),
             operational_max_origin='explicit_operational_field' if 'operational_running_daily_max_c' in (event.get('weather') or {}) else 'legacy_reported_field',
             official_history_running_max_c=(event.get('weather') or {}).get('official_history_running_daily_max_c'),
             maxima_revalidated_here=False,
             settlement_floor_applied=False)
    now=clock(as_of);st=event.get('icao');day=event.get('local_date')
    if not now or st not in ZONES or now.astimezone(ZoneInfo(ZONES[st])).date().isoformat()!=day:
        return out|{'reason':'NOT_CURRENT_STATION_DAY'}
    obs,reason=observation(event,as_of)
    if not obs:return out|{'reason':reason}
    out['observation']=obs
    # Reject conflicting versions of a time; a revision policy is needed to resolve them.
    bytime={};conflict=False
    for p in [*history,obs]:
        at=clock(p.get('observed_at_utc'));receipt=clock(p.get('received_at_utc'))
        if p.get('station')!=st or p.get('source')!=obs['source'] or not at or not receipt or not at<=receipt<=now:
            continue
        if at.astimezone(ZoneInfo(ZONES[st])).date().isoformat()!=day or not 0<=(clock(obs['observed_at_utc'])-at).total_seconds()<=7200:
            continue
        if not number(p.get('temperature_c')):continue
        if at in bytime and bytime[at]['temperature_c']!=p['temperature_c']:conflict=True
        bytime[at]=p
    seq=[bytime[t] for t in sorted(bytime)]
    out.update(status='OBSERVATIONS_ONLY',distinct_observations=len(seq),observed_window_minutes=0,
               temperature_c=obs['temperature_c'],source=obs['source'])
    if conflict:return out|{'status':'UNAVAILABLE','reason':'OBSERVATION_REVISION_CONFLICT'}
    if len(seq)>=3:
        times=[clock(p['observed_at_utc']) for p in seq];span=(times[-1]-times[0]).total_seconds()/60
        gaps=[(b-a).total_seconds()/60 for a,b in zip(times,times[1:])]
        out['observed_window_minutes']=span
        if span>=60 and max(gaps)<=65:
            values=[p['temperature_c'] for p in seq];delta=values[-1]-values[0];drop=max(values)-values[-1]
            # Hypothesis thresholds, never a calibrated probability or peak confirmation.
            recent_rise=values[-1]-min(values[:-1])
            state='REHEATING' if recent_rise>=.5 and min(values[:-1])<values[0]-.5 else 'WARMING' if delta>=.5 else 'COOLING' if delta<=-.5 and drop>=.5 else 'PLATEAU'
            out.update(observed_state=state,observed_change_c=delta,drop_from_window_max_c=drop)
    curve=remaining_curve(forecast,st,day,as_of,obs['observed_at_utc']);out['forecast']=curve
    if curve['status']!='AVAILABLE_RESEARCH':
        out['reason']=curve['reason'];return out
    # Bias-preserving increment is a research estimate; not a calibrated upper bound.
    signed_change=curve['modeled_change_from_observation_c']
    gain=max(0.,signed_change)
    out.update(status='AVAILABLE_RESEARCH',remaining_heating_c=gain,
               remaining_temperature_estimate_c=obs['temperature_c']+gain,
               bias_adjusted_future_peak_c=obs['temperature_c']+signed_change,
               applied_anchor_offset_c=obs['temperature_c']-curve['modeled_at_observation_c'],
               future_curve_peak_at_utc=curve['remaining_peak_at_utc'],
               future_peak_time_kind=curve['future_peak_time_kind'],
               heating_reference_observation_utc=obs['observed_at_utc'],
               remaining_window_start_utc=as_of,
               estimated_remaining_peak_at_utc=curve['remaining_peak_at_utc'] if signed_change>0 else None,
               remaining_peak_timing_status='POSITIVE_GAIN_SCENARIO' if signed_change>0 else 'NO_ADDITIONAL_GAIN_PROJECTED',
               estimate_scope='MAX_OF_OBSERVATION_ANCHOR_AND_FUTURE_CURVE_NOT_DAILY_MAX',
               reported_day_max_status='REPORTED_NOT_REVALIDATED_HERE' if number(out['reported_running_max_c']) else 'MISSING',
               peak_state='POST_PEAK_CANDIDATE' if out['observed_state']=='COOLING' and gain<.5 else 'REHEATING_POSSIBLE' if gain>=.5 else 'UNCONFIRMED')
    return out
