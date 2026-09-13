import fcntl
import json
from pathlib import Path
import subprocess
import sys

import pytest

from work.run_exact_boundary_cohort_v2 import atomic_write

SCRIPT = Path(__file__).resolve().parents[1] / 'work/run_exact_boundary_cohort_v2.py'


def run(root, *args):
    return subprocess.run([sys.executable, str(SCRIPT), '--output-dir', str(root), *args],
                          capture_output=True, text=True, timeout=20)


def test_cli_restart_identity_and_view_recovery(tmp_path):
    root = tmp_path / 'cohort'
    assert run(root, '--initialize').returncode == 0
    original = (root/'state.json').read_bytes()
    assert run(root, '--initialize').returncode != 0
    assert (root/'state.json').read_bytes() == original
    (root/'latest.json').write_text('interrupted derived report')
    events = tmp_path/'events.json'; events.write_text('[]')
    assert run(root, '--events', str(events)).returncode == 0
    assert (root/'state.json').read_bytes() == original
    summary = json.loads((root/'latest.json').read_text())
    assert summary['cohort_id'] == json.loads(original)['cohort_id']
    assert summary['remaining_official_closes'] == 20


def test_invalid_batch_does_not_partially_commit(tmp_path):
    assert run(tmp_path, '--initialize').returncode == 0
    before = (tmp_path/'state.json').read_bytes()
    events = tmp_path/'events.json'
    events.write_text(json.dumps([{'event_id':'observation','kind':'unknown'}, {'kind':'missing_id'}]))
    assert run(tmp_path, '--events', str(events)).returncode != 0
    assert (tmp_path/'state.json').read_bytes() == before


def test_two_writers_cannot_enter_same_ledger(tmp_path):
    assert run(tmp_path, '--initialize').returncode == 0
    before = (tmp_path/'state.json').read_bytes()
    events = tmp_path/'events.json'; events.write_text('[]')
    with (tmp_path/'.writer.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert run(tmp_path, '--events', str(events)).returncode != 0
    assert (tmp_path/'state.json').read_bytes() == before


def test_interruption_before_replace_retains_original(tmp_path, monkeypatch):
    target = tmp_path/'state.json'; atomic_write(target, {'original': True})
    before = target.read_bytes()
    def fail(*args):
        raise OSError('injected disk failure before commit')
    monkeypatch.setattr('work.run_exact_boundary_cohort_v2.os.replace', fail)
    with pytest.raises(OSError):
        atomic_write(target, {'original': False})
    assert target.read_bytes() == before
    assert not list(tmp_path.glob('*.tmp'))
