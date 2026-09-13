from copy import deepcopy

import pytest

from work.build_reached_vs_next_calibration_shadow_v1 import calibrate_probability
from work.replay_exact_boundary_calibration_journal_v3 import replay


def frozen(key, observed):
    receipt = calibrate_probability(.4, phase='P', verdict='V', prior_samples=[])
    return dict(station_day_id=key,event='prediction_frozen',sample_id=key,
        observation_id=key,phase='P',fifth_layer_verdict='V',status='PENDING_OFFICIAL_CLOSEOUT',
        frozen_at_utc=observed,observed_at_utc=observed,
        base_probability_reached_final=.4,calibrated_probability_reached_final=.4,
        calibrated_probability_next_or_hotter=.6,calibration_receipt=receipt)


def test_source_closeout_timestamp_does_not_backdate_local_availability():
    first=frozen('A','2026-08-01T10:00:00Z')
    second=frozen('B','2026-08-01T12:00:00Z')
    resolved={**first,'event':'prediction_resolved','status':'RESOLVED',
              'resolved_at_utc':'2026-08-01T11:00:00Z','outcome_reached_final':1}
    _,checks=replay([first,second,resolved])
    assert all(r['probability_matches'] and r['prior_count_matches'] for r in checks)
    # Placing the closeout earlier would change the knowledge available to B.
    _,checks=replay([first,resolved,second])
    assert not checks[1]['probability_matches']


def test_resolution_cannot_rewrite_original_probability():
    first=frozen('A','2026-08-01T10:00:00Z')
    changed=deepcopy(first)
    changed.update(event='prediction_resolved',base_probability_reached_final=.7)
    with pytest.raises(ValueError,match='frozen prediction rewritten'):
        replay([first,changed])
