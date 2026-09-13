"""Scores recorded forecasts against same-source sampled observations, not settlement."""
from datetime import datetime,timedelta,time,timezone
from zoneinfo import ZoneInfo
from bisect import bisect_left
from core.remaining_heating_state_v1 import clock,number,ZONES

POLICY = 'sampled_heating_score_v2_wait_states'

def temperature_at(curve,at):
    pts={clock(x['valid_at_utc']):x['temperature_c'] for x in curve}
    lo=at.replace(minute=0,second=0,microsecond=0)
    if at==lo:return pts[lo]
    return pts[lo]+(pts[lo+timedelta(hours=1)]-pts[lo])*(at-lo).total_seconds()/3600

def score(pred, observations, curve, as_of):
    now=clock(as_of);cut=clock(pred['cutoff']);obs=pred['observation'];st=pred['station'];day=pred['day']
    end=datetime.combine(datetime.fromisoformat(day).date()+timedelta(days=1),time(),ZoneInfo(ZONES[st])).astimezone(timezone.utc)
    out={'checkpoint':{'status':'PENDING'},'remainder':{'status':'PENDING_DAY_END'},'settlement_scored':False}
    if not now or now<cut:return out
    # Every label retains its own receipt, station and provider. Revisions conflict,
    # never last-write-wins. Future receipts are unavailable even as labels today.
    bytime={};other_series={}
    for o in observations:
        at=clock(o.get('observed_at_utc'));rec=clock(o.get('received_at_utc'))
        if o.get('station')!=st or not at or not rec or not at<=rec<=now or not number(o.get('temperature_c')):continue
        if at.astimezone(ZoneInfo(ZONES[st])).date().isoformat()!=day:continue
        if o.get('source')!=obs['source']:
            other_series.setdefault(o.get('source'),set()).add(at);continue
        bytime.setdefault(at,set()).add(o['temperature_c'])
    anchor_versions=bytime.get(clock(obs['observed_at_utc']),{obs['temperature_c']})
    if anchor_versions!={obs['temperature_c']}:
        return dict(checkpoint={'status':'ANCHOR_REVISION_CONFLICT'},remainder={'status':'ANCHOR_REVISION_CONFLICT'},settlement_scored=False)
    target=cut+timedelta(minutes=30);times=sorted(t for t in bytime if cut<t<end)
    j=bisect_left(times,target)
    if target>=end:out['checkpoint']={'status':'CROSSES_LOCAL_DAY'}
    elif j<len(times) and times[j]<=target+timedelta(minutes=10):
        t=times[j]
        if len(bytime[t])!=1:out['checkpoint']={'status':'LABEL_REVISION_CONFLICT'}
        else:
            actual=next(iter(bytime[t]));baseline=obs['temperature_c']
            try:forecast=baseline+temperature_at(curve,t)-temperature_at(curve,clock(obs['observed_at_utc']))
            except (KeyError,TypeError):out['checkpoint']={'status':'FORECAST_COVERAGE_MISSING'}
            else:out['checkpoint']=dict(status='SCORED_SAMPLED_CHECKPOINT',label_time=t.isoformat(),actual_horizon_minutes=(t-cut).total_seconds()/60,actual_c=actual,predicted_c=forecast,baseline_c=baseline,error_c=forecast-actual,absolute_error_c=abs(forecast-actual),baseline_absolute_error_c=abs(baseline-actual))
    elif now>=target+timedelta(minutes=10):
        window_end=target+timedelta(minutes=10)
        deadline=window_end+timedelta(minutes=30)
        latest=max(bytime,default=None)
        other=sorted(str(source) for source,ts in other_series.items() if any(target<=t<=window_end for t in ts))
        detail=dict(window_start_utc=target.isoformat(),window_end_utc=window_end.isoformat(),
                    delivery_wait_until_utc=deadline.isoformat(),last_same_source_observation_utc=latest.isoformat() if latest else None,
                    other_sources_in_window=other,label_delivery_grace_minutes=30)
        if (latest is None or latest<window_end) and now<deadline:
            out['checkpoint']=dict(status='PENDING_SOURCE_PROGRESS',reason='EXPECTED_SERIES_HAS_NOT_REACHED_WINDOW_END',**detail)
        else:
            cause='OTHER_SOURCE_ONLY_IN_WINDOW' if other else 'NO_ARCHIVED_SAMPLE_IN_WINDOW' if latest and latest>=window_end else 'EXPECTED_SERIES_NOT_ADVANCED_BY_DEADLINE'
            out['checkpoint']=dict(status='LABEL_COVERAGE_GAP',reason=cause,**detail)

    # Score only the sampled remainder of a completed day, with explicit gaps.
    # This does not claim a continuous-time maximum or an official market outcome.
    if now<end+timedelta(minutes=30):return out
    if any(len(bytime[t])!=1 for t in times):out['remainder']={'status':'LABEL_REVISION_CONFLICT'};return out
    gaps=[(b-a).total_seconds()/60 for a,b in zip([cut]+times,times+[end])]
    if len(times)<2 or not gaps or max(gaps)>65 or (end-times[-1]).total_seconds()>1800:
        out['remainder']={'status':'LABEL_COVERAGE_GAP','distinct_future_observations':len(times),'max_gap_minutes':max(gaps) if gaps else None};return out
    anchor=obs['temperature_c'];values=[(t,next(iter(bytime[t]))) for t in times];at,peak=max(values,key=lambda x:(x[1],-x[0].timestamp()))
    gain=max(0.,peak-anchor);predicted=pred['remaining_heating_c']
    out['remainder']=dict(status='SCORED_SAMPLED_REMAINDER',actual_gain_c=gain,predicted_gain_c=predicted,error_c=predicted-gain,absolute_error_c=abs(predicted-gain),baseline_absolute_error_c=gain,distinct_future_observations=len(times),max_gap_minutes=max(gaps),sampled_future_max_c=peak,includes_current_anchor=True)
    if peak>anchor:
        predicted_at=clock(pred.get('predicted_peak_at_utc'))
        out['remainder']['sampled_peak_at_utc']=at.isoformat()
        if predicted_at:out['remainder']['sampled_peak_timing_error_minutes']=(predicted_at-at).total_seconds()/60
    return out
