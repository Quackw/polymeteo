"""Native Fahrenheit boundaries and source-specific floor for shadow evaluation."""
from copy import deepcopy
import re
from core.noaa_intraday_receipt_v1 import replay
from core.remaining_final_distribution_v1 import evaluate_event


def native_f_rows(event):
    prefix=event['event_slug']+'-'; bylabel={}
    for q in event.get('market_ladder') or []:
        if q.get('side')!='YES':continue
        slug=q.get('market_slug','')
        if q.get('event_slug')!=event['event_slug'] or not slug.startswith(prefix):raise ValueError('NATIVE_EVENT_MISMATCH')
        suffix=slug[len(prefix):];m=re.fullmatch(r'(-?\d+)(?:-(-?\d+))?f(?:(orbelow|orhigher))?',suffix)
        if not m:raise ValueError('NATIVE_RANGE_UNRECOGNIZED')
        a=int(m[1]);b=int(m[2]) if m[2] else a;tail=m[3]
        if b<a or (tail and m[2]):raise ValueError('NATIVE_RANGE_INVALID')
        low=None if tail=='orbelow' else (a-.5-32)*5/9
        high=None if tail=='orhigher' else (b+.5-32)*5/9
        label=q.get('bucket_label')
        if label is None or label in bylabel:raise ValueError('NATIVE_LABEL_NOT_UNIQUE')
        bylabel[label]={'bucket_label':label,'interval_c':{'low':low,'high':high},'native_market_slug':slug}
    labels=[r['bucket_label'] for r in (event.get('final_bucket_probabilities') or {}).get('rows',[])]
    if set(labels)!=set(bylabel) or len(labels)!=len(bylabel):raise ValueError('NATIVE_LADDER_INCOMPLETE')
    return sorted(bylabel.values(),key=lambda r:float('-inf') if r['interval_c']['low'] is None else r['interval_c']['low'])


def replay_known_maximum(receipt, authority, *, as_of):
    """Freshly fetched same-day table maximum, not a fresh current observation.

    Intraday latest rows may be hourly. Their age does not erase a known high.
    Receipt freshness, source identity, raw hash, table rules and local day stay
    mandatory. The separate current-observation validator still enforces 30min.
    """
    proof=replay(receipt,authority,as_of=as_of,max_observation_age_seconds=float('inf'))
    if proof['status']=='PROVEN_INTRADAY_TABLE':
        proof=dict(proof,evidence_role='KNOWN_SAME_DAY_TABLE_MAXIMUM',
                   current_observation_fresh=proof['observation_age_seconds']<=1800,
                   usable_as_current_temperature=False)
    return proof


def evaluate_source_event(event, context, receipt, *, as_of, residual_std_c):
    unavailable=dict(status='UNAVAILABLE',decision_influence=False,rows=[])
    binding=(event.get('weather') or {}).get('settlement_source_authority') or {}
    if binding.get('provider')=='HKO':
        return unavailable | {'reason':'HKO_REGIONAL_TO_DAILY_EXTRACT_UNVALIDATED',
                              'operational_role':binding.get('running_daily_max_role'),
                              'settlement_role':binding.get('official_settlement_role')}
    if not receipt:return unavailable | {'reason':'SOURCE_RECEIPT_MISSING'}
    a=(receipt or {}).get('authority') or {}
    if (binding.get('status')!='PROVEN' or binding.get('match_status')!='EXACT_MATCH'
        or binding.get('contract_hash')!=a.get('contract_hash')
        or binding.get('provider')!=a.get('provider')
        or binding.get('target_event_slug')!=event.get('event_slug')):
        return unavailable | {'reason':'CURRENT_AUTHORITY_MISMATCH'}
    if any(not event.get(k) or event[k]!=a.get(v) for k,v in [('icao','station'),('event_slug','event_slug'),('local_date','local_date'),('market_unit','market_unit')]):
        return unavailable | {'reason':'SOURCE_IDENTITY_MISMATCH'}
    proof=replay_known_maximum(receipt,a,as_of=as_of)
    if proof['status']!='PROVEN_INTRADAY_TABLE':return unavailable | {'reason':'SOURCE_MAXIMUM_UNPROVEN','source_proof':proof}
    e=deepcopy(event)
    if e['market_unit']=='F':
        try:e['final_bucket_probabilities']['rows']=native_f_rows(e)
        except (ValueError,KeyError,TypeError) as ex:return unavailable | {'reason':str(ex)}
    operational=(e.get('weather') or {}).get('running_daily_max_c')
    e['weather']['running_daily_max_c']=proof['maximum_c']
    r=evaluate_event(e,context,as_of=as_of,residual_std_c=residual_std_c)
    return r | {'source_proof':proof,'operational_max_c':operational,'source_max_c':proof['maximum_c'],
                'settlement_floor_authority':'REPLAYED_INTRADAY_SOURCE_NOT_FINAL',
                'future_source_alignment':'UNVALIDATED','calibration_validated':False}
