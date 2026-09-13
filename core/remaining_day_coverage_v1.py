"""Separate full-day and remaining-day coverage; never infer a settlement maximum."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import math

def utc(value):
 d=datetime.fromisoformat(value.replace('Z','+00:00'))
 if d.tzinfo is None:raise ValueError('timezone_required')
 return d.astimezone(timezone.utc)

def evaluate(curve, day, zone, cutoff, available, cycle, step_hours=1, max_cycle_hours=12):
 now=utc(cutoff);tz=ZoneInfo(zone);start=datetime.fromisoformat(day).replace(tzinfo=tz);end=(start+timedelta(days=1)).astimezone(timezone.utc);start=start.astimezone(timezone.utc)
 if step_hours<=0 or step_hours>6:raise ValueError('unsupported_step')
 flags=[]
 if utc(available)>now:flags.append('NOT_AVAILABLE_AT_CUTOFF')
 age=(now-utc(cycle)).total_seconds()/3600
 if not 0<=age<=max_cycle_hours:flags.append('CYCLE_STALE_OR_FUTURE')
 points={}
 for r in curve:
  t=utc(r['valid_at_utc']);v=float(r['temperature_c'])
  if not math.isfinite(v) or not -90<=v<=65:raise ValueError('invalid_temperature')
  if t in points and points[t]!=v:raise ValueError('conflicting_sample')
  if r.get('received_at_utc') and utc(r['received_at_utc'])>now:flags.append('SAMPLE_NOT_AVAILABLE_AT_CUTOFF')
  points[t]=v
 ts=sorted(t for t in points if start<=t<end)
 step=timedelta(hours=step_hours)
 def covers(a):
  if a>=end:return False
  relevant=sorted(t for t in points if a-step<=t<=end)
  before=[t for t in relevant if t<=a];after=[t for t in relevant if t>=end-step]
  if not before or not after:return False
  seq=[t for t in relevant if max(before)<=t<=min(after)]
  return all(b-a<=step for a,b in zip(seq,seq[1:]))
 remaining=covers(max(start,now));full=covers(start)
 if now>=end:flags.append('DAY_CLOSED')
 if not remaining:flags.append('REMAINING_WINDOW_INCOMPLETE')
 return dict(full_day_covered=full,remaining_day_covered=remaining,usable_for_remaining_day=not flags,issues=sorted(set(flags)),sample_step_hours=step_hours,coarse_peak_risk=step_hours>1,cycle_age_hours=round(age,3),samples=len(ts),coverage_start_utc=ts[0].isoformat() if ts else None,coverage_end_utc=ts[-1].isoformat() if ts else None,official_maximum_proven=False)
