"""Bounded direct NOAA/DWD temperature fields. No credentials or trading imports."""
from __future__ import annotations
import bz2
import hashlib
import json
import math
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

_REGULAR_GRID_POINTS = {}


def utc(value):
    d = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if d.tzinfo is None:
        raise ValueError('timezone required')
    return d.astimezone(timezone.utc)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_suffix(path.suffix + '.incoming')
    incoming.write_text(json.dumps(value, allow_nan=False, sort_keys=True) + '\n')
    incoming.replace(path)


class Fetcher:
    def __init__(self, plan):
        self.plan = plan
        self.bytes = self.requests = 0
        self.started = time.monotonic()

    def get(self, url, cap=8*1024*1024, byte_range=None):
        if self.requests >= self.plan['max_requests'] or time.monotonic()-self.started > self.plan['max_wall_seconds']:
            raise ValueError('request or wall budget exhausted')
        cap = min(cap, self.plan['max_download_bytes']-self.bytes)
        if cap <= 0:
            raise ValueError('download budget exhausted')
        headers = {'User-Agent': 'POLYMETEO-free-forecast-shadow/1.0'}
        if byte_range:
            headers['Range'] = f'bytes={byte_range[0]}-{byte_range[1]}'
        self.requests += 1
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=self.plan['request_timeout_seconds']) as response:
            if byte_range and (response.status != 206 or response.headers.get('Content-Range', '').split('/')[0] != f'bytes {byte_range[0]}-{byte_range[1]}'):
                raise ValueError('server did not honor exact byte range')
            data = response.read(cap+1)
            self.bytes += len(data)
            if len(data) > cap:
                raise ValueError('download size budget exceeded')
        if byte_range and len(data) != byte_range[1]-byte_range[0]+1:
            raise ValueError('truncated range')
        return data


def grib_bytes(data):
    if data.startswith(b'BZh'):
        decoder = bz2.BZ2Decompressor()
        data = decoder.decompress(data, max_length=64*1024*1024)
        if not decoder.eof:
            raise ValueError('decompression budget exceeded')
    if not data.startswith(b'GRIB') or len(data) < 20 or int.from_bytes(data[8:16], 'big') != len(data) or not data.endswith(b'7777'):
        raise ValueError('expected exactly one complete GRIB2 message')
    return data


def temperature_meta(handle, cycle, lead, ec):
    meta = {k: ec.codes_get(handle, k) for k in ['shortName', 'units', 'typeOfLevel', 'level', 'dataDate', 'dataTime', 'validityDate', 'validityTime', 'gridType', 'numberOfDataPoints']}
    valid = cycle + timedelta(hours=lead)
    if (meta['shortName'], meta['units'], meta['typeOfLevel'], meta['level']) != ('2t', 'K', 'heightAboveGround', 2):
        raise ValueError('wrong variable, units or vertical level')
    if (str(meta['dataDate']), int(meta['dataTime'])) != (cycle.strftime('%Y%m%d'), int(cycle.strftime('%H%M'))):
        raise ValueError('wrong forecast cycle')
    if (str(meta['validityDate']), int(meta['validityTime'])) != (valid.strftime('%Y%m%d'), int(valid.strftime('%H%M'))):
        raise ValueError('wrong forecast validity')
    return meta


def gfs_range(index):
    lines = index.decode().splitlines()
    matches = [i for i, line in enumerate(lines) if ':TMP:2 m above ground:' in line]
    if len(matches) != 1 or matches[0]+1 >= len(lines):
        raise ValueError('ambiguous GFS temperature index')
    i = matches[0]
    start, end = int(lines[i].split(':')[1]), int(lines[i+1].split(':')[1])-1
    if start < 0 or end < start or end-start+1 > 8*1024*1024:
        raise ValueError('invalid indexed field length')
    return start, end


def ecmwf_range(index, model, cycle, lead):
    rows = [json.loads(line) for line in index.decode().splitlines() if line.strip()]
    rows = [r for r in rows if r.get('param') == '2t' and r.get('levtype') == 'sfc'
            and r.get('type') == 'fc' and r.get('stream') == 'oper']
    if len(rows) != 1:
        raise ValueError('ambiguous ECMWF temperature index')
    row = rows[0]
    if (str(row.get('date')), int(row.get('time', -1)), int(row.get('step', -1)), row.get('class')) != (
            cycle.strftime('%Y%m%d'), int(cycle.strftime('%H%M')), lead, 'ai' if model == 'aifs' else 'od'):
        raise ValueError('ECMWF index identity mismatch')
    start, length = int(row['_offset']), int(row['_length'])
    if start < 0 or not 0 < length <= 8*1024*1024:
        raise ValueError('invalid ECMWF field range')
    return start, start+length-1


def icon_mapping(cycle, stations, fetcher, cache):
    import eccodes as ec
    import numpy as np
    key = digest(json.dumps(stations, sort_keys=True).encode())
    path = cache / ('icon_grid_'+key+'.json')
    if path.exists():
        return json.loads(path.read_text())
    arrays, sources, uuids = [], [], []
    for coordinate in ['clat', 'clon']:
        base = 'https://opendata.dwd.de/weather/nwp/icon/grib/00/'+coordinate+'/'
        listing = fetcher.get(base, 200000).decode()
        files = re.findall(r'href="([^"/]+_'+coordinate.upper()+r'\.grib2\.bz2)"', listing)
        if len(files) != 1:
            raise ValueError('ambiguous ICON coordinate file')
        url = base+files[0]
        raw = fetcher.get(url, 32*1024*1024)
        handle = ec.codes_new_from_message(grib_bytes(raw))
        try:
            values = ec.codes_get_values(handle)
            units = ec.codes_get(handle, 'units')
            if units in {'rad', 'radian', 'radians'}:
                values = np.degrees(values)
            elif units.lower() not in {'degree', 'degrees', 'degrees_north', 'degrees_east', 'degree n', 'degree e'}:
                raise ValueError('unknown coordinate units: '+units)
            if not np.isfinite(values).all():
                raise ValueError('invalid grid coordinates')
            uuids.append(ec.codes_get(handle, 'uuidOfHGrid'))
            arrays.append(values)
            sources.append({'url': url, 'sha256': digest(raw)})
        finally:
            ec.codes_release(handle)
    lat, lon = arrays
    if len(lat) != len(lon) or uuids[0] != uuids[1]:
        raise ValueError('coordinate grid mismatch')
    points = {}
    for s in stations:
        radians = np.pi/180
        a = np.sin((lat-s['lat'])*radians/2)**2 + np.cos(lat*radians)*math.cos(s['lat']*radians)*np.sin((lon-s['lon'])*radians/2)**2
        index = int(np.argmin(a))
        distance = 6371*2*math.asin(math.sqrt(min(1, max(0, float(a[index])))))
        if distance > 35:
            raise ValueError('station too far from ICON grid: '+s['icao'])
        points[s['icao']] = {'index': index, 'lat': float(lat[index]), 'lon': float(lon[index]), 'distance_km': distance}
    result = {'grid_uuid': uuids[0], 'point_count': len(lat), 'sources': sources, 'points': points}
    atomic_json(path, result)
    return result


def fetch_field(model, cycle, lead, stations, fetcher, mapping=None):
    import eccodes as ec
    if model in {'ifs', 'aifs'}:
        name = 'aifs-single' if model == 'aifs' else 'ifs'
        suffix = f'{cycle:%Y%m%d/%H}z/{name}/0p25/oper/{cycle:%Y%m%d%H}0000-{lead}h-oper-fc'
        attempts = []
        for base in ['https://data.ecmwf.int/forecasts/', 'https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com/']:
            url = base+suffix+'.grib2'
            try:
                index = fetcher.get(base+suffix+'.index', 1000000)
                raw = fetcher.get(url, byte_range=ecmwf_range(index, model, cycle, lead))
                break
            except Exception as exc:
                attempts.append(type(exc).__name__+': '+str(exc))
        else:
            raise ValueError('ECMWF and public mirror unavailable: '+'; '.join(attempts))
    elif model == 'gfs':
        url = f'https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.{cycle:%Y%m%d}/{cycle:%H}/atmos/gfs.t{cycle:%H}z.pgrb2.0p25.f{lead:03d}'
        index = fetcher.get(url+'.idx', 200000)
        raw = fetcher.get(url, byte_range=gfs_range(index))
    elif model in {'icon', 'icon_eu'}:
        prefix = 'icon_global_icosahedral' if model == 'icon' else 'icon-eu_europe_regular-lat-lon'
        family = 'icon' if model == 'icon' else 'icon-eu'
        url = f'https://opendata.dwd.de/weather/nwp/{family}/grib/{cycle:%H}/t_2m/{prefix}_single-level_{cycle:%Y%m%d%H}_{lead:03d}_T_2M.grib2.bz2'
        raw = fetcher.get(url)
    else:
        raise ValueError('unsupported direct model')
    handle = ec.codes_new_from_message(grib_bytes(raw))
    try:
        meta = temperature_meta(handle, cycle, lead, ec)
        values = None
        if model == 'icon':
            if mapping is None or meta['numberOfDataPoints'] != mapping['point_count'] or ec.codes_get(handle, 'uuidOfHGrid') != mapping['grid_uuid']:
                raise ValueError('ICON grid identity mismatch')
            values = ec.codes_get_values(handle)
        else:
            geometry = tuple(ec.codes_get(handle,k) for k in [
                'gridType','Ni','Nj','latitudeOfFirstGridPointInDegrees',
                'longitudeOfFirstGridPointInDegrees','latitudeOfLastGridPointInDegrees',
                'longitudeOfLastGridPointInDegrees','scanningMode'])
            scope = tuple((s['icao'],s['lat'],s['lon']) for s in stations)
            grid_key = model,geometry,scope
            if grid_key not in _REGULAR_GRID_POINTS:
                indexes = {}
                for s in stations:
                    if model == 'icon_eu' and not (29.5 <= s['lat'] <= 70.5 and -23.5 <= s['lon'] <= 62.5):
                        continue
                    n = ec.codes_grib_find_nearest(handle,s['lat'],s['lon'])[0]
                    indexes[s['icao']] = {'index':int(n['index']),'lat':float(n['lat']),
                        'lon':float(n['lon']),'distance_km':float(n['distance'])}
                _REGULAR_GRID_POINTS[grid_key] = indexes
            regular_points = _REGULAR_GRID_POINTS[grid_key]
            values = ec.codes_get_values(handle)
        points = {}
        for s in stations:
            if model == 'icon':
                p = mapping['points'][s['icao']]
                v = float(values[p['index']]); point = dict(p)
            else:
                if s['icao'] not in regular_points:
                    continue
                point = dict(regular_points[s['icao']])
                v = float(values[point['index']])
            if not math.isfinite(v) or not 170 < v < 340 or point['distance_km'] > 35:
                raise ValueError('invalid grid value or distance: '+s['icao'])
            point['temperature_c'] = round(v-273.15, 4)
            points[s['icao']] = point
        return {'model': model, 'cycle_utc': cycle.isoformat(), 'valid_at_utc': (cycle+timedelta(hours=lead)).isoformat(), 'received_at_utc': datetime.now(timezone.utc).isoformat(), 'url': url, 'payload_sha256': digest(raw), 'download_bytes': len(raw), 'metadata': meta, 'points': points}
    finally:
        ec.codes_release(handle)
