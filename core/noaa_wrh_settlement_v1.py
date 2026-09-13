"""NOAA WRH Temp-table semantics; no trading or I/O.

Table selection and Math.round mirror weather.gov/source/wrh/timeseries/
obs.js?v202601121730 (table branch, not the chart branch).
"""
from datetime import date, datetime, time, timedelta, timezone
import math
from zoneinfo import ZoneInfo

VERSION = 'noaa_wrh_temp_table_v1_20260909'


def contract_policy(request):
    authority = request.get('event_source_authority') or {}
    text = ' '.join(str(authority.get('rule_excerpt') or '').lower().split())
    unit = str(request.get('market_temperature_unit') or '').upper()
    station = str(request['station']).upper()
    if (authority.get('status') != 'PROVEN' or authority.get('provider') != 'NOAA_WRH'
        or authority.get('station') != station or authority.get('local_date') != request['market_date']
        or authority.get('market_unit') != unit or unit not in {'C', 'F'}):
        raise ValueError('noaa_exact_event_rule_missing')
    if not all(x in text for x in ('highest reading', 'temp', 'first data point for the following date',
                                   '11:59 pm et', 'day following the observation date',
                                   'whole degrees', 'after which any alterations will not be considered')):
        raise ValueError('noaa_event_finalization_rule_unsupported')
    zone = ZoneInfo(request.get('station_timezone') or authority.get('station_timezone') or '')
    day = date.fromisoformat(request['market_date'])
    start = datetime.combine(day, time.min, zone)
    next_day = datetime.combine(day + timedelta(days=1), time.min, zone)
    # Include the complete following local day, not just UTC midnight.
    end = datetime.combine(day + timedelta(days=2), time.min, zone) - timedelta(minutes=1)
    deadline = datetime.combine(day + timedelta(days=1), time(23,59), ZoneInfo('America/New_York'))
    return dict(version=VERSION, unit=unit, station=station, zone=zone, day=day,
                hourly='show hourly data' in text,
                fallback='weather underground daily observations table will be used' in text,
                deadline=deadline, start=start.astimezone(timezone.utc), end=end.astimezone(timezone.utc),
                next_day=next_day)


def utc_time(value):
    parsed = datetime.fromisoformat(str(value).replace('Z','+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('timestamp_timezone_missing')
    return parsed.astimezone(timezone.utc)


def hourly_row(row, i, stamp, station, *, requested_hours):
    obs = row['OBSERVATIONS']
    network = row.get('SHORTNAME')
    def item(key):
        values = obs.get(key) or []
        return values[i] if i < len(values) else None
    if network in {'ASOS/AWOS', 'GLOBAL-METAR'}:
        if 'sea_level_pressure_set_1' in obs:
            if item('sea_level_pressure_set_1') is not None:
                return True
            metar = item('metar_set_1')
            return isinstance(metar, str) and metar.upper().startswith(station)
        return 51 <= stamp.minute <= 59
    if not network:
        raise ValueError('noaa_hourly_network_missing')
    return stamp.minute <= 4 or stamp.minute >= 56 or requested_hours >= len(obs['date_time']) - 1


def select_table(raw, policy, collected_at):
    if (raw.get('SUMMARY') or {}).get('RESPONSE_CODE') != 1:
        raise ValueError('noaa_api_success_unproven')
    rows = raw.get('STATION')
    if not isinstance(rows, list) or len(rows) != 1 or rows[0].get('STID','').upper() != policy['station']:
        raise ValueError('noaa_station_identity_unproven')
    row = rows[0]
    if row.get('TIMEZONE') != str(policy['zone']):
        raise ValueError('noaa_station_timezone_mismatch')
    expected = 'Fahrenheit' if policy['unit'] == 'F' else 'Celsius'
    obs = row.get('OBSERVATIONS') or {}
    times, temps = obs.get('date_time', []), obs.get('air_temp_set_1', [])
    if not isinstance(times, list) or not isinstance(temps, list) or len(times) != len(temps):
        raise ValueError('noaa_observation_arrays_incomplete')
    returned_unit = (raw.get('UNITS') or {}).get('air_temp')
    # A successful empty response has only position/elevation units. There
    # is no temperature to interpret; it is not a Fahrenheit/Celsius mismatch.
    if returned_unit != expected and (returned_unit is not None or times or temps):
        raise ValueError('noaa_response_temperature_unit_mismatch')
    for key in ('sea_level_pressure_set_1', 'metar_set_1'):
        if key in obs and (not isinstance(obs[key],list) or len(obs[key]) != len(times)):
            raise ValueError('noaa_hourly_metadata_incomplete')
    now = utc_time(collected_at)
    selected, following = [], []
    hours = (policy['end'] - policy['start']).total_seconds()/3600 + 1/60
    for i, (raw_time, temp) in enumerate(zip(times,temps)):
        stamp = utc_time(raw_time)
        if stamp > now or stamp < policy['start'] or stamp > policy['end'] + timedelta(seconds=59):
            continue
        local = stamp.astimezone(policy['zone'])
        if temp is None:
            continue
        if isinstance(temp,bool) or not isinstance(temp,(float,int)) or not math.isfinite(temp):
            raise ValueError('noaa_invalid_temperature')
        if policy['hourly'] and not hourly_row(row,i,local,policy['station'],requested_hours=hours):
            continue
        value = math.floor(temp + .5)  # NOAA JS Math.round, including negative half-degrees.
        if local.date() == policy['day']:
            selected.append((stamp,local,value))
        elif local.date() == policy['day'] + timedelta(days=1):
            following.append(stamp)
    selected.sort(); following.sort()
    maximum = max((v for _,_,v in selected),default=None)
    peak = next((local for _,local,v in selected if v == maximum),None)
    return dict(values=selected, maximum=maximum, peak=peak,
                first_next_day=following[0] if following else None,
                raw_count=len(times), selected_count=len(selected))
