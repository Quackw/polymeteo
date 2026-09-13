import ast
from pathlib import Path


def overlay():
    tree=ast.parse(Path('outputs/observation_identity_repair_20260911/staged_collector.py').read_text())
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='overlay_source_first_seen_clocks')
    ns={'Any':object};exec(compile(ast.Module(body=[fn],type_ignores=[]),'<overlay>','exec'),ns)
    return ns['overlay_source_first_seen_clocks']


def test_maximum_id_cannot_become_current_id():
    target={'date':'2026-09-07','last_good_metar':{'temp_c':19},'last_good_metar_observation_id':'current19'}
    source={'date':'2026-09-07','last_good_metar':{'temp_c':21},'last_good_metar_observation_id':'current21','last_good_metar_first_seen_at':'clock','last_good_metar_first_seen_status':'PROVEN','day_max_source_observation_id':'max23','day_max_source_first_seen_at':'clock','day_max_source_first_seen_status':'PROVEN'}
    out=overlay()({'KSEA':target},{'KSEA':source})['KSEA']
    assert out['last_good_metar_observation_id']=='current19'
    assert 'day_max_source_observation_id' not in out


def test_matching_current_observation_can_receive_own_receipt():
    t={'date':'2026-09-07','last_good_metar':{'temp_c':19,'obs_dt':'time'}}
    s={**t,'last_good_metar_observation_id':'own','last_good_metar_first_seen_at':'clock','last_good_metar_first_seen_status':'PROVEN'}
    assert overlay()({'KSEA':t},{'KSEA':s})['KSEA']['last_good_metar_observation_id']=='own'
