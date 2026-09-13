"""Fixed leave-one-family-out experiment; no weight fitting or decision influence."""
from collections import Counter
from core.free_metar_final_max_v2 import maximum_nodes,vector
from core.five_city_error_score_v1 import losses


def predictions(model):
    base=model['components']['decayed_current_bias']
    families=sorted({c['family'] for c in base})
    if len(families)<2:raise ValueError('NEED_TWO_FORECAST_FAMILIES')
    intervals=[c['interval_c'] for c in model['contracts']]
    results={}
    for excluded in [None]+families:
        cc=[c for c in base if c['family']!=excluded]
        counts=Counter(c['family'] for c in cc);nodes=[]
        for c in cc:
            weight=c['weight'] if excluded is None else 1/len(counts)/counts[c['family']]
            points,_=maximum_nodes(model['observation_used']['sampled_high_water_c'],c['raw_remaining_peak_c']+c['applied_bias_c'],c['sigma_c'])
            nodes.extend((v,w*weight) for v,w in points)
        results['all' if excluded is None else 'without_'+excluded]=dict(
            mean_max_c=sum(v*w for v,w in nodes),probabilities=vector(intervals,nodes,1.),
            families=sorted(counts),gap_sigma_c=1.)
    return dict(predictions=results,intervals=intervals)


def score(case,temperature):
    hits=[i for i,c in enumerate(case['intervals']) if (c['low'] is None or temperature>=c['low']) and (c['high'] is None or temperature<c['high'])]
    if len(hits)!=1:raise ValueError('EXACT_TARGET_OUTSIDE_UNIQUE_BUCKET')
    return {k:dict(mae_c=abs(v['mean_max_c']-temperature),**losses(v['probabilities'],hits[0])) for k,v in case['predictions'].items()}
