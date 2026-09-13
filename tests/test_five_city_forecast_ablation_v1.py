import pytest
from core.five_city_forecast_ablation_v1 import predictions,score

def model():
 return dict(components={'decayed_current_bias':[
  dict(family='noaa',weight=.5,raw_remaining_peak_c=25.,applied_bias_c=0.,sigma_c=1.),
  dict(family='dwd',weight=.25,raw_remaining_peak_c=27.,applied_bias_c=0.,sigma_c=1.),
  dict(family='dwd',weight=.25,raw_remaining_peak_c=27.,applied_bias_c=0.,sigma_c=1.)]},
  observation_used={'sampled_high_water_c':20.},contracts=[{'interval_c':{'low':None,'high':26.}},{'interval_c':{'low':26.,'high':None}}])

def test_family_balance_and_common_cutoff_inputs_unchanged():
 m=model();r=predictions(m);p=r['predictions'];assert p['without_noaa']['mean_max_c']>p['all']['mean_max_c']>p['without_dwd']['mean_max_c']
 assert p['all']['mean_max_c']==pytest.approx((p['without_noaa']['mean_max_c']+p['without_dwd']['mean_max_c'])/2)
 assert m['components']['decayed_current_bias'][1]['weight']==.25
 for v in p.values():assert sum(v['probabilities'])==pytest.approx(1.)
 assert score(r,27.)['without_noaa']['mae_c']<score(r,27.)['without_dwd']['mae_c']

def test_single_family_is_not_fake_ablation():
 m=model();m['components']['decayed_current_bias']=m['components']['decayed_current_bias'][:1]
 with pytest.raises(ValueError,match='TWO_FORECAST'):predictions(m)
