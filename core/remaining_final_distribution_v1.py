"""Shadow sensitivity model for final maximum, never a trading override.

Uncertainty is supplied explicitly, not fitted to selected winning/losing cases.
The floor is an explicit assumption until source authority is proven externally.
"""
import math


def finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def build(*, buckets, achieved_max_c, future_peaks_c, residual_std_c):
    """Push forward a Gaussian mixture by max(achieved, future).

    Buckets are in Celsius, half-open, exhaustive, including native F boundaries.
    The atom at the achieved maximum belongs to its bucket, not a hotter bucket.
    No upper truncation: reheating remains possible even after observed cooling.
    """
    out=dict(schema_version='remaining_final_distribution_v1', status='UNAVAILABLE',
             decision_influence=False, calibration_validated=False,
             settlement_floor_authority='ASSUMED_FOR_SENSITIVITY_ONLY', rows=[])
    def bad(reason):return out | {'reason':reason}
    if not finite(achieved_max_c) or not finite(residual_std_c) or residual_std_c<=0:
        return bad('INVALID_MAXIMUM_OR_UNCERTAINTY')
    if not future_peaks_c or any(not finite(v) for v in future_peaks_c):
        return bad('FUTURE_PEAKS_MISSING_OR_INVALID')
    if not buckets:return bad('BUCKETS_MISSING')
    labels=set();previous=None
    for i,b in enumerate(buckets):
        low=b.get('interval_c',{}).get('low');high=b.get('interval_c',{}).get('high')
        label=b.get('bucket_label')
        if label is None or label in labels:return bad('BUCKET_IDENTITY_INVALID')
        labels.add(label)
        if ((low is not None and not finite(low)) or (high is not None and not finite(high))
            or (i==0 and low is not None) or (i>0 and (low is None or low!=previous))
            or (i<len(buckets)-1 and high is None) or (i==len(buckets)-1 and high is not None)
            or (low is not None and high is not None and low>=high)):
            return bad('BUCKET_TOPOLOGY_INVALID')
        previous=high
    def cdf_lt(x):
        if x is None:return 1.
        if x<=achieved_max_c:return 0.
        return sum(.5*math.erfc(-(x-m)/(residual_std_c*math.sqrt(2))) for m in future_peaks_c)/len(future_peaks_c)
    rows=[]
    for b in buckets:
        low=b['interval_c']['low'];high=b['interval_c']['high']
        p=max(0.,min(1.,cdf_lt(high)-(0. if low is None else cdf_lt(low))))
        rows.append(dict(bucket_label=b['bucket_label'],interval_c=b['interval_c'],yes_probability=p,no_probability=1-p))
    return out | dict(status='SHADOW_SENSITIVITY_ONLY', rows=rows,
                      achieved_max_c=achieved_max_c,future_peaks_c=list(future_peaks_c),
                      residual_std_c=residual_std_c, probability_mass=sum(r['yes_probability'] for r in rows))


def evaluate_event(event, context, *, as_of, residual_std_c):
    """Evaluate either side's weather independently of NO admission conditions."""
    from core.remaining_heating_state_v1 import evaluate, clock
    missing=dict(status='UNAVAILABLE',decision_influence=False,rows=[])
    if not isinstance(context,dict) or context.get('status')!='EVIDENCE_LOADED':
        return missing | {'reason':'CONTEXT_MISSING'}
    for a,b in [('station','icao'),('local_date','local_date'),('event_slug','event_slug')]:
        if not event.get(b) or context.get(a)!=event[b]:return missing | {'reason':'CONTEXT_IDENTITY_MISMATCH'}
    now=clock(as_of);published=clock(context.get('source_report_generated_at'))
    if not now or not published or published>now:return missing | {'reason':'CONTEXT_CLOCK_INVALID'}
    forecasts=context.get('forecasts') or []
    if sorted(f.get('model','') for f in forecasts)!=['gfs','icon']:
        return missing | {'reason':'TWO_DISTINCT_CURVES_REQUIRED'}
    diagnostics=[evaluate(event,context.get('history') or [],as_of,f) for f in forecasts]
    if any(d.get('status')!='AVAILABLE_RESEARCH' for d in diagnostics):
        return missing | {'reason':'REMAINING_CURVE_UNAVAILABLE','diagnostics':diagnostics}
    result=build(buckets=(event.get('final_bucket_probabilities') or {}).get('rows',[]),
                 achieved_max_c=(event.get('weather') or {}).get('running_daily_max_c'),
                 future_peaks_c=[d['bias_adjusted_future_peak_c'] for d in diagnostics],
                 residual_std_c=residual_std_c)
    return result | {'station':event['icao'],'local_date':event['local_date'],'as_of':as_of,'diagnostics':diagnostics}


def replay_diagnostics(*, buckets, achieved_max_c, diagnostics, residual_std_c):
    """Explicitly unvalidated archive bridge for both recorded diagnostic schemas.

    This does not grant source authority or validate clocks: the archive caller
    must prove those. Missing peaks never become a zero remaining-gain estimate.
    """
    missing=dict(status='UNAVAILABLE', decision_influence=False,
                 calibration_validated=False, rows=[])
    if len(diagnostics)!=2 or sorted(d.get('model','') for d in diagnostics)!=['gfs','icon']:
        return missing | {'reason':'TWO_DISTINCT_MODELS_REQUIRED'}
    peaks=[];fields=[]
    for model in diagnostics:
        d=model.get('diagnostic') or {}
        key=('bias_adjusted_future_peak_c' if 'bias_adjusted_future_peak_c' in d
             else 'remaining_temperature_estimate_c')
        if d.get('status')!='AVAILABLE_RESEARCH' or not finite(d.get(key)):
            return missing | {'reason':'FUTURE_PEAK_UNAVAILABLE'}
        peaks.append(d[key]);fields.append(key)
    return build(buckets=buckets, achieved_max_c=achieved_max_c,
                 future_peaks_c=peaks, residual_std_c=residual_std_c) | {
                     'diagnostic_input_fields':fields,'archive_clock_validation':'CALLER_REQUIRED'}
