#!/usr/bin/env python3
"""Deliver one immutable, hash-verified NOAA research snapshot; never trade."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile
from datetime import datetime, timezone


def validate_manifest(m, now):
    if m.get('task') != 'new_tech_noaa_hgefs_v1' or m.get('status') != 'ready':
        raise ValueError('manifest_not_ready')
    if m.get('shadow_only') is not True or m.get('decision_influence') is not False:
        raise ValueError('manifest_safety')
    age = (now - datetime.fromisoformat(m['completed_at_utc'].replace('Z', '+00:00'))).total_seconds()
    if not -60 <= age <= 9 * 3600:
        raise ValueError('manifest_stale_or_future')
    f = m['file']; path = PurePosixPath(f['remote_path'])
    expected = 'new_tech_ensemble_shadow_v1/noaa_hgefs/generations/' + m['generation'] + '/snapshot.json'
    if str(path) != expected or '..' in path.parts or not re.fullmatch(r'new-tech-noaa-hgefs-[a-f0-9]{20}', m['generation']):
        raise ValueError('manifest_path')
    if not 0 < f['bytes'] <= 16 * 1048576 or not re.fullmatch('[a-f0-9]{64}', f['sha256']):
        raise ValueError('manifest_size_or_hash')
    return str(path)


def validate_body(raw, m):
    if len(raw) != m['file']['bytes'] or hashlib.sha256(raw).hexdigest() != m['file']['sha256']:
        raise ValueError('snapshot_checksum')
    d = json.loads(raw)
    if d.get('snapshot_id') != m.get('snapshot_id') or d.get('run_completed_at_utc') != m['completed_at_utc']:
        raise ValueError('snapshot_identity')
    return d


def atomic(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(raw); f.flush(); os.fsync(f.fileno()); tmp = Path(f.name)
    try: os.replace(tmp, path)
    finally: tmp.unlink(missing_ok=True)


def pull(root):
    out = root / 'outputs/new_tech_ensemble_shadow_v1/noaa_hgefs'
    receipt = out / 'delivery_receipt.json'
    opts = ['-i', '/etc/weather-hunt/compute_worker_ed25519', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
            '-o', 'StrictHostKeyChecking=yes', '-o', 'UserKnownHostsFile=/etc/weather-hunt/compute_known_hosts']
    def read(path, cap):
        p = subprocess.run(['ssh', *opts, 'weather_compute@174.138.0.113', 'cat', path], capture_output=True, timeout=30)
        if p.returncode: raise ValueError('remote_read_failed')
        if len(p.stdout) > cap: raise ValueError('remote_size_limit')
        return p.stdout
    now = datetime.now(timezone.utc)
    m = json.loads(read('/srv/weather-compute/ready/new_tech_noaa_hgefs_v1.json', 65536))
    path = validate_manifest(m, now)
    target = out / 'latest.json'
    raw = target.read_bytes() if target.exists() and target.stat().st_size <= 16 * 1048576 else b''
    unchanged = bool(raw) and hashlib.sha256(raw).hexdigest() == m['file']['sha256']
    if not unchanged: raw = read('/srv/weather-compute/app/' + path, 16 * 1048576)
    d = validate_body(raw, m)
    if target.exists() and not unchanged:
        old = json.loads(target.read_bytes())
        if old.get('forecast_cycle_utc', '') > d.get('forecast_cycle_utc', ''):
            raise ValueError('forecast_cycle_regression')
    if not unchanged: atomic(target, raw)
    report = dict(schema_version='noaa_hgefs_delivery_v1', received_at_utc=datetime.now(timezone.utc).isoformat(),
                  status='unchanged' if unchanged else 'published', generation=m['generation'], snapshot_id=d['snapshot_id'],
                  forecast_cycle_utc=d['forecast_cycle_utc'], source_completed_at_utc=m['completed_at_utc'],
                  sha256=m['file']['sha256'], bytes=len(raw), producer_health=d.get('health'),
                  decision_influence=False, orders_sent=False)
    atomic(receipt, json.dumps(report, sort_keys=True).encode())
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('--root', type=Path, default=Path('/opt/weather-hunt/new-chat'))
    a = p.parse_args()
    try: print(json.dumps(pull(a.root)))
    except Exception as exc:
        report = dict(status='failed', error_type=type(exc).__name__, reason=str(exc) if isinstance(exc, ValueError) else 'delivery_io_failure',
                      generated_at_utc=datetime.now(timezone.utc).isoformat(), decision_influence=False)
        atomic(a.root/'outputs/new_tech_ensemble_shadow_v1/noaa_hgefs/delivery_receipt.json', json.dumps(report).encode())
        print(json.dumps(report)); raise SystemExit(1)
