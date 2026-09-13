"""Narrow research guard: never reinterpret a rejected prior-day observation."""
def check_floor(value, *, source, station, day, evidence):
    if (source == 'accumulated_noaa_metar'
        and evidence.get('station') == station
        and evidence.get('local_date') == day
        and evidence.get('status') == 'NO_EVIDENCE'
        and evidence.get('reason') == 'aviation_observation_local_date_mismatch'
        and evidence.get('observation_local_date') not in (None, day)
        and evidence.get('retained_station_day_high_water_c') is None
        and value is not None
        and value == evidence.get('source_reported_running_daily_max_c')):
        return {'floor_c': None, 'status': 'REJECTED_PREVIOUS_LOCAL_DAY', 'original_floor_c': value}
    return {'floor_c': value, 'status': 'UNCHANGED_NOT_AUTHORITY_VALIDATION', 'original_floor_c': value}
