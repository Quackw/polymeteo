import json
import sqlite3
from datetime import datetime,timezone
from work.run_ten_city_paper_executor_v1 import run
from core.final_bucket_no_shadow_v1 import ZONES


def test_transactional_replay_and_isolation(tmp_path):
    files=[]
    for i,value in enumerate(({'events':[{'icao':'WSSS','local_date':'2026-09-11'}]},
        {'schema_version':'paper_city_scope_v1','live_orders_allowed':False,'active_stations':list(ZONES)},{})):
        p=tmp_path/str(i);p.write_text(json.dumps(value));files.append(p)
    at=datetime(2026,9,11,6,tzinfo=timezone.utc)
    a=run(*files,tmp_path/'out',at=at);b=run(*files,tmp_path/'out',at=at)
    assert a['admitted']==0 and a['positions_created']==0 and b['duplicate_generation']
    assert a['wallet']==b['wallet']
    with sqlite3.connect(tmp_path/'out/paper.sqlite') as db:
        assert db.execute('SELECT count(*) FROM generations').fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM wallet').fetchone()[0]==1
    assert b['settlement_consumer_connected'] is True
