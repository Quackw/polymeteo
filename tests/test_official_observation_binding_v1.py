import json
from pathlib import Path
from core.official_observation_binding_v1 import bind


def fixture():
    rows=json.loads(Path('outputs/seattle_full_day_20260911/source_conflict_records.json').read_text())
    return next(r for r in rows if r.get('day_max_source_observation_id')=='b05789cff63a6988c3102ad7613e728b6a644d9367f1bc7c70a3c64434ab02d6')


def call(r):return bind(r,station='KSEA',day='2026-09-07',timezone='America/Los_Angeles',cutoff='2026-09-08T01:00:00+00:00')

def test_exact_archived_record():assert call(fixture())['temperature_c']==21.1

def test_borrowed_identity_rejected():
    r=fixture();r['day_max_source_temp_c']=19
    assert call(r)['status']=='NO_EVIDENCE'

def test_wrong_local_day_rejected():
    r=fixture();r['local_date']='2026-09-08'
    assert call(r)['status']=='NO_EVIDENCE'
