import hashlib
import json
from datetime import datetime, timezone
import pytest
from work.pull_noaa_hgefs_delivery_v1 import validate_manifest, validate_body


def fixture():
    now = datetime(2026, 9, 9, 6, tzinfo=timezone.utc)
    d = dict(snapshot_id='abc', run_completed_at_utc=now.isoformat())
    raw = json.dumps(d).encode()
    m = dict(task='new_tech_noaa_hgefs_v1', status='ready', shadow_only=True, decision_influence=False,
             completed_at_utc=now.isoformat(), snapshot_id='abc', generation='new-tech-noaa-hgefs-'+'a'*20,
             file=dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                       remote_path='new_tech_ensemble_shadow_v1/noaa_hgefs/generations/new-tech-noaa-hgefs-'+'a'*20+'/snapshot.json'))
    return now, m, raw


def test_valid_producer_and_consumer_identity():
    now,m,raw=fixture(); assert validate_manifest(m,now); assert validate_body(raw,m)['snapshot_id']=='abc'


@pytest.mark.parametrize('change', ['stale','future','path','safety','oversize'])
def test_reject_bad_manifest(change):
    now,m,_=fixture()
    if change=='stale':m['completed_at_utc']='2026-09-08T06:00:00+00:00'
    if change=='future':m['completed_at_utc']='2026-09-10T06:00:00+00:00'
    if change=='path':m['file']['remote_path']='../../etc/passwd'
    if change=='safety':m['decision_influence']=True
    if change=='oversize':m['file']['bytes']=17*1048576
    with pytest.raises(ValueError):validate_manifest(m,now)


def test_checksum_and_identity_rejected():
    _,m,raw=fixture()
    with pytest.raises(ValueError):validate_body(raw+b' ',m)
    m['snapshot_id']='wrong'
    with pytest.raises(ValueError):validate_body(raw,m)
