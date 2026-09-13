from copy import deepcopy
from datetime import datetime, timezone, timedelta
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

import core.free_forecast_pair_v1 as pair
from core.free_market_model_v2 import build
from tests.test_free_market_model_v2 import sample, NOW
import work.capture_aligned_free_forecasts_v1 as collector
import work.run_free_market_model_v2 as runner
import deploy.bin.pull_compute_worker_outputs as bridge
from deploy.bin.publish_compute_worker_manifest import build_manifest, TASK_FILES


class FrozenClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime.fromisoformat(NOW).astimezone(tz)


@pytest.fixture(autouse=True)
def fixed_pair_time(monkeypatch):
    monkeypatch.setattr(pair, 'datetime', FrozenClock)


def components():
    direct, aligned, passport, plan, policy, now = sample()
    direct.update(max_lead_hours=48, field_count=147, models=['gfs', 'icon', 'icon_eu'])
    aligned.update(max_lead_hours=48, field_count=45, sampling_hours=6,
                   models=['ifs', 'aifs', 'gfs', 'icon', 'icon_eu'])
    for row in aligned['rows']:
        row['comparison_cohort'] = 'aligned_6h_v1'
    # Whitespace is intentionally noncanonical: byte-level provenance matters.
    direct_raw = json.dumps(direct, indent=1).encode() + b'\n'
    aligned['base_payload_sha256'] = hashlib.sha256(direct_raw).hexdigest()
    return direct_raw, json.dumps(aligned).encode(), passport, plan, policy, now


def install_pair(root):
    direct, aligned, *_ = components()
    envelope = pair.pack(direct, aligned, NOW)
    for path, raw in [(TASK_FILES['free_forecast_aligned'][0], aligned),
                      (TASK_FILES['free_forecast_aligned'][1], json.dumps(envelope).encode())]:
        target = root/path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    return envelope


def test_roundtrip_preserves_exact_original_bytes():
    direct, aligned, *_ = components()
    envelope = pair.pack(direct, aligned, NOW)
    restored, receipt = pair.unpack(json.dumps(envelope).encode(), NOW)
    assert restored == dict(direct=direct, aligned=aligned)
    assert receipt['pair_id'] == pair.pack(direct, aligned, NOW)['pair_id']
    # Semantic equivalence cannot substitute a different byte-level receipt.
    with pytest.raises(ValueError, match='base_receipt'):
        pair.pack(json.dumps(json.loads(direct)).encode(), aligned, NOW)


@pytest.mark.parametrize('mutation', ['hash', 'base', 'cycle', 'scope', 'stale', 'future', 'naive', 'partial', 'paused', 'fields', 'envelope'])
def test_invalid_pairs_fail_closed(mutation):
    direct, aligned, *_ = components()
    envelope = pair.pack(direct, aligned, NOW)
    if mutation == 'hash':
        envelope['inputs']['direct']['body_utf8'] += ' '
    elif mutation == 'envelope':
        envelope['pair_id'] = 'wrong'
    else:
        part = json.loads(aligned)
        if mutation == 'base': part['base_payload_sha256'] = 'wrong'
        elif mutation == 'cycle': part['cycle_utc'] = '2026-09-07T06:00:00+00:00'
        elif mutation == 'scope': part['scope_sha256'] = 'wrong'
        elif mutation == 'stale': part['cycle_utc'] = '2026-09-06T12:00:00+00:00'
        elif mutation == 'future': part['completed_at_utc'] = '2026-09-08T12:00:00+00:00'
        elif mutation == 'naive': part['completed_at_utc'] = '2026-09-07T12:00:00'
        elif mutation == 'partial': part['status'] = 'partial'
        elif mutation == 'paused': part['rows'][0]['station'] = 'ZSJN'
        else: part['field_count'] = 44
        body = json.dumps(part).encode()
        envelope['inputs']['aligned'] = dict(body_utf8=body.decode(), sha256=hashlib.sha256(body).hexdigest())
    with pytest.raises(ValueError):
        pair.unpack(json.dumps(envelope).encode(), NOW)


def collector_fixture(root):
    stations = [dict(icao='TEST', tz='UTC', lat=0, lon=0)]
    scope = collector.digest(json.dumps(stations, sort_keys=True).encode())
    cycle = collector.utc('2026-09-07T12:00:00+00:00')
    base_cache, aligned_cache = root/'base_cache', root/'aligned_cache'
    fields = []
    for model in collector.MODELS:
        for h in range(0, 49, 6 if model in {'ifs', 'aifs'} else 1):
            field = dict(model=model, cycle_utc=cycle.isoformat(),
                valid_at_utc=(cycle+timedelta(hours=h)).isoformat(),
                received_at_utc='2026-09-07T20:00:00+00:00', points={'TEST': {'temperature_c': 20+h/10}})
            cache = aligned_cache if model in {'ifs', 'aifs'} else base_cache
            collector.atomic_json(cache/(cycle.strftime('%Y%m%d%H')+'_'+scope[:16])/f'{model}_{h:03d}.json', field)
            if model not in {'ifs', 'aifs'}: fields.append(field)
    raw, *_ = components()
    direct = json.loads(raw)
    direct.update(scope_sha256=scope, source_receipts=[{k:v for k,v in f.items() if k!='points'} for f in fields])
    base_path = root/'direct.json'
    base_path.write_text(json.dumps(direct))
    plan = dict(stations=stations, shadow_only=True, decision_influence=False)
    output = root/'outputs/free_forecast_aligned_v1/latest.json'
    return plan, base_path, base_cache, output, aligned_cache


def test_cached_complete_pair_keeps_actual_field_receipt_clocks(tmp_path, monkeypatch):
    monkeypatch.setattr(collector, 'datetime', FrozenClock)
    monkeypatch.setattr(pair, 'datetime', FrozenClock)
    monkeypatch.setattr(collector, 'fetch_field', lambda *a, **k: pytest.fail('cached run must not fetch'))
    args = collector_fixture(tmp_path)
    result = collector.run(*args)
    assert result['status'] == 'ok' and result['field_count'] == 45
    assert result['network_requests'] == result['download_bytes'] == 0
    raw = (tmp_path/'outputs/free_forecast_pair_v1/latest.json').read_bytes()
    restored, _ = pair.unpack(raw, NOW)
    assert restored['direct'] == args[1].read_bytes()
    assert all(r['available_at_utc'] == '2026-09-07T20:00:00+00:00' for r in result['rows'])


def test_partial_cycle_never_replaces_successful_product(tmp_path, monkeypatch):
    monkeypatch.setattr(collector, 'datetime', FrozenClock)
    install_pair(tmp_path)
    args = collector_fixture(tmp_path)
    before = {p: p.read_bytes() for p in (tmp_path/'outputs').rglob('latest.json')}
    for cached in args[4].rglob('*.json'): cached.unlink()
    def unavailable(*args, **kwargs): raise ValueError('provider unavailable')
    monkeypatch.setattr(collector, 'fetch_field', unavailable)
    result = collector.run(*args)
    assert result['status'] == 'partial' and len(result['errors']) == 2
    assert (args[3].parent/'attempt.json').is_file()
    assert all(p.read_bytes() == raw for p, raw in before.items())


def test_retry_does_not_hide_auth_budget_or_network_failures():
    prefix = 'ValueError: ECMWF and public mirror unavailable: '
    missing = 'HTTPError: HTTP Error 404: Not Found'
    assert collector.publication_pending([dict(model='ifs', error=prefix+missing+'; '+missing)])
    for other in ['HTTPError: HTTP Error 403: Forbidden', 'TimeoutError: timed out', 'ValueError: request or wall budget exhausted']:
        assert not collector.publication_pending([dict(model='aifs', error=prefix+missing+'; '+other)])
    assert not collector.publication_pending([])


def test_unchanged_pair_has_no_network_or_rewrite(tmp_path, monkeypatch):
    monkeypatch.setattr(pair, 'datetime', FrozenClock)
    envelope = install_pair(tmp_path)
    base = tmp_path/'outputs/free_forecast_shadow_v1/latest.json'
    base.parent.mkdir(parents=True)
    base.write_text(envelope['inputs']['direct']['body_utf8'])
    monkeypatch.setattr(collector.sys, 'argv', ['collector', '--root', str(tmp_path)])
    monkeypatch.setattr(collector, 'run', lambda *a: pytest.fail('unchanged pair must not rerun'))
    assert collector.main() == 0


@pytest.mark.parametrize('expired,expected', [(False, 0), (True, 2)])
def test_pending_publication_requires_an_unexpired_pair(tmp_path, monkeypatch, expired, expected):
    install_pair(tmp_path)
    base = tmp_path/'outputs/free_forecast_shadow_v1/latest.json'
    base.parent.mkdir(parents=True)
    base.write_text('{"cycle_utc":"newer"}')
    config = tmp_path/'config/free_forecast_plan_v1.json'
    config.parent.mkdir(); config.write_text('{}')
    missing = 'HTTPError: HTTP Error 404: Not Found'
    result = dict(status='partial', cycle_utc='2026-09-07T18:00:00+00:00', errors=[dict(
        model='ifs', error='ValueError: ECMWF and public mirror unavailable: '+missing+'; '+missing)])
    monkeypatch.setattr(collector, 'run', lambda *a: result)
    monkeypatch.setattr(collector.sys, 'argv', ['collector', '--root', str(tmp_path)])
    if expired:
        class ExpiredClock(FrozenClock):
            @classmethod
            def now(cls, tz=None): return FrozenClock.now(tz)+timedelta(days=1)
        monkeypatch.setattr(pair, 'datetime', ExpiredClock)
    assert collector.main() == expected


def test_bridge_same_basename_keeps_both_verified_products(tmp_path, monkeypatch):
    worker, consumer = tmp_path/'worker', tmp_path/'consumer'
    install_pair(worker)
    (consumer/'outputs').mkdir(parents=True)
    manifest = build_manifest(worker, 'free_forecast_aligned')
    def transport(command, **kwargs):
        if command[0] == 'ssh': return SimpleNamespace(stdout=json.dumps(manifest))
        assert command[0] == 'scp'
        relative = command[-2].split('/app/', 1)[1]
        Path(command[-1]).write_bytes((worker/relative).read_bytes())
        return SimpleNamespace(stdout='')
    monkeypatch.setattr(bridge, 'run', transport)
    result = bridge.pull_task(consumer, 'free_forecast_aligned', 'fixture', 'reader',
        Path('unused'), Path('unused'), '/srv/weather-compute', {})
    assert result['files'] == 2 and result['status'] == 'published'
    for relative in TASK_FILES['free_forecast_aligned']:
        assert (worker/relative).read_bytes() == (consumer/relative).read_bytes()


def test_bridge_damaged_second_file_publishes_nothing(tmp_path, monkeypatch):
    worker, consumer = tmp_path/'worker', tmp_path/'consumer'
    install_pair(worker)
    install_pair(consumer)
    before = {p:p.read_bytes() for p in (consumer/'outputs').rglob('latest.json')}
    manifest = build_manifest(worker, 'free_forecast_aligned')
    def transport(command, **kwargs):
        if command[0] == 'ssh': return SimpleNamespace(stdout=json.dumps(manifest))
        relative = command[-2].split('/app/', 1)[1]
        raw = (worker/relative).read_bytes()
        if 'free_forecast_pair_v1' in relative: raw = raw[:-1]+b'!'
        Path(command[-1]).write_bytes(raw)
        return SimpleNamespace(stdout='')
    monkeypatch.setattr(bridge, 'run', transport)
    with pytest.raises(ValueError, match='checksum mismatch'):
        bridge.pull_task(consumer, 'free_forecast_aligned', 'fixture', 'reader',
            Path('unused'), Path('unused'), '/srv/weather-compute', {})
    assert all(p.read_bytes() == raw for p, raw in before.items())


def test_prospective_runner_uses_pair_despite_new_standalone_cycle(tmp_path, monkeypatch):
    monkeypatch.setattr(pair, 'datetime', FrozenClock)
    monkeypatch.setattr(runner, 'datetime', FrozenClock)
    direct, aligned, passport, plan, policy, now = components()
    install_pair(tmp_path)
    for relative, payload in [('config/free_forecast_plan_v1.json', plan),
                              ('config/free_market_model_v2.json', policy),
                              (runner.INPUTS['passport'], passport),
                              (runner.INPUTS['direct'], {'cycle_utc': '2026-09-07T18:00:00Z'}),
                              (runner.INPUTS['aligned'], {'cycle_utc': 'deliberately invalid standalone aligned'}),
                              ('outputs/pair_market_settlement_cache.json', {})]:
        path = tmp_path/relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload))
    result = runner.run(tmp_path, tmp_path/'result')
    replay = build(json.loads(direct), json.loads(aligned), passport, plan, policy, now)
    assert result['events'] == replay['events'] and result['new_cases'] == 6
    assert result['forecast_pair_receipt']['input_contract'] == 'atomic_pair_v1'
    with sqlite3.connect(Path(result['evidence_directory'])/'evidence.sqlite') as db:
        saved = {sha: gzip.decompress(raw) for sha, raw in db.execute('SELECT sha,body FROM inputs')}
        assert len(saved) == 6 and saved[hashlib.sha256(direct).hexdigest()] == direct
        archived_pair = saved[result['input_sha256']['forecast_pair']]
        assert pair.unpack(archived_pair, now)[0]['aligned'] == aligned
        row = json.loads(gzip.decompress(db.execute('SELECT body FROM cases LIMIT 1').fetchone()[0]))
        assert row['forecast_pair_receipt'] == result['forecast_pair_receipt']


def test_complete_day_fallback_keeps_whole_pair_and_persists_actual_cycle(tmp_path):
    d, a, passport, plan, policy, now = components()
    previous_d, previous_a = json.loads(d), json.loads(a)
    for payload in [previous_d, previous_a]:
        payload['cycle_utc'] = '2026-09-07T06:00:00+00:00'
        for row in payload['rows']:
            row['cycle_utc'] = payload['cycle_utc']
    pd = json.dumps(previous_d).encode()
    previous_a['base_payload_sha256'] = hashlib.sha256(pd).hexdigest()
    previous = pair.pack(pd, json.dumps(previous_a).encode(), now)
    latest_d, latest_a = json.loads(d), json.loads(a)
    for row in latest_d['rows']:
        row['hourly_day_complete'] = False
    ld = json.dumps(latest_d).encode()
    latest_a['base_payload_sha256'] = hashlib.sha256(ld).hexdigest()
    latest = pair.pack(ld, json.dumps(latest_a).encode(), now)
    parsed = dict(direct=latest_d, aligned=latest_a, passport=passport)
    original = build(latest_d, latest_a, passport, plan, policy, now)
    assert original['events'][0]['reason'] == 'hourly_anchor_missing'
    cache = tmp_path/'forecast_pairs'; cache.mkdir()
    (cache/'previous.json').write_text(json.dumps(previous))
    inputs = {}
    result = runner.complete_day_fallback(deepcopy(original), json.dumps(latest).encode(),
        parsed, plan, policy, datetime.fromisoformat(now), tmp_path, inputs)
    event = result['events'][0]
    assert result['fallback_event_count'] == 1
    assert event['forecast_cycle_utc'] == previous['cycle_utc']
    assert event['forecast_pair_receipt']['pair_id'] == previous['pair_id']
    expected = build(previous_d, previous_a, passport, plan, policy, now)
    assert event['variants'] == expected['events'][0]['variants']
    assert 'forecast_pair_'+previous['pair_id'] in inputs
    db = sqlite3.connect(':memory:')
    runner.init_db(db, 'test', policy, datetime.fromisoformat(now))
    result['forecast_pair_receipt'] = {'pair_id': latest['pair_id']}
    runner.persist(db, result, inputs, datetime.fromisoformat(now))
    saved = json.loads(gzip.decompress(db.execute('SELECT body FROM cases LIMIT 1').fetchone()[0]))
    assert saved['forecast_cycle_utc'] == previous['cycle_utc']
    assert saved['forecast_pair_receipt']['pair_id'] == previous['pair_id']
    # A bad hash must not restore a forecast, even with a plausible cycle.
    previous['inputs']['direct']['body_utf8'] += ' '
    (cache/'previous.json').write_text(json.dumps(previous))
    blocked = runner.complete_day_fallback(deepcopy(original), json.dumps(latest).encode(),
        parsed, plan, policy, datetime.fromisoformat(now), tmp_path, {})
    assert blocked['fallback_event_count'] == 0
    assert 'pair_component_hash_mismatch' in blocked['fallback_pair_rejections']
