"""Small causal station correction, isolated from production probability gates."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
import math
import statistics


def timestamp(value):
    d=datetime.fromisoformat(str(value).replace('Z','+00:00'))
    if d.tzinfo is None:raise ValueError('timezone required')
    return d.astimezone(timezone.utc)


def fit(history, station, local_hour, truth_family, cutoff, target_day):
    cutoff=timestamp(cutoff)
    rows=[]
    for r in history:
        if r['local_hour']!=local_hour or r['truth_family']!=truth_family or r['day']>=target_day:continue
        if not r.get('truth_available'):continue
        available=timestamp(r['truth_available'])
        if available>=cutoff or available<cutoff-timedelta(days=45):continue
        if timestamp(r['cutoff_utc'])>=cutoff:continue
        if not all(math.isfinite(float(r[k])) for k in ['actual','baseline']):continue
        rows.append(r)
    # One example per station/date/hour, including the global pool.
    if len({(r['station'],r['day'],r['local_hour']) for r in rows})!=len(rows):
        raise ValueError('duplicate training station-day')
    pool=[r['actual']-r['baseline'] for r in rows]
    station_errors=[r['actual']-r['baseline'] for r in rows if r['station']==station]
    pool_dates=len({r['day'] for r in rows})
    if len(pool)<20 or pool_dates<5:
        return {'status':'insufficient_history','bias_c':0.0,'sigma_c':None,'station_days':len(station_errors),'pool_rows':len(pool),'pool_dates':pool_dates,'truth_family':truth_family,'local_hour':local_hour,'as_of_utc':cutoff.isoformat()}
    global_bias=statistics.mean(pool)
    # Ten global pseudo-observations prevent a handful of station days dominating.
    bias=(sum(station_errors)+10*global_bias)/(len(station_errors)+10)
    residuals=station_errors if len(station_errors)>=10 else pool
    sigma=max(0.75,statistics.pstdev(residuals))
    return {'status':'fitted_shadow','bias_c':bias,'sigma_c':sigma,'station_days':len(station_errors),'pool_rows':len(pool),'pool_dates':pool_dates,'truth_family':truth_family,'local_hour':local_hour,'as_of_utc':cutoff.isoformat(),'latest_label_available_at_utc':max(r['truth_available'] for r in rows)}


def predict(values, calibration):
    if set(values)!={'ifs','aifs'} or not all(math.isfinite(float(v)) for v in values.values()):
        raise ValueError('finite matched IFS+AIFS pair required')
    raw=(values['ifs']+values['aifs'])/2
    return {'baseline_mean_c':raw,'corrected_mean_c':raw+calibration['bias_c'],'sigma_c':calibration['sigma_c'],'status':calibration['status'],'distribution_status':'gaussian_shadow_not_market_calibrated','decision_influence':False}


def celsius_bins(mean, sigma):
    """Generic Celsius diagnostic bins with tails; not a market rule adapter."""
    if not math.isfinite(mean) or sigma is None or not math.isfinite(sigma) or sigma<=0:
        raise ValueError('invalid distribution')
    cdf=lambda x:0.5*(1+math.erf((x-mean)/(sigma*math.sqrt(2))))
    out={'below_-90':cdf(-90.5)}
    for k in range(-90,71):out[str(k)]=max(0.,cdf(k+.5)-cdf(k-.5))
    out['above_70']=1-cdf(70.5)
    return out
