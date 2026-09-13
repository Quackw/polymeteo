"""Explicit target semantics; source differences are never physical warming labels."""
from datetime import datetime


def derive(row):
    target=row.get('target');temp=row.get('features',{}).get('temperature_c')
    result=dict(physical_remaining_heating_c=None,physical_peak_time=None,
        physical_target_status='SAME_SOURCE_COMPLETE_OBSERVATION_SERIES_REQUIRED',
        source_final_minus_current_c=None,source_peak_at_utc=None,source_peak_after_cutoff=None,
        target_available_at_utc=None)
    if not target:return result
    clocks=[target.get('known_at'),target.get('archived_received_at_utc')]
    if not all(clocks):return result
    try:
        parsed=[datetime.fromisoformat(x.replace('Z','+00:00')) for x in clocks]
        cutoff=datetime.fromisoformat(row['cutoff'].replace('Z','+00:00'))
        if not all(t.tzinfo for t in parsed+[cutoff]):return result
        result['target_available_at_utc']=max(parsed).isoformat()
        # Explicit signed diagnostic; observation and resolving source may differ.
        if isinstance(temp,(int,float)) and not isinstance(temp,bool):
            result['source_final_minus_current_c']=target['value_c']-temp
        peak=target.get('first_max_observed_at')
        if peak:
            p=datetime.fromisoformat(peak.replace('Z','+00:00'))
            from zoneinfo import ZoneInfo
            from work.record_ten_city_weather_validation_v2 import ZONES
            if p.tzinfo and p.astimezone(ZoneInfo(ZONES[row['station']])).date().isoformat()==row['day'] and p<=max(parsed):
                result['source_peak_at_utc']=p.isoformat();result['source_peak_after_cutoff']=p>cutoff
    except (ValueError,KeyError,TypeError):pass
    return result
