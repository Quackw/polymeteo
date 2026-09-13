from core.remaining_final_distribution_v1 import replay_diagnostics
B=[{'bucket_label':'low','interval_c':{'low':None,'high':20}}, {'bucket_label':'high','interval_c':{'low':20,'high':None}}]
def call(ds):return replay_diagnostics(buckets=B,achieved_max_c=19,diagnostics=ds,residual_std_c=1)
def model(name,field,value):return {'model':name,'diagnostic':{'status':'AVAILABLE_RESEARCH',field:value}}
def test_both_schemas_and_mass():
 r=call([model('gfs','bias_adjusted_future_peak_c',18),model('icon','remaining_temperature_estimate_c',18)])
 assert abs(r['probability_mass']-1)<1e-12 and not r['decision_influence']
 assert 0<r['rows'][1]['yes_probability']<.1
 assert r['settlement_floor_authority']=='ASSUMED_FOR_SENSITIVITY_ONLY'
def test_duplicate_models_rejected():
 assert call([model('gfs','bias_adjusted_future_peak_c',18)]*2)['status']=='UNAVAILABLE'
def test_missing_not_zero():
 assert call([model('gfs','bias_adjusted_future_peak_c',None),model('icon','remaining_temperature_estimate_c',18)])['status']=='UNAVAILABLE'
