"""Fixed research hypothesis: bounded context trend residual; never replace airport max."""
from copy import deepcopy
import math
from core.free_market_model_v2 import utc
from core.free_metar_final_max_v2 import maximum_nodes, vector


def candidate(model, history, cutoff):
    obs=model['observation_used']; old=utc(obs['current_observed_at_utc']); clock=utc(cutoff)
    usable=[p for p in history if utc(p['observed_at_utc'])<=utc(p['received_at_utc'])<=clock
            and old<=utc(p['observed_at_utc'])<=clock and math.isfinite(float(p['temperature_c']))]
    reference=[p for p in usable if utc(p['observed_at_utc'])==old]
    if not reference:raise ValueError('NO_CONTEXT_AT_EXACT_AIRPORT_OBSERVATION_TIME')
    ref=max(reference,key=lambda p:utc(p['received_at_utc']))
    current=max(usable,key=lambda p:(utc(p['observed_at_utc']),utc(p['received_at_utc'])))
    t=utc(current['observed_at_utc']);span=(t-old).total_seconds()
    if not (0<span<=3600 and (clock-t).total_seconds()<=900):raise ValueError('NO_FRESH_NEWER_CONTEXT_WITHIN_ONE_HOUR')
    if (ref['source'],ref['station'])!=(current['source'],current['station']):raise ValueError('MIXED_CONTEXT_INSTRUMENTS')
    trend=float(current['temperature_c'])-float(ref['temperature_c'])
    if abs(trend)>5:raise ValueError('CONTEXT_TREND_OUTLIER')
    result=deepcopy(model);variant='decayed_current_bias';deltas=[]
    for c,f in zip(result['components'][variant],result['forecast_inputs']):
        # Linear model tendency between original observation and the common cutoff.
        expected=(f['temperature_at_cutoff_c']-f['temperature_at_observation_c'])*span/(clock-old).total_seconds()
        residual=trend-expected
        delta=max(-1.,min(1.,.5*residual))*math.exp(-max(0.,c['hours_from_observation_to_peak']-span/3600)/6.)
        c['applied_bias_c']+=delta;deltas.append(delta)
    nodes=[]
    for c in result['components'][variant]:
        vv,_=maximum_nodes(obs['sampled_high_water_c'],c['raw_remaining_peak_c']+c['applied_bias_c'],c['sigma_c'])
        nodes.extend((v,w*c['weight']) for v,w in vv)
    intervals=[c['interval_c'] for c in result['contracts']]
    result['probability_vectors'][variant]={str(g):vector(intervals,nodes,g) for g in (.5,1.,1.5)}
    return result,dict(reference=ref,current=current,context_trend_c=trend,applied_deltas_c=deltas,
        hypothesis='half_context_trend_minus_linear_model_trend_clipped_1C_decayed_6h',
        parameters_fitted=False,airport_high_water_unchanged=True)
