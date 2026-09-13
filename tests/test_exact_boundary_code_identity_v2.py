import pytest

from core import exact_boundary_code_identity_v2 as identity
from work.exact_boundary_cohort_v2 import initialize, apply_event


def test_frozen_manifest_covers_all_owned_execution_sources():
    state = initialize(cohort_id='identity', activated_at_utc='2026-09-07T12:00:00Z')
    assert state['code_identity'] == identity.current_identity()
    assert 'work/exact_boundary_settlement_adapter_v2.py' in state['code_identity']
    assert 'core/degree_transition_shadow_contract.py' in state['code_identity']


def test_changed_cohort_manifest_prevents_even_duplicate_or_unknown_event():
    state = initialize(cohort_id='identity', activated_at_utc='2026-09-07T12:00:00Z')
    state['code_identity']['work/exact_boundary_candidate_v2.py'] = '0'*64
    with pytest.raises(ValueError, match='frozen cohort code differs'):
        apply_event(state, dict(kind='unknown', event_id='x'), now_utc='2026-09-07T12:00:01Z')


def test_source_changed_in_running_process_requires_restart(monkeypatch):
    manifest = identity.current_identity(); manifest['work/collect_exact_boundary_v2.py'] = 'f'*64
    monkeypatch.setattr(identity, 'current_identity', lambda: manifest)
    with pytest.raises(ValueError, match='restart required'):
        identity.checked_identity()
