#!/usr/bin/env python3
"""Bounded free observation pilot; immutable receipts, five cities, no entries."""
import argparse
import ast
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import fcntl
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.five_city_observation_pilot_v1 import STATIONS, national, current_summary, legacy_diagnostic, response
from core.free_metar_observations_v1 import decode, query_url, station_day, require
from core.free_forecast_pair_v1 import unpack
from core.free_market_model_v2 import fingerprint, utc

PATHS = dict(plan='config/free_forecast_plan_v1.json', model_policy='config/free_metar_intraday_v1.json',
    policy='config/five_city_observation_pilot_v1.json', pair='outputs/free_forecast_pair_v1/latest.json',
    passport='outputs/atomic_probability_passport/latest.json', day_state='outputs/weather_day_state_full_shadow.json',
    hko_state='outputs/hko_official_temperature_latest.json')


def now(): return datetime.now(timezone.utc).isoformat()
def encoded(x): return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
def sha(raw): return hashlib.sha256(raw).hexdigest()


def bounded(path, limit=16000000):
    with path.open('rb') as f: raw = f.read(limit+1)
    require(0 < len(raw) <= limit, 'pilot_input_size:' + path.name)
    return raw


def code_identity(root):
    """Include transitive project imports; a changed dependency opens a new epoch."""
    pending = ['work/run_five_city_observation_pilot_v1.py']; result = {}
    while pending:
        path = pending.pop()
        if path in result: continue
        raw = bounded(root/path, 2000000); result[path] = sha(raw)
        require(len(result) <= 100, 'pilot_dependency_limit')
        for node in ast.walk(ast.parse(raw)):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith(('core.', 'work.')):
                pending.append(node.module.replace('.', '/')+'.py')
    return result


def project_inputs(inputs, at):
    """Retain only consumed five-city fields; bind each projection to upstream bytes.

    The project's original broad archives remain owned by their existing writers.
    HTTP weather bodies and the immutable forecast pair are not rewritten.
    """
    out = dict(inputs); plan = json.loads(inputs['plan'])
    stations = {r['icao']:r for r in plan['stations']}
    passport = json.loads(inputs['passport'])
    fields = ('icao', 'local_date', 'event_slug', 'market_unit', 'bucket_rule', 'capture_generation_id',
        'captured_at_utc', 'probability_surface', 'weather', 'market_ladder')
    selected = []
    for event in passport.get('events', []):
        st = event.get('icao')
        if st not in STATIONS: continue
        if event.get('local_date') != utc(at).astimezone(ZoneInfo(stations[st]['tz'])).date().isoformat(): continue
        selected.append({k:event[k] for k in fields if k in event})
    projected = {k:passport.get(k) for k in ('schema_version', 'generated_at_utc', 'captured_at_utc', 'capture_generation_id')}
    projected['events'] = selected
    state = json.loads(inputs['day_state'])
    state_fields = ('date', 'last_good_metar', 'day_max', 'day_max_source_observation')
    state = {st:{k:state.get(st, {}).get(k) for k in state_fields} for st in STATIONS}
    out['passport'] = encoded(projected); out['day_state'] = encoded(state)
    out['projection_receipt'] = encoded(dict(schema_version='five_city_input_projection_v1', projected_at_utc=at,
        full_upstream_sha256={k:sha(inputs[k]) for k in ('passport','day_state')},
        projected_sha256={k:sha(out[k]) for k in ('passport','day_state')},
        upstream_archives_modified=False, excluded_cities_not_model_inputs=True))
    return out


def jobs(at):
    t = utc(at); fmt = lambda d: d.strftime('%Y-%m-%dT%H:%M:%SZ')
    q = urllib.parse.urlencode(dict(service='WFS', version='2.0.0', request='getFeature',
        storedquery_id='fmi::observations::weather::timevaluepair', fmisid='100968', parameters='t2m',
        starttime=fmt(t-timedelta(hours=2)), endtime=fmt(t)))
    return [
        ('metar_1', query_url(['WSSS', 'EFHK'], 26), 500000),
        ('metar_2', query_url(['EHAM', 'LTFM'], 26), 500000),
        ('fmi', 'https://opendata.fmi.fi/wfs?'+q, 500000),
        ('hko', 'https://data.weather.gov.hk/weatherAPI/hko_data/regional-weather/latest_1min_temperature.csv', 100000),
        ('nea_temperature', 'https://api-open.data.gov.sg/v2/real-time/api/air-temperature', 300000),
        ('nea_rainfall', 'https://api-open.data.gov.sg/v2/real-time/api/rainfall', 300000)]


def fetch(job):
    name, url, cap = job
    receipt = dict(url=url, request_started_at_utc=now(), http_status=None)
    try:
        request = urllib.request.Request(url, headers={'User-Agent': 'POLYMETEO free five-city observation research'})
        with urllib.request.urlopen(request, timeout=8) as conn:
            require(conn.url == url, 'pilot_unexpected_redirect')
            raw = conn.read(cap+1)
            require(len(raw) <= cap, 'pilot_response_limit')
            receipt.update(http_status=conn.status, sha256=sha(raw), body_bytes=len(raw))
        return name, dict(receipt=dict(receipt, received_at_utc=now()), body_base64=base64.b64encode(raw).decode())
    except Exception as exc:
        return name, dict(receipt=dict(receipt, received_at_utc=now()), error=type(exc).__name__+': '+str(exc)[:300])


def build(inputs, sources, at, identity):
    p = json.loads(inputs['policy']); require(tuple(p['stations']) == STATIONS, 'pilot_scope_changed')
    require(p['shadow_only'] is True and all(p[k] is False for k in
        ('decision_influence', 'live_trading_allowed', 'paid_api_allowed', 'entry_enabled')), 'pilot_safety')
    plan = json.loads(inputs['plan']); stations = {r['icao']: r for r in plan['stations']}
    require(set(STATIONS) <= set(stations), 'pilot_plan_station_missing')
    passport = json.loads(inputs['passport']); day_state = json.loads(inputs['day_state'])
    model_policy = json.loads(inputs['model_policy']); product = None; forecast_error = None
    try:
        pair, envelope = unpack(inputs['pair'], at)
        require(envelope['scope_sha256'] == fingerprint(plan['stations']), 'pilot_forecast_coordinate_scope')
        product = json.loads(pair['direct'])
    except (ValueError, KeyError, TypeError) as exc: forecast_error = str(exc)
    evidence = {}; health = {}; metar = {}
    for name, value in sources.items():
        health[name] = dict(value['receipt'], status='UNAVAILABLE', reason=value.get('error'))
        if value.get('error'): continue
        try:
            raw = base64.b64decode(value['body_base64']); receipt = value['receipt']
            require(sha(raw) == receipt['sha256'] and receipt['http_status'] == 200, 'pilot_receipt_hash')
            require(utc(receipt['request_started_at_utc']) <= utc(receipt['received_at_utc']) <= utc(at), 'pilot_receipt_clock')
            if name.startswith('metar_'):
                ids = ['WSSS', 'EFHK'] if name == 'metar_1' else ['EHAM', 'LTFM']
                decoded = decode(raw, receipt, stations, at, ids, 26)
                for st in ids: metar[st] = decoded
                health[name].update(accepted=len(decoded['records']), rejected=decoded['rejected'])
            else:
                expected = {j[0]: j[1] for j in jobs(receipt['request_started_at_utc'])}[name]
                # FMI's query window is fixed at collection start; bind its fixed identity fields separately.
                if name == 'fmi':
                    parsed = urllib.parse.urlparse(receipt['url']); query = urllib.parse.parse_qs(parsed.query)
                    require(parsed.scheme == 'https' and parsed.netloc == 'opendata.fmi.fi' and parsed.path == '/wfs'
                        and query.get('fmisid') == ['100968'] and query.get('parameters') == ['t2m'], 'pilot_fmi_endpoint')
                else: require(receipt['url'] == expected, 'pilot_national_endpoint')
                evidence[name] = national(name, raw, receipt)
            health[name].update(status='AVAILABLE', reason=None)
        except Exception as exc: health[name]['reason'] = type(exc).__name__+': '+str(exc)[:300]
    rows = []
    for st in STATIONS:
        station = stations[st]; day = utc(at).astimezone(ZoneInfo(station['tz'])).date().isoformat()
        matches = [e for e in passport.get('events', []) if e['icao'] == st and e['local_date'] == day]
        event = matches[0] if len(matches) == 1 else None
        row = dict(station=st, local_date=day, timezone=station['tz'], captured_at_utc=at,
            current=None, observation=None, model_response=dict(status='UNAVAILABLE', reason='observation_unavailable'),
            context=[], legacy=legacy_diagnostic(day_state.get(st, {}), (event or {}).get('weather') or {}, at),
            event_slug=(event or {}).get('event_slug'), decision='NO_ENTRY_RESEARCH_ONLY', outcome=None)
        row['existing_model_probability_surface'] = (event or {}).get('probability_surface')
        row['existing_model_weather'] = (event or {}).get('weather')
        for name in ({'EFHK': ['fmi'], 'WSSS': ['nea_temperature', 'nea_rainfall']}.get(st, [])):
            row['context'].extend(evidence.get(name, []))
        try:
            if st != 'HKO':
                require(st in metar, 'metar_request_unavailable')
                obs = station_day(metar[st], station, day, at)
                records = [dict(r, received_at_utc=r['available_at_utc'], source='noaa_awc_metar', role='station_current_predictor')
                    for r in metar[st]['records'] if r['station'] == st]
                row['current'] = current_summary(records, at)
                day_records = [r for r in records if utc(r['observed_at_utc']).astimezone(ZoneInfo(station['tz'])).date().isoformat() == day]
                high_record = min((r for r in day_records if r['temperature_c'] == obs['sampled_high_water_c']), key=lambda r: r['observed_at_utc'])
                obs['sampled_high_water_observed_at_utc'] = high_record['observed_at_utc']
                obs['sampled_high_water_received_at_utc'] = high_record['received_at_utc']
            else:
                row['current'] = current_summary(evidence.get('hko', []), at)
                cur = row['current']; old = json.loads(inputs['hko_state'])
                require(old['station'] == old['actual_observation_station'] == 'HKO'
                    and old['date'] == day and old['hko_source_day_epoch_confirmed'] is True, 'hko_running_record_identity')
                require(0 <= (utc(at)-utc(old['generated_at_utc'])).total_seconds() <= 7200
                    and utc(old['observed_at_utc']) <= utc(old['generated_at_utc']), 'hko_running_record_clock')
                require(utc(cur['observed_at_utc']).astimezone(ZoneInfo(station['tz'])).date().isoformat() == day, 'hko_current_local_day')
                high = max(float(old['hko_running_daily_max_c']), cur['temperature_c'])
                require(math_finite(high) and -90 <= high <= 65, 'hko_record_value')
                obs = dict(current_c=cur['temperature_c'], current_observed_at_utc=cur['observed_at_utc'],
                    current_available_at_utc=cur['received_at_utc'], current_age_minutes=cur['age_minutes'],
                    current_fresh=cur['fresh'], local_date=day, sampled_high_water_c=high,
                    day_sampling_span_adequate=True, coverage_basis='existing_HKO_provisional_running_record_plus_current',
                    continuous_day_coverage_proven=False, official_daily_max_proven=False,
                    running_record_input_sha256=sha(inputs['hko_state']), observation_family='hko_observatory_provisional',
                    settlement_floor_allowed=False)
            row['observation'] = obs
            require(event is not None, 'current_day_market_missing_or_ambiguous')
            require(product is not None, 'forecast_unavailable:'+str(forecast_error))
            row['model_response'] = response(product, station, event, obs, model_policy, at)
        except (ValueError, KeyError, TypeError) as exc:
            row['model_response'] = dict(status='UNAVAILABLE', reason=str(exc), trade_decision='NO_ENTRY_RESEARCH_ONLY')
        rows.append(row)
    previous = json.loads(inputs.get('previous_report', b'{}'))
    for row in rows:
        old = next((r for r in previous.get('rows', []) if (r['station'], r['local_date'], r['event_slug']) ==
            (row['station'], row['local_date'], row['event_slug'])), None)
        change = dict(status='NO_PRIOR_MATCHING_EVENT', causal_attribution_to_weather_alone=False)
        if old and old.get('current') and row.get('current'):
            change.update(status='PREVIOUS_RUN_AVAILABLE', previous_at_utc=previous.get('generated_at_utc'),
                current_temperature_change_c=row['current']['temperature_c']-old['current']['temperature_c'],
                observation_changed=row['current']['observed_at_utc'] != old['current']['observed_at_utc'])
            new_model, old_model = row['model_response'], old.get('model_response', {})
            if (new_model.get('contracts') and new_model.get('contracts') == old_model.get('contracts')
                and new_model.get('probability_vectors') and old_model.get('probability_vectors')):
                change['probability_change_pp'] = {key: [100*(b-a) for a,b in zip(values,
                    new_model['probability_vectors']['decayed_current_bias'][key])]
                    for key, values in old_model['probability_vectors']['decayed_current_bias'].items()}
        row['changes_since_previous'] = change
    return dict(schema_version='five_city_observation_pilot_report_v1', generated_at_utc=at, identity=identity,
        stations=list(STATIONS), rows=rows, source_health=health, input_sha256={k: sha(v) for k, v in inputs.items()},
        shadow_only=True, decision_influence=False, live_trading_allowed=False, paid_api_used=False,
        entry_enabled=False, actual_orders_sent=False, includes_no_entry_cases=True,
        existing_paper_cohorts_modified=False, global_city_scope_changed=False)


def math_finite(value):
    import math
    return math.isfinite(value)


def save(db, raw):
    digest = sha(raw)
    db.execute('INSERT OR IGNORE INTO inputs VALUES(?,?)', (digest, gzip.compress(raw, mtime=0)))
    return digest


def load(db, digest):
    value = db.execute('SELECT body FROM inputs WHERE sha=?', (digest,)).fetchone()
    require(value is not None, 'pilot_replay_input_missing')
    with gzip.GzipFile(fileobj=__import__('io').BytesIO(value[0])) as f: raw = f.read(16000001)
    require(len(raw) <= 16000000 and sha(raw) == digest, 'pilot_replay_input_hash')
    return raw


def replay(db, run_id):
    at, identity, manifest, expected = db.execute('SELECT at,identity,manifest,report FROM runs WHERE id=?', (run_id,)).fetchone()
    manifest = json.loads(manifest)
    inputs = {k: load(db, v) for k, v in manifest['inputs'].items()}
    sources = manifest['sources']
    for value in sources.values():
        if 'body_sha256' in value: value['body_base64'] = base64.b64encode(load(db, value.pop('body_sha256'))).decode()
    result = build(inputs, sources, at, identity)
    require(sha(encoded(result)) == sha(gzip.decompress(expected)), 'pilot_replay_report_changed')
    return dict(status='IDENTICAL_REPLAY', run_id=run_id, report_sha256=sha(encoded(result)))


def markdown(report):
    names = dict(WSSS='Сингапур', EFHK='Хельсинки', EHAM='Амстердам', LTFM='Стамбул', HKO='Гонконг')
    lines = ['# Пилот POLYMETEO: пять городов', '', 'Срез UTC: '+report['generated_at_utc'], '',
        'Новый исследовательский расчёт. Вероятности пока не откалиброваны; входы выключены.', '',
        '| Город | Сейчас, °C | Максимум в данных, °C | Возраст наблюдения, мин | Получение → готовый расчёт, с | Расчёт | Возраст рынка, мин |',
        '|---|---:|---:|---:|---:|---|---:|']
    def value(v): return '—' if v is None else f'{v:.1f}'
    for r in report['rows']:
        c, obs, model = r['current'] or {}, r['observation'] or {}, r['model_response']
        timing = report['timing']['stations'][r['station']]
        lines.append('| '+' | '.join([names[r['station']], value(c.get('temperature_c')), value(obs.get('sampled_high_water_c')),
            value(c.get('age_minutes')), value(timing.get('receive_to_calculation_complete_seconds')),
            'доступен' if model['status']=='RESEARCH_RESPONSE_AVAILABLE' else 'недоступен: '+str(model.get('reason')),
            value(None if model.get('market_snapshot_age_seconds') is None else model['market_snapshot_age_seconds']/60)])+' |')
    lines += ['', 'Возраст относится к моменту среза. Максимумы METAR — максимум наблюдённых отсчётов; HKO — предварительный максимум обсерватории. Это не подтверждение окончательного исхода рынка.', '',
        '## Реакция расчёта на текущую погоду', '', 'Изменение относительно расчёта без поправки по текущей температуре, на тех же прогнозах и максимуме. Показан диапазон трёх сценариев ошибки источника; лучший сценарий не выбран.', '']
    for r in report['rows']:
        m = r['model_response']
        if m['status'] != 'RESEARCH_RESPONSE_AVAILABLE': continue
        impacts = m['current_bias_effect_pp']; idx = max(range(len(m['contracts'])), key=lambda i: max(abs(v[i]) for v in impacts.values()))
        values = [v[idx] for v in impacts.values()]
        lines.append(f"- {names[r['station']]}: корзина {m['contracts'][idx]['bucket_label']}, изменение от {min(values):+.2f} до {max(values):+.2f} п.п.")
    lines += ['', '## Дополнительные наблюдения', '']
    for r in report['rows']:
        by_source = {}
        for c in r['context']:
            key = c['source'], c['station']
            if key not in by_source or c['observed_at_utc'] > by_source[key]['observed_at_utc']: by_source[key] = c
        for (source, st), c in sorted(by_source.items()):
            age = (utc(report['generated_at_utc'])-utc(c['observed_at_utc'])).total_seconds()/60
            v = value(c.get('temperature_c', c.get('rainfall_mm')))
            lines.append(f"- {names[r['station']]} / {source} / {st}: {v} {'°C' if 'temperature_c' in c else 'мм'}, возраст {age:.1f} мин. Отдельный контекст, не подмена станции рынка.")
    lines += ['', '## Доставка и проверка', '']
    lines += [f"- {name}: {v['status']}"+((' — '+str(v['reason'])) if v.get('reason') else '') for name,v in report['source_health'].items()]
    lines += ['', 'Повтор расчёта по сохранённым исходным данным: '+report['replay']['status']+'.',
        'Журнал включает отсутствие входов. Цены сохранены как наблюдение; возможность исполнения после расчёта не доказана.',
        'Старые расчёты, учебные позиции и их учёт сохранены. Общий список городов старых контуров пока не сокращён.',
        'Реальные заявки, риск и Telegram не изменены.', '',
        'Источники: NOAA Aviation Weather Center; Finnish Meteorological Institute (CC BY 4.0); NEA / data.gov.sg (Singapore Open Data Licence); Hong Kong Observatory.', '']
    return '\n'.join(lines)


def run(root, output):
    started = time.monotonic(); output.mkdir(parents=True, exist_ok=True)
    with (output/'run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        inputs = project_inputs({k: bounded(root/path) for k, path in PATHS.items()}, now())
        policy = json.loads(inputs['policy']); code = code_identity(root)
        identity = fingerprint(dict(code=code, policy_sha256=sha(inputs['policy']), model_policy_sha256=sha(inputs['model_policy'])))
        database = output/'journal.sqlite'
        with sqlite3.connect(database, timeout=1) as db:
            db.executescript('CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);'
                'CREATE TABLE IF NOT EXISTS inputs(sha TEXT PRIMARY KEY,body BLOB NOT NULL);'
                'CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,at TEXT,identity TEXT,manifest TEXT,report BLOB);'
                'CREATE TABLE IF NOT EXISTS timings(id TEXT PRIMARY KEY,body TEXT);')
            saved = db.execute("SELECT value FROM meta WHERE key='identity'").fetchone()
            require(not saved or saved[0] == identity, 'pilot_code_changed_use_new_epoch')
            if not saved:
                db.executemany('INSERT INTO meta VALUES(?,?)', [('identity', identity), ('epoch', now()), ('code', encoded(code).decode())])
            cap = min(int(policy['max_database_mib']), 256)*1048576
            page_size = db.execute('PRAGMA page_size').fetchone()[0]
            require(db.execute('PRAGMA page_count').fetchone()[0]*page_size < cap*.9, 'pilot_storage_full_archive_required')
            db.execute('PRAGMA max_page_count='+str(cap//page_size)); db.commit()
            last = db.execute('SELECT report FROM runs ORDER BY at DESC LIMIT 1').fetchone()
            if last:
                previous = json.loads(gzip.decompress(last[0]))
                compact = dict(generated_at_utc=previous['generated_at_utc'], rows=[])
                for row in previous['rows']:
                    item = {k: row.get(k) for k in ('station', 'local_date', 'event_slug', 'current')}
                    item['model_response'] = {k: row['model_response'].get(k) for k in ('contracts', 'probability_vectors')}
                    compact['rows'].append(item)
                inputs['previous_report'] = encoded(compact)
            # Six allowlisted GETs, two workers, eight-second per-request timeout. No retry storm.
            with ThreadPoolExecutor(max_workers=2) as pool: sources = dict(pool.map(fetch, jobs(now())))
            at = now(); report = build(inputs, sources, at, identity); calculated = now()
            manifest = dict(inputs={k: save(db, raw) for k, raw in inputs.items()}, sources={})
            for name, value in sources.items():
                item = dict(value)
                if 'body_base64' in item: item['body_sha256'] = save(db, base64.b64decode(item.pop('body_base64')))
                manifest['sources'][name] = item
            run_id = fingerprint([identity, at]); blob = encoded(report)
            db.execute('INSERT INTO runs VALUES(?,?,?,?,?)', (run_id, at, identity, encoded(manifest).decode(), gzip.compress(blob, mtime=0)))
            db.commit()
            proof = replay(db, run_id)
            ready = now()
            timing = dict(calculation_completed_at_utc=calculated, verified_ready_at_utc=ready, stations={})
            for row in report['rows']:
                obs = row['observation'] or {}; receipt = obs.get('current_available_at_utc')
                timing['stations'][row['station']] = dict(
                    receive_to_calculation_complete_seconds=None if not receipt else (utc(calculated)-utc(receipt)).total_seconds(),
                    receive_to_verified_ready_seconds=None if not receipt else (utc(ready)-utc(receipt)).total_seconds())
            db.execute('INSERT INTO timings VALUES(?,?)', (run_id, encoded(timing).decode())); db.commit()
            latest = dict(report, run_id=run_id, replay=proof, wall_seconds=round(time.monotonic()-started, 3),
                database_bytes=database.stat().st_size, timing=timing)
            tmp = output/'latest.tmp'; tmp.write_bytes(encoded(latest)+b'\n'); tmp.replace(output/'latest.json')
            tmp = output/'latest.md.tmp'; tmp.write_text(markdown(latest)); tmp.replace(output/'latest.md')
            return dict(run_id=run_id, identity=identity, replay=proof, wall_seconds=latest['wall_seconds'],
                rows=[dict(station=r['station'], current_age_minutes=(r['current'] or {}).get('age_minutes'),
                    response=r['model_response']['status'], reason=r['model_response'].get('reason')) for r in report['rows']])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--output', type=Path, required=True); parser.add_argument('--replay')
    args = parser.parse_args()
    if args.replay:
        with sqlite3.connect((args.output/'journal.sqlite').resolve().as_uri()+'?mode=ro', uri=True) as db:
            print(json.dumps(replay(db, args.replay)))
    else: print(json.dumps(run(args.root.resolve(), args.output.resolve())))
