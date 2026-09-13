"""Causal weather fields for remaining-heating research, never settlement truth."""
from datetime import datetime, timedelta
import math
import re

FIELDS = ('temperature_c', 'dewpoint_c', 'wind_speed_knots', 'wind_direction_deg',
          'cloud_cover_category', 'phenomena', 'cloud_layers', 'relative_humidity_pct', 'rainfall_last_hour_mm')


def clock(value):
    try:
        t = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return t if t.tzinfo is not None else None
    except (ValueError, TypeError):
        return None


def normalize(current, legacy, station, as_of, max_age_seconds=1800, additional=None):
    """Never transfer the fresh temperature clock to older contextual values."""
    now = clock(as_of)
    current = current or {}
    legacy = legacy or {}
    legacy_row = dict(legacy, temperature_c=legacy.get('current_temp_c'),
                      received_at_utc=legacy.get('source_first_seen_at_utc'))
    candidates = [current, legacy_row] + (additional if isinstance(additional,list) else [additional] if additional else [])
    fields = {}
    for name in FIELDS:
        choices = []
        field_candidates = [current] if name == 'temperature_c' and current.get('source_observation_id') else candidates
        for row in field_candidates:
            observed, received = clock(row.get('observation_utc')), clock(row.get('received_at_utc'))
            value = row.get(name)
            if value is None:
                continue
            status = 'FRESH'
            if row.get('station') != station:
                status = 'STATION_MISMATCH'
            elif now is None or observed is None or received is None or not observed <= received <= now:
                status = 'CLOCK_UNPROVEN'
            elif (now-observed).total_seconds() > max_age_seconds:
                status = 'STALE'
            if name in (*FIELDS[:4], 'relative_humidity_pct', 'rainfall_last_hour_mm') and (isinstance(value, bool) or not isinstance(value, (int,float)) or not math.isfinite(value)):
                status = 'INVALID_VALUE'
            if name in ('phenomena', 'cloud_layers') and not isinstance(value, list):
                status = 'INVALID_VALUE'
            choices.append(dict(value=value, status=status, source=row.get('source'), station=row.get('station'),
                                source_observation_id=row.get('source_observation_id'),
                                observed_at_utc=row.get('observation_utc'), received_at_utc=row.get('received_at_utc'),
                                age_seconds=(now-observed).total_seconds() if now and observed else None))
        valid = [r for r in choices if r['status']=='FRESH']
        selected = max(valid or choices, key=lambda r: clock(r['observed_at_utc']).timestamp() if clock(r['observed_at_utc']) else -1, default=None)
        fields[name] = selected or dict(value=None, status='MISSING')
    usable = {name: row['value'] if row['status']=='FRESH' else None for name,row in fields.items()}
    return dict(schema_version='heating_weather_inputs_v1', evaluated_at_utc=as_of,
                station=station, max_age_seconds=max_age_seconds, fields=fields, usable_values=usable,
                weather_context_ready=all(fields[k]['status']=='FRESH' for k in ('temperature_c','wind_speed_knots','cloud_cover_category','phenomena')),
                decision_influence=False, settlement_authority=False)


def metar_fields(metar):
    """Keep measured report fields together; missing phenomena is not dry weather."""
    return dict(dewpoint_c=metar.get('dewpoint_c'), wind_speed_knots=metar.get('wind_speed_knots',metar.get('wind_kt')),
                wind_direction_deg=_direction(metar.get('wind_direction_deg',metar.get('wind_dir'))),
                cloud_cover_category=metar.get('cloud_cover_category'), phenomena=metar.get('phenomena'),
                cloud_layers=metar.get('sky',metar.get('cloud_layers')), relative_humidity_pct=metar.get('relative_humidity_pct'))


def _direction(v):
    try:
        n=float(v)
        return n if math.isfinite(n) and 0 <= n <= 360 else None
    except (TypeError,ValueError):
        return None


def metar_observation_clock(metar, station, received):
    """Use the timestamp inside the station report, not rounded display hours."""
    raw = metar.get('_source_raw') or metar.get('raw')
    if not raw:
        return clock(metar.get('obs_dt'))
    match = re.search(r'(?:^|\s)([A-Z0-9]{4}) (\d{2})(\d{2})(\d{2})Z(?:\s|$)', raw)
    if not match or match[1] != station or received is None:
        return None
    day,hour,minute = map(int,match.group(2,3,4))
    candidates=[]
    for offset in (-1,0,1):
        try:
            candidate=(received+timedelta(days=offset)).replace(hour=hour,minute=minute,second=0,microsecond=0)
        except ValueError:
            continue
        if candidate.day==day and candidate<=received and (received-candidate).total_seconds()<=86400:
            candidates.append(candidate)
    return max(candidates,default=None)


def active_city_health(events, as_of, scope=None):
    from zoneinfo import ZoneInfo
    zones={'WSSS':'Asia/Singapore','EFHK':'Europe/Helsinki','EHAM':'Europe/Amsterdam','LTFM':'Europe/Istanbul','HKO':'Asia/Hong_Kong','KAUS':'America/Chicago','KHOU':'America/Chicago','KORD':'America/Chicago','KSEA':'America/Los_Angeles','KATL':'America/New_York'}
    if scope is not None:
        from core.paper_cohort_scope_v2 import validate, ZONES
        zones={station:ZONES[station] for station in validate(scope)}
    now=clock(as_of);rows=[]
    for station,zone in zones.items():
        day=now.astimezone(ZoneInfo(zone)).date().isoformat() if now else None
        matches=[e for e in events if e.get('icao')==station and e.get('local_date')==day]
        if len(matches)!=1:
            rows.append(dict(station=station,local_date=day,status='CURRENT_DAY_EVENT_MISSING_OR_DUPLICATE'));continue
        e=matches[0];h=e.get('weather',{}).get('heating_inputs') or {};fields={}
        for name in FIELDS:
            r=h.get('fields',{}).get(name,{})
            status=r.get('status','MISSING');obs=clock(r.get('observed_at_utc'))
            if status=='FRESH' and (not obs or not now or (now-obs).total_seconds()>h.get('max_age_seconds',1800)):status='STALE'
            fields[name]=status
        rows.append(dict(station=station,local_date=day,status='CHECKED',temperature_ready=fields['temperature_c']=='FRESH',weather_context_ready=all(fields[k]=='FRESH' for k in ('temperature_c','wind_speed_knots','cloud_cover_category','phenomena')),fields=fields,final_bucket_probability_status=e.get('final_bucket_probabilities',{}).get('status','MISSING'),probability_target='FINAL_BUCKET',decision_influence=False))
    return dict(schema_version='active_ten_city_heating_health_v1',evaluated_at_utc=as_of,rows=rows,decision_influence=False)


def configured_city_health(events, as_of):
    """Report the configured paper cohort; invalid policy is explicit, never a legacy fallback."""
    from core.paper_city_scope_v1 import load_policy
    try:
        return active_city_health(events, as_of, load_policy())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return dict(schema_version='active_paper_city_heating_health_v2',
                    evaluated_at_utc=as_of,rows=[],status='SCOPE_UNAVAILABLE',
                    error_type=type(exc).__name__,decision_influence=False)
