"""Validate the collector's exact high-water identity before forwarding it."""
import hashlib
import math
from datetime import datetime
from zoneinfo import ZoneInfo


def bind(row, *, station, day, timezone, cutoff):
    try:
        def clock(x):
            t=datetime.fromisoformat(x.replace('Z','+00:00'))
            if t.tzinfo is None: raise ValueError('naive')
            return t
        value=row['day_max_source_temp_c'];source=row['day_max_source']
        observed=clock(row['day_max_observation_utc']);received=clock(row['day_max_first_seen_at_utc'])
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):raise ValueError('temperature')
        if row['station']!=station or row['local_date']!=day:raise ValueError('identity')
        if observed.astimezone(ZoneInfo(timezone)).date().isoformat()!=day:raise ValueError('day')
        if not observed<=received<=clock(cutoff):raise ValueError('clocks')
        digest=hashlib.sha256('|'.join((station.upper(),source,observed.isoformat(),format(value,'.6f'))).encode()).hexdigest()
        if digest!=row['day_max_source_observation_id']:raise ValueError('hash')
        if row.get('day_max_first_seen_status')!='PROVEN':raise ValueError('receipt')
        return dict(status='PROVEN',temperature_c=value,source=source,observed_at=observed.isoformat(),received_at=received.isoformat(),observation_id=digest,station=station,local_date=day)
    except (KeyError,ValueError,TypeError,AttributeError):
        return dict(status='NO_EVIDENCE',reason='official_observation_binding_invalid')
