import json
import pytest
from core.stream_ladder_input_v1 import load_ladder


@pytest.mark.parametrize('chunk',[1,7,65536])
def test_same_json_values_and_shared_context(tmp_path,chunk):
    v={'rows':[{'context':{'text':'x'*600},'value':1.235e12},{'context':{'text':'x'*600},'value':-3.75}], 'other':['é',None,True,False], 'generation':'a'}
    p=tmp_path/'input';p.write_text(json.dumps(v,ensure_ascii=False))
    got,stats=load_ladder(p,chunk=chunk)
    assert got==v
    assert got['rows'][0]['context'] is got['rows'][1]['context']
    assert stats['shared_contexts']==1


@pytest.mark.parametrize('v',[{}, {'rows':[]},{'rows':None},{'rows':[None,3,False,{'x':[1,2]}]}])
def test_edge_shapes(tmp_path,v):
    p=tmp_path/'i';p.write_text(json.dumps(v));assert load_ladder(p,chunk=2)[0]==v


@pytest.mark.parametrize('s',['{"rows":[1,]}','{"rows":[1','{}junk','{"rows":[12X]}','{"a":1,}'])
def test_invalid_rejected(tmp_path,s):
    p=tmp_path/'i';p.write_text(s)
    with pytest.raises(ValueError):load_ladder(p,chunk=2)
