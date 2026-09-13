#!/usr/bin/env python3
"""Bounded explicit GET probes. Run on collector; never print credentials."""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path('/opt/polymeteo_releases/current')
sys.path.insert(0, str(ROOT))
import project_config as config


def station_config(station):
    tree = ast.parse((ROOT / 'polymeteo_unified.py').read_text())
    roster = next(n.value for n in tree.body if isinstance(n, ast.Assign)
                  and any(isinstance(t, ast.Name) and t.id == 'STATIONS' for t in n.targets))
    node = next(v for k, v in zip(roster.keys, roster.values) if ast.literal_eval(k) == station)
    result = {}
    for k, v in zip(node.keys, node.values):
        name = ast.literal_eval(k)
        if name not in {'pws_id', 'pws_api_key', 'lat', 'lon', 'metar_url', 'avwx_url'}:
            continue
        result[name] = getattr(config, v.id, '') if isinstance(v, ast.Name) else ast.literal_eval(v)
    return result


def probe(name, url, headers=None):
    start = time.monotonic()
    parts = urllib.parse.urlsplit(url)
    result = {'source': name, 'endpoint': parts.netloc + parts.path,
              'checked_at_utc': datetime.now(timezone.utc).isoformat()}
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Polymeteo-source-audit/2.0', **(headers or {})})
        try:
            response = urllib.request.urlopen(req, timeout=12)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            raw = response.read(2 * 1024 * 1024 + 1)
            result.update(http_status=response.status, bytes=len(raw), content_type=response.headers.get('Content-Type'))
        if len(raw) > 2 * 1024 * 1024:
            result['semantic_status'] = 'response_exceeds_probe_bound'
            return result
        result['payload_sha256'] = hashlib.sha256(raw).hexdigest()
        try:
            data = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            result['semantic_status'] = 'text_response'
            if name.startswith('NOAA_'):
                lines = raw.decode(errors='replace').splitlines()
                result['observation_text'] = '\n'.join(lines[:2])[:300]
            return result
        if isinstance(data, dict):
            result['response_keys'] = sorted(data)
            result['provider_error'] = {k: data[k] for k in ['error', 'errors', 'reason', 'message'] if k in data}
            for secret in [config.WU_API_KEY, config.WU_HISTORY_API_KEY, config.CHECKWX_API_KEY]:
                if secret:
                    result['provider_error'] = json.loads(json.dumps(result['provider_error']).replace(secret, '<redacted>'))
            rows = data.get('observations', data.get('data', []))
            if not rows and isinstance(data.get('observation'), dict):
                rows = [data['observation']]
            if 'current' in data or 'daily' in data:
                result['weather'] = {k: data[k] for k in ['latitude', 'longitude', 'timezone', 'current', 'daily'] if k in data}
            if isinstance(data.get('hourly'), dict):
                hours = data['hourly'].get('time', [])
                result['hourly_summary'] = {}
                for key, values in data['hourly'].items():
                    if key == 'time' or not isinstance(values, list):
                        continue
                    valid = [(hours[i], v) for i, v in enumerate(values) if i < len(hours) and v is not None]
                    result['hourly_summary'][key] = {'non_null': len(valid), 'last_non_null': valid[-1] if valid else None}
        else:
            rows = data if isinstance(data, list) else []
        result['rows'] = len(rows) if isinstance(rows, list) else None
        result['observations'] = [{k: row[k] for k in ['icaoId', 'icao', 'obs_id', 'obs_name', 'stationID', 'country',
            'lat', 'lon', 'temp', 'valid_time_gmt', 'obsTime', 'obsTimeUtc', 'observed', 'rawOb', 'raw_text', 'metric'] if k in row}
            for row in (rows[:8] if isinstance(rows, list) else []) if isinstance(row, dict)]
        result['semantic_status'] = 'parsed_json_requires_content_check'
    except Exception as exc:
        result.update(error_type=type(exc).__name__, semantic_status='transport_failed')
    finally:
        result['duration_ms'] = round((time.monotonic() - start) * 1000)
    return result


if __name__ == '__main__':
    cfg = station_config('EGLC')
    jobs = [
        ('AviationWeather_METAR', 'https://aviationweather.gov/api/data/metar?ids=EGLC,LLBG,RKSI,KBKF&format=json', {}),
        ('AviationWeather_TAF', 'https://aviationweather.gov/api/data/taf?ids=EGLC,LLBG,RKSI,KBKF&format=json', {}),
        ('NOAA_EGLC', 'https://tgftp.nws.noaa.gov/data/observations/metar/stations/EGLC.TXT', {}),
        ('NOAA_KBKF', 'https://tgftp.nws.noaa.gov/data/observations/metar/stations/KBKF.TXT', {}),
        ('OpenMeteo_models', 'https://api.open-meteo.com/v1/forecast?latitude=51.5053&longitude=0.0553&daily=temperature_2m_max&models=ecmwf_ifs025,gfs_seamless,icon_seamless&forecast_days=2&timezone=Europe%2FLondon', {}),
        ('OpenMeteo_air', 'https://air-quality-api.open-meteo.com/v1/air-quality?latitude=51.5053&longitude=0.0553&current=pm10,pm2_5,dust,aerosol_optical_depth&timezone=UTC', {}),
        ('OpenMeteo_marine', 'https://marine-api.open-meteo.com/v1/marine?latitude=51.5053&longitude=0.0553&current=sea_surface_temperature,sea_level_height_msl,ocean_current_velocity,ocean_current_direction&timezone=UTC', {}),
    ]
    if config.CHECKWX_API_KEY:
        for version in ['', 'v2/']:
            jobs.append(('CheckWX_' + (version or 'v1'), 'https://api.checkwx.com/' + version + 'metar/EGLC/decoded', {'X-API-Key': config.CHECKWX_API_KEY}))
    if cfg.get('pws_api_key'):
        query = urllib.parse.urlencode({'stationId': cfg['pws_id'], 'format': 'json', 'units': 'm', 'apiKey': cfg['pws_api_key']})
        jobs.append(('PWS_EGLC', 'https://api.weather.com/v2/pws/observations/current?' + query, {}))
    if config.WU_API_KEY:
        query = urllib.parse.urlencode({'units': 'm', 'language': 'en-US', 'apiKey': config.WU_API_KEY})
        jobs.append(('WU_EGLC_current', 'https://api.weather.com/v1/location/EGLC:9:GB/observations/current.json?' + query, {}))
    for name, url, headers in jobs:
        print(json.dumps(probe(name, url, headers)), flush=True)
