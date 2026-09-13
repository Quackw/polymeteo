from core.source_day_max_guard_v1 import update_max

BASE=dict(station='KSEA',day='2026-09-07',timezone='America/Los_Angeles',
          decision_at='2026-09-07T23:00:00Z',required_settlement_source='noaa_hourly')
def row(t='2026-09-07T20:00:00Z',source='nws',temp=21.,**extra):
    return dict(station='KSEA',source=source,temperature_c=temp,observed_at=t,
                received_at='2026-09-07T22:00:00Z',**extra)
def test_wrong_local_day_cannot_seed_or_survive():
    bad=row('2026-09-07T00:00:00Z',temp=23.)
    result=update_max({'nws':bad},bad,**BASE)
    assert not result['accepted'] and result['by_source']=={}
def test_valid_old_high_survives_cooling_without_settlement_authority():
    old=row(temp=23.)
    result=update_max({'nws':old},row('2026-09-07T21:00:00Z',temp=20.),**BASE)
    assert result['by_source']['nws']['temperature_c']==23
    assert result['settlement_floor_c'] is None
def test_lanes_separate_and_explicit_authority():
    result=update_max({'nws':row(temp=23)},row(source='noaa_hourly',temp=20,settlement_eligible=True),**BASE)
    assert result['settlement_floor_c']==20 and result['by_source']['nws']['temperature_c']==23
def test_future_receipt_rejected():
    r=row();r['received_at']='2026-09-08T01:00:00Z'
    assert not update_max({},r,**BASE)['accepted']
