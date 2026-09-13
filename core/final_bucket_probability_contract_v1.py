"""Explicit final-bucket YES/NO probabilities; NEXT_REACHED is not accepted."""
import math


def distribution(surface, *, mass_tolerance=1e-6):
    if surface.get('status') != 'available' or surface.get('interval_topology') != 'complete':
        return dict(status='UNAVAILABLE', reason='INCOMPLETE_FINAL_DISTRIBUTION', rows=[])
    rows=surface.get('rows') or []
    probs=[r.get('probability') for r in rows]
    if (not probs or any(isinstance(p,bool) or not isinstance(p,(int,float)) or not math.isfinite(p) or not 0<=p<=1 for p in probs)
            or abs(sum(probs)-1)>mass_tolerance or len({r.get('bucket_label') for r in rows})!=len(rows)):
        return dict(status='UNAVAILABLE', reason='INVALID_FINAL_DISTRIBUTION', rows=[])
    return dict(schema_version='final_bucket_probability_contract_v1',status='AVAILABLE_RESEARCH',
                probability_target='FINAL_BUCKET', input_probability_mass=sum(probs), mass_tolerance=mass_tolerance, calibration_validated=False, decision_influence=False,
                rows=[dict(bucket_label=r['bucket_label'], interval_c=r.get('interval_c'),yes_probability=p,no_probability=1-p) for r,p in zip(rows,probs)])


def require_final_probability(receipt):
    if receipt.get('probability_target') != 'FINAL_BUCKET':
        raise ValueError('PROBABILITY_TARGET_MISMATCH_NEXT_REACHED_IS_NOT_FINAL_BUCKET')
    p=receipt.get('final_bucket_probability')
    if isinstance(p,bool) or not isinstance(p,(int,float)) or not math.isfinite(p) or not 0<=p<=1:
        raise ValueError('FINAL_BUCKET_PROBABILITY_INVALID')
    return p
