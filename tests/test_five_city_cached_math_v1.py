import sqlite3
from core import free_metar_final_max_v2 as core
from work.run_five_city_cached_math_v1 import cached_math


def test_exact_float_values_and_changed_input():
    nodes,_=core.maximum_nodes(30.,31.2,1.1)
    intervals=[dict(low=None,high=30.5),dict(low=30.5,high=31.5),dict(low=31.5,high=None)]
    original=core.vector(intervals,nodes,.5)
    with sqlite3.connect(':memory:') as db:
        with cached_math(core,db,'one') as first:
            assert core.vector(intervals,nodes,.5)==original
            assert core.vector(intervals,nodes,.5)==original
        assert first['memory_hits']>0
        with cached_math(core,db,'one') as second:
            assert core.vector(intervals,nodes,.5)==original
            core.vector(intervals,nodes,1.)
        assert second['hits']>0 and second['misses']>0
        with cached_math(core,db,'two') as third:assert core.vector(intervals,nodes,.5)==original
        assert third['hits']==0


def test_restores_math_after_exception():
    fn=core.cdf_at
    with sqlite3.connect(':memory:') as db:
        try:
            with cached_math(core,db,'x'):raise RuntimeError('test')
        except RuntimeError:pass
    assert core.cdf_at is fn
