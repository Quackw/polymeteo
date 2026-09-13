import json
from core.source_response_archive_v1 import retain


def test_repeated_receipts_deduplicate_payload_and_keep_revision(tmp_path):
    args=dict(source='WU_HISTORY',station='RCSS',day='2026-09-08',representation='parsed_json')
    a=retain(tmp_path,b'{"temp":23}',**args)
    b=retain(tmp_path,b'{"temp":23}',**args)
    c=retain(tmp_path,b'{"temp":22}',**args)
    assert a['sha256']==b['sha256']!=c['sha256']
    assert len(list(tmp_path.glob('payloads/*/*.bin')))==2
    assert len((tmp_path/'receipts.jsonl').read_text().splitlines())==3
    assert not c['settlement_authorized']


def test_corrupt_existing_payload_is_not_trusted(tmp_path):
    args=dict(source='HKO',station='HKO',day='2026-09-08',representation='text')
    a=retain(tmp_path,b'original',**args)
    (tmp_path/a['payload_path']).write_bytes(b'corrupt')
    import pytest
    with pytest.raises(ValueError,match='integrity'):
        retain(tmp_path,b'original',**args)


def test_quota_preserves_existing_evidence(tmp_path):
    import pytest
    args=dict(source='HKO',station='HKO',day='2026-09-08',representation='text',max_bytes=5000)
    retain(tmp_path,b'first',**args)
    with pytest.raises(ValueError,match='quota'):
        retain(tmp_path,b'second',**args)
    assert len((tmp_path/'receipts.jsonl').read_text().splitlines())==1
