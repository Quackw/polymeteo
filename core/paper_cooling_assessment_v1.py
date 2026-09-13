"""Replayable research condition for post-peak paper NO; no final-peak claim."""
from dataclasses import asdict
from core.remaining_heating_state_v1 import evaluate as heating, observation, clock, number
from core.aviation_weather_decision import AviationWeatherSnapshot, evaluate_aviation_weather

VERSION='paper_cooling_assessment_v1'


def assess(event, context, *, as_of):
    try:
        return _assess(event,context,as_of=as_of)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return dict(schema_version=VERSION,station=event.get('icao'),local_date=event.get('local_date'),
            status='UNAVAILABLE',reason='COOLING_INPUT_INVALID',paper_post_peak_condition_met=False,
            daily_peak_final=False,calibration_validated=False,orders_sent=False)


def _assess(event, context, *, as_of):
    result=dict(schema_version=VERSION,station=event.get('icao'),local_date=event.get('local_date'),
        event_slug=event.get('event_slug'),evaluated_at_utc=as_of,status='UNAVAILABLE',
        paper_post_peak_condition_met=False,daily_peak_final=False,
        calibration_validated=False,orders_sent=False)
    def fail(reason):return dict(result,reason=reason)
    now=clock(as_of)
    if not now:return fail('INVALID_AS_OF')
    if not isinstance(context,dict) or context.get('status')!='EVIDENCE_LOADED':
        return fail('PEAK_CONTEXT_UNAVAILABLE')
    if any(context.get(k)!=event.get(e) for k,e in (
        ('station','icao'),('local_date','local_date'),('event_slug','event_slug'))):
        return fail('PEAK_CONTEXT_EVENT_MISMATCH')
    report_at=clock(context.get('source_report_generated_at'))
    if not report_at or report_at>now:return fail('PEAK_CONTEXT_CLOCK_UNPROVEN')
    if event.get('source_missing'):return fail('UPSTREAM_SOURCE_GATE')
    observed,reason=observation(event,as_of)
    if not observed:return fail(reason)
    forecasts=context.get('forecasts') or []
    if sorted(p.get('model','') for p in forecasts)!=['gfs','icon']:
        return fail('TWO_MODELS_REQUIRED')
    history=context.get('history') or []
    diagnostics=[heating(event,history,as_of,forecast) for forecast in forecasts]
    result['models']=diagnostics
    if any(r.get('status')!='AVAILABLE_RESEARCH' for r in diagnostics):
        return fail('REMAINING_DAY_FORECAST_UNPROVEN')
    if any(r.get('observed_state')!='COOLING' for r in diagnostics):
        return fail('SUSTAINED_COOLING_UNPROVEN')
    gain=max(r['remaining_heating_c'] for r in diagnostics)
    if gain>.3:return fail('REHEATING_POSSIBLE')
    observed_at=clock(observed['observed_at_utc'])
    # Use the same provider and actual elapsed observation times, not poll times.
    points=[]
    for row in [*history,observed]:
        at=clock(row.get('observed_at_utc'));received=clock(row.get('received_at_utc'))
        if (row.get('station')==observed['station'] and row.get('source')==observed['source']
            and number(row.get('temperature_c')) and at and received and at<=received<=now
            and 0<=(observed_at-at).total_seconds()<=7200):points.append(row)
    def trend(minutes):
        wanted=minutes*60
        older=[p for p in points if wanted<=(observed_at-clock(p['observed_at_utc'])).total_seconds()<=wanted+900]
        if not older:return None
        row=max(older,key=lambda p:clock(p['observed_at_utc']))
        seconds=(observed_at-clock(row['observed_at_utc'])).total_seconds()
        return (observed['temperature_c']-row['temperature_c'])*wanted/seconds
    trend30,trend60=trend(30),trend(60)
    if trend60 is None or trend60>-.3 or (trend30 is not None and trend30>0):
        return fail('RECENT_COOLING_TREND_UNPROVEN')
    weather_inputs=((event.get('weather') or {}).get('heating_inputs') or {})
    fields=weather_inputs.get('fields') or {}
    configured_age=weather_inputs.get('max_age_seconds')
    context_age=min(1800,configured_age) if number(configured_age) and configured_age>0 else 1800
    used={}
    def field(name):
        row=fields.get(name) or {};at=clock(row.get('observed_at_utc'));received=clock(row.get('received_at_utc'))
        if (row.get('status')=='FRESH' and row.get('station')==event.get('icao') and at and received
            and at<=received<=now and (now-at).total_seconds()<=context_age):
            value=row.get('value')
            if name=='cloud_cover_category':
                if not isinstance(value,str):return None
            elif not number(value):return None
            used[name]=row;return row.get('value')
        return None
    snapshot=AviationWeatherSnapshot(city=observed['station'],icao=observed['station'],
        local_date=event['local_date'],observed_at_utc=observed['observed_at_utc'],
        source_cutoff_utc=observed['observed_at_utc'],source_age_minutes=(now-observed_at).total_seconds()/60,
        current_temp_c=observed['temperature_c'],observed_max_c=max(p['temperature_c'] for p in points),
        remaining_gain_c=gain,trend_30m_c=trend30,trend_60m_c=trend60,
        cloud_category=field('cloud_cover_category') or '',humidity_pct=field('relative_humidity_pct'),
        dew_point_c=field('dewpoint_c'),wind_speed_kt=field('wind_speed_knots'),
        wind_direction_deg=field('wind_direction_deg'))
    decision=evaluate_aviation_weather(snapshot)
    result.update(weather_inputs_used=used,physical_inputs=asdict(snapshot),weather_assessment=asdict(decision))
    if not used:return fail('WEATHER_CONTEXT_UNAVAILABLE')
    if decision.verdict!='COOLING_STARTED':return fail('WEATHER_COOLING_NOT_CONFIRMED')
    # This verifies a named experimental condition, not a calibrated probability
    # or knowledge that a future reheating episode cannot occur.
    return dict(result,status='RESEARCH_CONDITION_VERIFIED',paper_post_peak_condition_met=True,
                reason=None,remaining_gain_limit_c=.3,trend60_limit_c=-.3)
