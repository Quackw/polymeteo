import hashlib
import json
import pytest
from core.bounded_ladder_journal_reader_v2 import SCHEMA, canonical, iter_decoded_jsonl_range


def records():
    context={'temp': 25, 'unicode': 'погода'}
    digest=hashlib.sha256(canonical(context)).hexdigest()
    rows=[{'icao':'TEST','side':side,'weather_facts':context} for side in ['YES','NO']]
    result=[dict(schema_version=SCHEMA,record_type='context',generation_id='g',context_type='weather_facts',context_sha256=digest,payload=context)]
    for i,row in enumerate(rows):
        result.append(dict(schema_version=SCHEMA,record_type='book',generation_id='g',row_index=i,
                           row={k:v for k,v in row.items() if k!='weather_facts'},context_refs={'weather_facts':digest}))
    result.append(dict(schema_version=SCHEMA,record_type='commit',generation_id='g',row_count=2,
                       rows_sha256=hashlib.sha256(b''.join(canonical(r)+b'\n' for r in rows)).hexdigest()))
    return result,rows


def write(path, rows):
    path.write_bytes(b''.join(canonical(r)+b'\n' for r in rows))


def test_verified_generation_roundtrip_and_safe_resume(tmp_path):
    rec,expected=records();p=tmp_path/'books';write(p,rec)
    actual=list(iter_decoded_jsonl_range(p))
    assert [r[0] for r in actual]==expected
    assert actual[0][1:]==(0,0)
    assert actual[-1][1:]==(p.stat().st_size,p.stat().st_size)
    assert list(iter_decoded_jsonl_range(p,start_offset=p.stat().st_size))==[]


@pytest.mark.parametrize('kind',['hash','missing_context','duplicate_index','mixed_id','bad_context'])
def test_corruption_emits_no_row(tmp_path,kind):
    rec,_=records();p=tmp_path/'books'
    if kind=='hash':rec[-1]['rows_sha256']='invalid'
    elif kind=='missing_context':rec.pop(0)
    elif kind=='duplicate_index':rec[2]['row_index']=0
    elif kind=='mixed_id':rec[1]['generation_id']='other'
    else:rec[0]['payload']['temp']=99
    write(p,rec)
    iterator=iter(iter_decoded_jsonl_range(p))
    with pytest.raises(ValueError):next(iterator)


def test_partial_commit_and_stop_offset_do_not_expose_uncommitted_rows(tmp_path):
    rec,_=records();p=tmp_path/'books';write(p,rec)
    assert list(iter_decoded_jsonl_range(p,stop_offset=p.stat().st_size-1))==[]
    write(p,rec[:-1]);assert list(iter_decoded_jsonl_range(p))==[]


def test_legacy_invalid_line_and_explicit_size_bound(tmp_path):
    p=tmp_path/'books';p.write_bytes(b'{"icao":"TEST"}\nbad\n')
    result=list(iter_decoded_jsonl_range(p));assert result[0][0]=={'icao':'TEST'} and result[1][0] is None
    with pytest.raises(ValueError):list(iter_decoded_jsonl_range(p,max_record_bytes=4))
