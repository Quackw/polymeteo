import gzip,json
from pathlib import Path
import core.paper_peak_evidence_v1 as evidence


def test_raw_peak_context_retained_and_corruption_blocks_context_only(tmp_path,monkeypatch):
 context=dict(status='EVIDENCE_LOADED',station='LTAC',local_date='day',history=[{'temperature_c':24}],forecasts=[{'model':'gfs'},{'model':'icon'}])
 monkeypatch.setattr(evidence,'read_context',lambda *args:context)
 events=[{'icao':'LTAC','local_date':'day'}]
 contexts,refs,status=evidence.prepare(tmp_path,'unused',events)
 assert status=='RETAINED' and contexts['LTAC|day']==context
 with gzip.open(refs['LTAC|day']['path'],'rt') as f:assert json.load(f)['history']==context['history']
 Path(refs['LTAC|day']['path']).write_bytes(b'broken')
 assert evidence.prepare(tmp_path,'unused',events)==({}, {}, 'PEAK_EVIDENCE_UNAVAILABLE')


def test_missing_optional_path_does_not_start_a_reader(tmp_path,monkeypatch):
 def fail(*args):raise AssertionError('must not read')
 monkeypatch.setattr(evidence,'read_context',fail)
 assert evidence.prepare(tmp_path,None,[])==({}, {}, 'PEAK_CONTEXT_NOT_CONFIGURED')
