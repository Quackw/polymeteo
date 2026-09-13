import json

from test_exact_boundary_cohort_v2 import entered
from work import closeout_exact_boundary_v2 as closeout


def test_official_only_update_keeps_entry_population(tmp_path, monkeypatch):
    state, _ = entered();p=state['positions']['SAEZ|2026-09-07'];p['entry']['event_slug']='test-day'
    (tmp_path/'state.json').write_text(json.dumps(state))
    monkeypatch.setattr(closeout,'mirror_gamma_event',lambda *a,**k:dict(source_receipt={'source_sha256':'a'*64}))
    event=dict(kind='settlement', event_id='official', opportunity_id='SAEZ|2026-09-07', station='SAEZ',
        local_date='2026-09-07',token_id='yes11',source_sha256='a'*64,received_at_utc='2026-09-08T08:00:01Z',
        status='RESOLVED',payout=0,closed_at_utc='2026-09-08T08:00:00Z')
    monkeypatch.setattr(closeout,'adapt_official_settlement',lambda *a,**k:dict(status='OFFICIAL_EVENT_READY',reasons=[],event=event))
    monkeypatch.setattr(closeout,'utc_now',lambda:'2026-09-08T08:00:02Z')
    result=closeout.closeout_once(tmp_path)
    saved=json.loads((tmp_path/'state.json').read_text())
    assert result['entries']==1 and result['official_closed']==1 and result['pending_official']==0
    assert saved['positions']['SAEZ|2026-09-07']['entry']==p['entry']
    assert json.loads((tmp_path/'latest.json').read_text())['tp_monitoring_complete'] is False
