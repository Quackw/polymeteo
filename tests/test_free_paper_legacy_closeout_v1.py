from datetime import timedelta
import gzip
import json
from pathlib import Path
import shutil
import sqlite3

import pytest

from core.free_market_model_v2 import utc
from core.free_paper_legacy_closeout_v1 import maintain
from core.free_paper_strategies_v1 import select, fill_leg
from work.run_free_paper_strategies_v1 import CODE, digest, encoded, initialize, save_case
from test_free_paper_strategies_v1 import sample, inputs, NOW

ROOT=Path(__file__).resolve().parents[1]


def setup(tmp_path):
    for name in CODE+['config/free_paper_strategies_v1.json']:
        dest=tmp_path/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,dest)
    p=json.loads((ROOT/'config/free_paper_strategies_v2.json').read_text())
    source=tmp_path/'outputs/free_paper_strategies_v1';source.mkdir(parents=True)
    (source/'run.lock').touch();out=tmp_path/'outputs/free_paper_strategies_v2';out.mkdir()
    event,gamma,old_policy=sample();intent=select(event,gamma,'free_v2','exact_yes',NOW,old_policy)
    fill=fill_leg(intent,intent['legs'][0],*inputs(intent['legs'][0]),old_policy)
    case=dict(intent,id='legacy-one',status='OPEN_PAPER',fills=[fill],attempt_completed_at_utc=(NOW+timedelta(seconds=4)).isoformat())
    with sqlite3.connect(source/'evidence.sqlite') as db:
        initialize(db,p['legacy_identity'],old_policy);save_case(db,case)
    return p,out,source,gamma,case


class Transport:
    def __init__(self,gamma):self.gamma=gamma;self.queries=[]
    def batch(self,queries):
        self.queries.extend(queries)
        return {q:dict(status='OK',body=self.gamma,raw=encoded(self.gamma),receipt=dict(received_at_utc='2026-09-09T02:00:00Z')) for q in queries}


def test_legacy_outcome_is_added_only_to_overlay_and_never_reselects(tmp_path):
    p,out,source,gamma,case=setup(tmp_path);raw=(source/'evidence.sqlite').read_bytes()
    transport=Transport(gamma);when=utc('2026-09-09T02:00:00Z')
    pending=maintain(tmp_path,out,p,'writer',transport,when)
    assert pending['newly_closed_positions']==0 and pending['portfolios']['free_v2/exact_yes']['open_positions']==1
    market=gamma['markets'][1];market.update(closed=True,umaResolutionStatus='resolved',outcomePrices=[0,1],closedTime='2026-09-09T01:00:00Z')
    closed=maintain(tmp_path,out,p,'writer',transport,when)
    assert closed['newly_closed_positions']==1 and closed['portfolios']['free_v2/exact_yes']['closed_positions']==1
    assert closed['portfolios']['free_v2/exact_yes']['lower_fee_scenario_closed_pnl_usd']==pytest.approx(-1.29688)
    assert (source/'evidence.sqlite').read_bytes()==raw
    transport.queries=[];again=maintain(tmp_path,out,p,'writer',transport,when)
    assert again['newly_closed_positions']==0 and transport.queries==[]
    with sqlite3.connect(out/'legacy_v1_closeouts.sqlite') as db:
        patch=json.loads(gzip.decompress(db.execute('select body from updates').fetchone()[0]))
        assert 'fills' not in patch and 'legs' not in patch
        assert db.execute('select count(*) from inputs').fetchone()[0]==1


def test_changed_legacy_source_or_writer_is_rejected(tmp_path):
    p,out,source,gamma,case=setup(tmp_path);transport=Transport(gamma);when=utc('2026-09-09T02:00:00Z')
    maintain(tmp_path,out,p,'writer',transport,when)
    with pytest.raises(ValueError,match='origin_or_writer_changed'):maintain(tmp_path,out,p,'changed',transport,when)
    with sqlite3.connect(source/'evidence.sqlite') as db:
        db.execute("insert into meta values ('unexpected','change')")
    with pytest.raises(ValueError,match='origin_or_writer_changed'):maintain(tmp_path,out,p,'writer',transport,when)


def test_legacy_identity_mismatch_blocks_before_network(tmp_path):
    p,out,source,gamma,case=setup(tmp_path);transport=Transport(gamma)
    (tmp_path/'core/free_paper_strategies_v1.py').write_text('changed')
    with pytest.raises(ValueError,match='legacy_code_or_policy_changed'):maintain(tmp_path,out,p,'writer',transport)
    assert not transport.queries
