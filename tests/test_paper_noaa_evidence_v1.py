import gzip
import json
import pytest
from core.paper_noaa_evidence_v1 import read_cache,retain,prepare


def test_missing_or_broken_cache_is_empty(tmp_path):
    assert read_cache(None)=={} and read_cache(tmp_path/'missing')=={}
    p=tmp_path/'state';p.write_text('broken');assert read_cache(p)=={}
    p.write_text('[]');assert read_cache(p)=={}


def test_receipt_survives_cache_replacement_and_deduplicates(tmp_path):
    cache={'KAUS|day':{'receipt':{'schema_version':'test','raw':[1]}},
           'old':{'receipt':{'raw':[2]}}}
    refs=retain(tmp_path,cache,['KAUS|day']);original=refs['KAUS|day']
    assert retain(tmp_path,cache,['KAUS|day'])==refs
    cache['KAUS|day']['receipt']['raw']=[3]
    assert retain(tmp_path,cache,['KAUS|day'])!=refs
    with gzip.open(original['path'],'rt') as f:assert json.load(f)['raw']==[1]
    assert len(list((tmp_path/'noaa_source_evidence').glob('*.gz')))==2


def test_existing_corrupted_evidence_is_not_overwritten(tmp_path):
    cache={'station':{'receipt':{'raw':[1]}}}
    ref=retain(tmp_path,cache,['station'])['station']
    with gzip.open(ref['path'],'wt') as f:json.dump({'raw':[2]},f)
    with pytest.raises(ValueError,match='SOURCE_EVIDENCE_CORRUPTED'):
        retain(tmp_path,cache,['station'])


def test_corrupt_optional_source_fails_closed_without_stopping_executor(tmp_path):
    cache={'station':{'receipt':{'raw':[1]}}}
    path=tmp_path/'cache.json';path.write_text(json.dumps(cache))
    _,refs,status=prepare(tmp_path,path,['station'])
    assert status=='RETAINED'
    with gzip.open(refs['station']['path'],'wt') as f:json.dump({'raw':[2]},f)
    assert prepare(tmp_path,path,['station'])==({}, {}, 'SOURCE_EVIDENCE_UNAVAILABLE')
